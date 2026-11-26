#!/usr/bin/env python3
"""Run or resume complete SWSC runs using a pinned plan and verified artifacts."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


SCHEMA = 1
MAX_LINE = 1 << 20
MAX_OFFERS = 1 << 24


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def hex_string(value, length):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{length}}}", value)


def plan_read(path):
    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError(f"duplicate plan field {name}")
            result[name] = value
        return result

    raw = path.read_bytes()
    plan = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(plan, dict) or plan.get("schema_version") != SCHEMA:
        raise ValueError("unsupported campaign plan schema")
    if not hex_string(plan.get("commit"), 40) or not hex_string(plan.get("binary_sha256"), 64):
        raise ValueError("plan requires a commit SHA and binary SHA-256")
    if not isinstance(plan.get("runs"), list) or not plan["runs"]:
        raise ValueError("plan must contain at least one run")
    seen = set()
    for run in plan["runs"]:
        ident = run.get("id", "") if isinstance(run, dict) else ""
        if not isinstance(ident, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", ident):
            raise ValueError("invalid campaign run ID")
        if ident in seen:
            raise ValueError(f"duplicate campaign run ID {ident}")
        seen.add(ident)
        for field in ("scenario", "trace"):
            if not isinstance(run.get(field), str) or not run[field]:
                raise ValueError(f"{ident}: missing {field} path")
            if not hex_string(run.get(f"{field}_sha256"), 64):
                raise ValueError(f"{ident}: missing {field} digest")
        for field in ("traffic_seed", "fault_seed", "offered"):
            value = run.get(field)
            upper = MAX_OFFERS + 1 if field == "offered" else 1 << 64
            if type(value) is not int or not 0 <= value < upper:
                raise ValueError(f"{ident}: invalid {field}")
    return plan, hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def stream_summary(path, header, expected_offers):
    checksum = hashlib.sha256()
    footer = None
    events = 0
    terminals = 0
    seen = bytearray((expected_offers + 7) // 8)
    offered_ids = bytearray(len(seen))
    offers = 0
    states = {
        "pending_admission": 0, "refused": 0, "delivered": 0,
        "dropped": 0, "in_flight": 0,
    }
    with path.open("rb") as source:
        def read():
            line = source.readline(MAX_LINE + 1)
            if not line:
                return None
            if not line.endswith(b"\n") or len(line) > MAX_LINE:
                raise ValueError("invalid or overlong result record")
            checksum.update(line)
            obj = json.loads(line)
            if not isinstance(obj, dict):
                raise ValueError("result record must be an object")
            return obj

        first = read()
        if first is None or first.get("record") != "header" or any(
            first.get(key) != value for key, value in header.items()
        ):
            raise ValueError("result header does not match the pinned execution")
        while (line := read()) is not None:
            if footer is not None:
                raise ValueError("result record after footer")
            kind = line.get("record")
            if kind == "event":
                event = line.get("event")
                if (
                    not isinstance(event, dict)
                    or type(event.get("sequence")) is not int
                    or event["sequence"] != events
                ):
                    raise ValueError("missing or out-of-order result event sequence")
                packet = event.get("packet")
                if type(packet) is not int or not 0 <= packet < expected_offers:
                    raise ValueError("event packet ID outside the planned trace")
                byte, bit = divmod(packet, 8)
                if seen[byte] & (1 << bit):
                    raise ValueError("event after final packet state")
                kind = event.get("kind")
                if not isinstance(kind, dict) or not isinstance(kind.get("type"), str):
                    raise ValueError("invalid result event")
                if kind["type"] == "offered":
                    if offered_ids[byte] & (1 << bit):
                        raise ValueError("duplicate offered event")
                    offered_ids[byte] |= 1 << bit
                    offers += 1
                elif not offered_ids[byte] & (1 << bit):
                    raise ValueError("event precedes offered event for packet")
                events += 1
            elif kind == "terminal":
                packet = line.get("packet")
                if type(packet) is not int or not 0 <= packet < expected_offers:
                    raise ValueError("terminal packet ID outside the planned trace")
                byte, bit = divmod(packet, 8)
                if not offered_ids[byte] & (1 << bit):
                    raise ValueError("terminal state lacks offered event")
                if seen[byte] & (1 << bit):
                    raise ValueError("duplicate terminal packet ID")
                seen[byte] |= 1 << bit
                state = line.get("state")
                category = state.get("state") if isinstance(state, dict) else None
                if category in ("queued", "in_transit", "reception", "in_service"):
                    category = "in_flight"
                if not isinstance(category, str) or category not in states:
                    raise ValueError("invalid final packet state")
                states[category] += 1
                terminals += 1
            elif kind == "footer":
                footer = line
            else:
                raise ValueError(f"unexpected result record {kind!r}")
    if footer is None or footer.get("terminal_count") != terminals or footer.get("event_count") != events:
        raise ValueError("missing footer or mismatched result counts")
    counts = footer.get("counts")
    labels = ("offered", "admitted", "refused", "pending_admission", "delivered", "dropped", "in_flight")
    if not isinstance(counts, dict) or any(type(counts.get(key)) is not int or counts[key] < 0 for key in labels):
        raise ValueError("invalid result counters")
    if (
        terminals != expected_offers
        or offers != expected_offers
        or counts["offered"] != terminals
        or any(counts[key] != total for key, total in states.items())
        or counts["offered"] != counts["admitted"] + counts["refused"] + counts["pending_admission"]
        or counts["admitted"] != counts["delivered"] + counts["dropped"] + counts["in_flight"]
    ):
        raise ValueError("result violates count or conservation requirements")
    return {
        "sha256": checksum.hexdigest(),
        "bytes": path.stat().st_size,
        "counts": counts,
        "event_count": events,
        "terminal_count": terminals,
    }


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def input_paths(run, plan_dir):
    paths = tuple((plan_dir / run[field]).resolve(strict=True) for field in ("scenario", "trace"))
    verify_inputs(run, paths)
    return paths


def verify_inputs(run, paths):
    for field, path in zip(("scenario", "trace"), paths):
        if not path.is_file() or digest(path) != run[f"{field}_sha256"]:
            raise ValueError(f"{run['id']}: {field} bytes disagree with plan")


def run_case(plan, run, paths, binary, output):
    scenario, trace = paths
    identity = {
        "schema_version": SCHEMA,
        "commit": plan["commit"],
        "binary_sha256": plan["binary_sha256"],
        "id": run["id"],
        "traffic_seed": run["traffic_seed"],
        "fault_seed": run["fault_seed"],
        "scenario_input_sha256": run["scenario_sha256"],
        "trace_sha256": run["trace_sha256"],
        "offered": run["offered"],
    }
    header = {"schema_version": 1, "commit": plan["commit"], "trace_sha256": run["trace_sha256"]}
    target = output / run["id"]
    if target.exists():
        manifest = json.loads((target / "manifest.json").read_bytes())
        if not isinstance(manifest, dict) or manifest.get("identity") != identity:
            raise ValueError(f"{run['id']}: previous run belongs to another plan or revision")
        scenario_sha = manifest.get("scenario_sha256")
        if not hex_string(scenario_sha, 64):
            raise ValueError(f"{run['id']}: invalid scenario digest in checkpoint")
        header["scenario_sha256"] = scenario_sha
        if manifest.get("scenario_manifest_sha256") != digest(target / "scenario.json"):
            raise ValueError(f"{run['id']}: previous scenario manifest failed integrity verification")
        if manifest.get("result") != stream_summary(target / "result.jsonl", header, run["offered"]):
            raise ValueError(f"{run['id']}: previous run failed integrity verification")
        return "verified"

    with tempfile.TemporaryDirectory(prefix=".swsc-run-", dir=output) as staging_path:
        staging = Path(staging_path)
        publication = staging / "scenario.json"
        subprocess.run([
            binary, "publish", "--scenario", scenario, "--output", publication, "--commit", plan["commit"],
        ], check=True)
        configuration = json.loads(publication.read_bytes())
        scenario_sha = configuration.get("scenario_sha256")
        if configuration.get("commit") != plan["commit"] or not hex_string(scenario_sha, 64):
            raise ValueError("unexpected scenario manifest")
        scenario_options = configuration.get("scenario", {})
        traffic = scenario_options.get("traffic", {})
        if any(traffic.get(field) != run[field] for field in ("traffic_seed", "fault_seed")):
            raise ValueError(f"{run['id']}: plan seed disagrees with scenario")
        header["scenario_sha256"] = scenario_sha
        result = staging / "result.jsonl"
        subprocess.run([
            binary, "stream", "--scenario", scenario, "--trace", trace,
            "--trace-sha256", run["trace_sha256"], "--output", result, "--commit", plan["commit"],
        ], check=True)
        verify_inputs(run, paths)
        if digest(binary) != plan["binary_sha256"]:
            raise ValueError("simulator binary changed during execution")
        summary = stream_summary(result, header, run["offered"])
        manifest = {
            "identity": identity,
            "scenario_sha256": scenario_sha,
            "scenario_manifest_sha256": digest(publication),
            "result": summary,
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_bytes(canonical(manifest))
        for artifact in (manifest_path, result, publication):
            with artifact.open("rb") as stored:
                os.fsync(stored.fileno())
        sync_directory(staging)
        os.rename(staging, target)
        sync_directory(output)
    return "completed"


def pin_plan(output, plan_sha, runs):
    marker = output / ".plan.json"
    identity = {"schema_version": SCHEMA, "plan_sha256": plan_sha, "runs": len(runs)}
    if marker.exists():
        if json.loads(marker.read_bytes()) != identity:
            raise ValueError("output directory belongs to a different campaign plan")
        return
    if any(not child.name.startswith(".") for child in output.iterdir()):
        raise ValueError("existing published runs lack a pinned plan")
    with tempfile.TemporaryDirectory(prefix=".plan-", dir=output) as path:
        partial = Path(path) / "plan.json"
        with partial.open("wb") as stream:
            stream.write(canonical(identity))
            stream.flush()
            os.fsync(stream.fileno())
        os.rename(partial, marker)
        sync_directory(output)


def execute(binary, plan_path, output):
    plan, plan_sha = plan_read(plan_path)
    if digest(binary) != plan["binary_sha256"]:
        raise ValueError("simulator binary does not match the plan")
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".campaign.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pin_plan(output, plan_sha, plan["runs"])
        for run in plan["runs"]:
            paths = input_paths(run, plan_path.parent)
            print(run["id"], run_case(plan, run, paths, binary, output), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        execute(args.binary.resolve(strict=True), args.plan.resolve(strict=True), args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"campaign: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

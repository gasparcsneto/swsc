#!/usr/bin/env python3
"""Run or resume complete SWSC runs using a pinned plan and verified artifacts."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import archive_result
import hsf_result


SCHEMA = 1
ARCHIVE_SCHEMA = 2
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
    schema = plan.get("schema_version") if isinstance(plan, dict) else None
    if type(schema) is not int or schema not in (SCHEMA, ARCHIVE_SCHEMA):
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
        if schema == ARCHIVE_SCHEMA:
            if run.get("profile") not in ("baseline", "hsf"):
                raise ValueError(f"{ident}: invalid campaign profile")
            if run["profile"] == "baseline" and ({"policy", "policy_sha256"} & run.keys()):
                raise ValueError(f"{ident}: baseline plan cannot specify an HSF policy")
        for field in input_fields(run, schema == ARCHIVE_SCHEMA):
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


def stream_summary(path, header, expected_offers, *, expected_horizon=None):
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
    horizon = footer.get("horizon_cycles")
    if expected_horizon is not None and (type(horizon) is not int or horizon != expected_horizon):
        raise ValueError("result horizon disagrees with pinned scenario")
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


def input_fields(run, archived):
    if archived and run.get("profile") == "hsf":
        return ("scenario", "trace", "policy")
    return ("scenario", "trace")


def input_paths(run, plan_dir, archived):
    fields = input_fields(run, archived)
    paths = tuple((plan_dir / run[field]).resolve(strict=True) for field in fields)
    verify_inputs(run, paths, archived)
    return paths


def verify_inputs(run, paths, archived):
    for field, path in zip(input_fields(run, archived), paths, strict=True):
        if not path.is_file() or digest(path) != run[f"{field}_sha256"]:
            raise ValueError(f"{run['id']}: {field} bytes disagree with plan")


def publish_scenario(binary, plan, run, scenario, output):
    subprocess.run([
        binary, "publish", "--scenario", scenario, "--output", output, "--commit", plan["commit"],
    ], check=True)
    configuration = json.loads(output.read_bytes())
    scenario_sha = configuration.get("scenario_sha256")
    if configuration.get("commit") != plan["commit"] or not hex_string(scenario_sha, 64):
        raise ValueError("unexpected scenario manifest")
    traffic = configuration.get("scenario", {}).get("traffic", {})
    if any(traffic.get(field) != run[field] for field in ("traffic_seed", "fault_seed")):
        raise ValueError(f"{run['id']}: plan seed disagrees with scenario")
    return configuration


def pinned_horizon(configuration):
    horizon = configuration.get("budgets", {}).get("horizon_cycles")
    if type(horizon) is not int or not 0 < horizon <= 1 << 32:
        raise ValueError("invalid horizon in pinned scenario")
    return horizon


def pinned_controls(policy):
    with policy.open("rb") as source:
        raw = source.read((1 << 22) + 1)
    if len(raw) > 1 << 22:
        raise ValueError("HSF policy exceeds the configured input limit")
    settings = json.loads(raw)
    hsf = settings.get("hsf") if isinstance(settings, dict) else None
    controls = hsf.get("controls") if isinstance(hsf, dict) else None
    if not isinstance(controls, list):
        raise ValueError("expected control list in pinned HSF policy")
    return controls


def run_case(plan, run, paths, binary, output):
    scenario, trace = paths[:2]
    archived = plan["schema_version"] == ARCHIVE_SCHEMA
    protected = archived and run.get("profile") == "hsf"
    expected = {"expected_controls": pinned_controls(paths[2])} if protected else {}

    def summarize(path, header, offered):
        checker = hsf_result.stream_summary if protected else stream_summary
        return checker(path, header, offered, **expected)

    identity = {
        "schema_version": plan["schema_version"],
        "commit": plan["commit"],
        "binary_sha256": plan["binary_sha256"],
        "id": run["id"],
        "traffic_seed": run["traffic_seed"],
        "fault_seed": run["fault_seed"],
        "scenario_input_sha256": run["scenario_sha256"],
        "trace_sha256": run["trace_sha256"],
        "offered": run["offered"],
    }
    header = {"schema_version": 2 if protected else 1, "commit": plan["commit"],
              "trace_sha256": run["trace_sha256"]}
    if archived:
        identity["profile"] = run["profile"]
    if protected:
        identity["policy_sha256"] = run["policy_sha256"]
        header["policy_sha256"] = run["policy_sha256"]
    target = output / run["id"]
    if target.is_symlink():
        raise ValueError(f"{run['id']}: checkpoint must be a directory in the campaign")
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
        if archived:
            with tempfile.TemporaryDirectory(prefix=".verify-scenario-", dir=output) as tmp:
                publication = Path(tmp) / "scenario.json"
                configuration = publish_scenario(binary, plan, run, scenario, publication)
                if configuration["scenario_sha256"] != scenario_sha or (
                    digest(publication) != manifest["scenario_manifest_sha256"]
                ):
                    raise ValueError(f"{run['id']}: checkpoint scenario differs from pinned input")
                expected["expected_horizon"] = pinned_horizon(configuration)
            summary = archive_summary(output, manifest, header, run["offered"], summarize)
        else:
            summary = summarize(target / "result.jsonl", header, run["offered"])
        if manifest.get("result") != summary:
            raise ValueError(f"{run['id']}: previous run failed integrity verification")
        return "verified"

    with tempfile.TemporaryDirectory(prefix=".swsc-run-", dir=output) as staging_path:
        staging = Path(staging_path)
        publication = staging / "scenario.json"
        configuration = publish_scenario(binary, plan, run, scenario, publication)
        scenario_sha = configuration["scenario_sha256"]
        header["scenario_sha256"] = scenario_sha
        if archived:
            expected["expected_horizon"] = pinned_horizon(configuration)
        result = staging / "result.jsonl"
        command = [
            binary, "hsf-stream" if protected else "stream", "--scenario", scenario, "--trace", trace,
            "--trace-sha256", run["trace_sha256"], "--output", result, "--commit", plan["commit"],
        ]
        if protected:
            command.extend(("--policy", paths[2]))
        subprocess.run(command, check=True)
        verify_inputs(run, paths, archived)
        if digest(binary) != plan["binary_sha256"]:
            raise ValueError("simulator binary changed during execution")
        summary = summarize(result, header, run["offered"])
        manifest = {
            "identity": identity,
            "scenario_sha256": scenario_sha,
            "scenario_manifest_sha256": digest(publication),
            "result": summary,
        }
        sync_paths = [publication]
        if archived:
            entry = archive_result.publish(result, output / ".archives", summary["sha256"])
            archive = archive_result.metadata(entry)
            if archive["raw"] != {"sha256": summary["sha256"], "bytes": summary["bytes"]}:
                raise ValueError("archive publication does not match verified raw result")
            manifest["archive"] = archive
            result.unlink()
        else:
            sync_paths.append(result)
        manifest_path = staging / "manifest.json"
        manifest_path.write_bytes(canonical(manifest))
        for artifact in (*sync_paths, manifest_path):
            with artifact.open("rb") as stored:
                os.fsync(stored.fileno())
        sync_directory(staging)
        os.rename(staging, target)
        sync_directory(output)
    return "completed"


def archive_summary(output, checkpoint, header, offered, summarize):
    expected = checkpoint.get("result")
    if not isinstance(expected, dict) or not hex_string(expected.get("sha256"), 64):
        raise ValueError("invalid archived run digest")
    if type(expected.get("bytes")) is not int or expected["bytes"] < 1:
        raise ValueError("invalid archived run length")
    entry = output / ".archives" / expected["sha256"]
    archive = archive_result.metadata(entry)
    if checkpoint.get("archive") != archive or archive["raw"] != {
        "sha256": expected["sha256"], "bytes": expected["bytes"],
    }:
        raise ValueError("archive metadata disagrees with checkpoint")
    if shutil.disk_usage(output).free < archive["raw"]["bytes"]:
        raise ValueError("insufficient free space to verify archived result")
    with tempfile.TemporaryDirectory(prefix=".verify-run-", dir=output) as tmp:
        restored = archive_result.restore(entry, Path(tmp) / "result.jsonl")
        if archive_result.metadata(entry) != archive:
            raise ValueError("archive metadata changed during restoration")
        return summarize(restored, header, offered)


def pin_plan(output, plan_sha, runs, schema):
    marker = output / ".plan.json"
    identity = {"schema_version": schema, "plan_sha256": plan_sha, "runs": len(runs)}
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


def execute(binary, plan_path, output, batch_size=None, minimum_free=0):
    plan, plan_sha = plan_read(plan_path)
    if digest(binary) != plan["binary_sha256"]:
        raise ValueError("simulator binary does not match the plan")
    archived = plan["schema_version"] == ARCHIVE_SCHEMA
    output.mkdir(parents=True, exist_ok=True, mode=0o700 if archived else 0o777)
    with (output / ".campaign.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pin_plan(output, plan_sha, plan["runs"], plan["schema_version"])
        completed = 0
        for index, run in enumerate(plan["runs"]):
            target = output / run["id"]
            if not (target.exists() or target.is_symlink()):
                if batch_size is not None and completed == batch_size:
                    left = len(plan["runs"]) - index
                    print(f"batch complete: {completed} new runs; pending {left}", flush=True)
                    return
                free = shutil.disk_usage(output).free
                if free < minimum_free:
                    raise ValueError(f"{run['id']}: insufficient free space ({free} < {minimum_free} bytes)")
            paths = input_paths(run, plan_path.parent, archived)
            status = run_case(plan, run, paths, binary, output)
            completed += status == "completed"
            print(run["id"], status, flush=True)
        if batch_size is not None:
            print(f"batch complete: {completed} new runs; pending 0", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--min-free-bytes", type=int, default=0)
    args = parser.parse_args()
    if (args.batch_size is not None and args.batch_size < 1) or args.min_free_bytes < 0:
        parser.error("batch size must be positive and minimum free bytes nonnegative")
    try:
        execute(args.binary.resolve(strict=True), args.plan.resolve(strict=True), args.output,
                args.batch_size, args.min_free_bytes)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"campaign: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

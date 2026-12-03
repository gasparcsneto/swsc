#!/usr/bin/env python3
"""Bounded worker/collector rehearsal with four disposable publisher fixtures."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tests"), str(REPO / "tools")]
from campaign_v2_test import Fixture, write_json
import archive_result
import evidence_index as index

PACKET_LIMIT = 32_768
RAW_LIMIT = 8_192
SHARD_SIZE = 2


def need(condition, message):
    if not condition:
        raise ValueError(message)


def rejected(operation, error, message):
    try:
        operation()
    except error as failure:
        need(message in str(failure), "unexpected rejection")
    else:
        raise ValueError("unsafe operation accepted")


def put_once(path, content):
    """The pilot coordinator is the only writer in this private temporary root."""
    try:
        with path.open("xb") as stream:
            stream.write(content)
    except FileExistsError:
        need(path.read_bytes() == content, "conflicting duplicate")
        return False
    return True


def produce(fixture, plan, plan_sha, shard):
    start = shard * SHARD_SIZE
    fixture.plan = {**plan, "runs": plan["runs"][start:start + SHARD_SIZE]}
    first, second = fixture.plan["runs"]
    completed = fixture.launch("--batch-size", "1")
    need(completed.returncode == 0 and f'{first["id"]} completed' in completed.stdout,
         "first batch did not complete")
    sealed = fixture.output / first["id"] / "manifest.json"
    original = sealed.read_bytes()
    stamp = sealed.stat().st_mtime_ns
    trace = fixture.directory / second["trace"]
    held = trace.with_suffix(".held")
    trace.rename(held)
    try:
        interrupted = fixture.launch("--batch-size", "1")
        need(interrupted.returncode != 0 and not (fixture.output / second["id"]).exists(),
             "missing second input did not stop the worker")
    finally:
        held.rename(trace)
    resumed = fixture.launch("--batch-size", "1")
    need(resumed.returncode == 0 and f'{first["id"]} verified' in resumed.stdout
         and f'{second["id"]} completed' in resumed.stdout, "resume did not finish only the next run")
    retry = fixture.launch("--batch-size", "1")
    need(retry.returncode == 0 and "batch complete: 0 new runs; pending 0" in retry.stdout
         and all(f'{run["id"]} verified' in retry.stdout for run in (first, second)),
         "completed work was not idempotent")
    need(sealed.read_bytes() == original and sealed.stat().st_mtime_ns == stamp
         and len(fixture.archived()) == SHARD_SIZE, "resume replaced the first publication")

    runs = []
    for run in (first, second):
        manifest = json.loads((fixture.output / run["id"] / "manifest.json").read_bytes())
        result = manifest["result"]
        need(index.is_hex(result["sha256"]) and 0 < result["bytes"] <= RAW_LIMIT,
             "unexpected fixture result volume")
        entry = fixture.output / ".archives" / result["sha256"]
        need(archive_result.verify(entry) == manifest["archive"], "archive identity mismatch")
        raw_path = fixture.directory / f'restored-{run["id"]}.jsonl'
        archive_result.restore(entry, raw_path)
        runs.append({"manifest": manifest, "raw": base64.b64encode(raw_path.read_bytes()).decode()})
    packet = index.canonical({
        "schema_version": 1, "scope": "synthetic-only", "workflow": os.environ["GITHUB_RUN_ID"],
        "shard": shard, "plan_sha256": plan_sha,
        "worker_plan_sha256": index.sha256(fixture.plan_path.read_bytes()), "runs": runs,
    })
    need(len(packet) <= PACKET_LIMIT, "synthetic packet exceeds transfer budget")
    encoded = base64.b64encode(packet).decode()
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="ascii") as outputs:
        outputs.write(f"shard_{shard}={index.sha256(packet)}:{encoded}\n")
    print(f"Shard {shard}: interrupted, resumed, and verified duplicate retry; two synthetic results")


def collect_packet(fixture, plan, plan_sha, entries, shard, receipts, artifacts):
    name = f"SHARD_{shard}"
    expected, sep, encoded = os.environ.get(name, "").partition(":")
    need(sep and index.is_hex(expected) and len(encoded) <= 4 * ((PACKET_LIMIT + 2) // 3),
         "missing or oversized synthetic packet")
    packet = base64.b64decode(encoded, validate=True)
    need(len(packet) <= PACKET_LIMIT and index.sha256(packet) == expected, "packet digest mismatch")
    parsed = json.loads(packet)
    need(index.canonical(parsed) == packet
         and parsed["scope"] == "synthetic-only" and parsed["schema_version"] == 1
         and parsed["workflow"] == os.environ["GITHUB_RUN_ID"]
         and parsed["plan_sha256"] == plan_sha and parsed["shard"] == shard,
         "packet does not belong to this pilot shard")
    start = shard * SHARD_SIZE
    worker_plan = fixture.directory / f"worker-{shard}.json"
    write_json(worker_plan, {**plan, "runs": plan["runs"][start:start + SHARD_SIZE]})
    worker_sha = index.sha256(worker_plan.read_bytes())
    need(parsed["worker_plan_sha256"] == worker_sha, "worker plan digest mismatch")
    mapped = {"simulator_commit": "commit", "scenario_sha256": "scenario_input_sha256"}
    for (ident, identity), row in zip(entries[start:start + SHARD_SIZE], parsed["runs"], strict=True):
        manifest = row["manifest"]
        bound = manifest["identity"]
        need(bound["id"] == ident and bound["schema_version"] == 2
             and all(bound.get(mapped.get(key, key)) == value for key, value in identity.items()),
             "producer identity differs from the global plan")
        encoded = row["raw"]
        need(len(encoded) <= 4 * ((RAW_LIMIT + 2) // 3), "oversized raw fixture")
        raw = base64.b64decode(encoded, validate=True)
        original = {"bytes": len(raw), "sha256": index.sha256(raw)}
        need(0 < len(raw) <= RAW_LIMIT and all(manifest["result"][key] == value for key, value in original.items()),
             "producer result digest mismatch")
        path = artifacts / f"{ident}.jsonl"
        put_once(path, raw)
        put_once(receipts / f"{ident}.json", index.canonical({
            "schema_version": 1, "id": ident, "plan_sha256": plan_sha, "identity": identity,
            "original": original, "artifacts": [{"path": path.name, "kind": "raw", **original}],
        }))
    return packet


def recover(fixture, plan, plan_sha):
    root = fixture.directory
    plan_path, receipts, artifacts = (root / name for name in ("global.json", "receipts", "evidence"))
    receipts.mkdir()
    artifacts.mkdir()
    plan_path.write_bytes(index.canonical(plan))
    entries = index.read_plan(plan_path, plan_sha)
    database = root / "ledger.sqlite"
    genesis = index.init(database, plan_path, plan_sha)["checkpoint_sha256"]

    late = collect_packet(fixture, plan, plan_sha, entries, 1, receipts, artifacts)
    rejected(lambda: index.append(database, plan_sha, genesis, receipts, artifacts, 2),
             FileNotFoundError, entries[0][0])
    need(index.audit(database, plan_path, plan_sha, genesis, artifacts, receipts=receipts)
         ["checkpoint"]["indexed"] == 0, "gap advanced the checkpoint")
    need(late == collect_packet(fixture, plan, plan_sha, entries, 1, receipts, artifacts),
         "retry changed the late shard")
    sample = artifacts / f"{entries[2][0]}.jsonl"
    original = sample.read_bytes()
    altered = bytes([original[0] ^ 1]) + original[1:]
    rejected(lambda: put_once(sample, altered), ValueError, "conflicting duplicate")
    need(sample.read_bytes() == original, "conflict overwrote accepted bytes")

    collect_packet(fixture, plan, plan_sha, entries, 0, receipts, artifacts)
    external = index.append(database, plan_sha, genesis, receipts, artifacts, 2)["checkpoint_sha256"]
    unpublished = index.append(database, plan_sha, external, receipts, artifacts, 2)
    rejected(lambda: index.append(database, plan_sha, external, receipts, artifacts, 1),
             ValueError, "external anchor")
    fresh = root / "fresh.sqlite"
    index.recover(fresh, plan_path, plan_sha, external, receipts, artifacts, 2)
    final = index.append(fresh, plan_sha, external, receipts, artifacts, 2)
    anchor = final["checkpoint_sha256"]
    need(final["checkpoint"] == unpublished["checkpoint"] and anchor == unpublished["checkpoint_sha256"],
         "reattaching the unanchored suffix changed the checkpoint")
    rejected(lambda: index.append(fresh, plan_sha, anchor, receipts, artifacts, 1),
             ValueError, "remaining frozen plan")
    sample.write_bytes(altered)
    rejected(lambda: index.audit(fresh, plan_path, plan_sha, anchor, artifacts, receipts=receipts),
             ValueError, "artifact SHA-256 mismatch")
    sample.write_bytes(original)
    audit = index.audit(fresh, plan_path, plan_sha, anchor, artifacts, receipts=receipts, require_complete=True)
    need(audit["checkpoint"]["indexed"] == 4, "incomplete synthetic recovery")
    print("Independent collector: four synthetic results restored; gap, conflict, stale anchor and tampering rejected")

    # Derive a scheduler view without executing any row of the real frozen plan.
    frozen = root / "c07-plan.json"
    subprocess.run([sys.executable, "-B", "benchmarks/c07/plan_candidate.py", "--check", "--plan-out",
                    str(frozen)], cwd=REPO, check=True, capture_output=True, timeout=120)
    pin = json.loads((REPO / "benchmarks/c07/execution-candidate-v1.json").read_bytes())["plan_sha256"]
    entries = index.read_plan(frozen, pin)
    primary = [(pos, ident) for pos, (ident, _) in enumerate(entries, 1) if ident.startswith("primary-")]
    need(len(entries) == 11_070 and [pos for pos, _ in primary] == list(range(511, 10_111)),
         "frozen C07 primary order differs")
    shards = [primary[start:start + 100] for start in range(0, len(primary), 100)]
    partition_sha = index.sha256(index.canonical({"plan_sha256": pin, "primary_partitions": shards}))
    print(f"C07 scheduler view: 96 partitions, 9600 primary IDs, SHA-256 {partition_sha}, campaign receipts: 0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--shard", type=int, choices=(0, 1), help="omit to run the independent collector")
    args = parser.parse_args()
    revision = os.environ["SWSC_EXPECTED_SHA"]
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    need(re.fullmatch("[0-9a-f]{40}", revision) and actual == revision, "unexpected checkout revision")
    os.umask(0o077)
    fixture = Fixture()
    try:
        fixture.prepare(args.binary.resolve(strict=True))
        fixture.plan["commit"] = revision
        for ordinal in range(4):
            fixture.add(f"synthetic-dist-{ordinal}", profile="hsf" if ordinal % 2 else "baseline", marker=71 + ordinal)
        plan = fixture.plan
        plan_sha = index.sha256(index.canonical(plan))
        if args.shard is None:
            recover(fixture, plan, plan_sha)
        else:
            produce(fixture, plan, plan_sha, args.shard)
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        # Public logs expose status only. Packet and raw bytes stay out of diagnostics.
        raise SystemExit(f"Distributed synthetic qualification failed ({type(error).__name__})") from None

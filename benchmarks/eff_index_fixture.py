#!/usr/bin/env python3
"""Measure a closed, synthetic 9,600-receipt P2-INDEX workload."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import sqlite3
import sys
import tempfile
from time import perf_counter


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import evidence_index as index


RUNS = 9_600
RAW = b'{"record":"synthetic","name":"P2-INDEX closed fixture"}\n'
COMMIT = "4" * 40
BINARY = "a" * 64


def measured(callback, *args, **keywords):
    started = perf_counter()
    result = callback(*args, **keywords)
    return result, round(perf_counter() - started, 6)


def workload(root):
    paths = {name: root / name for name in ("artifacts", "receipts")}
    for directory in paths.values():
        directory.mkdir(mode=0o700)
    artifact = paths["artifacts"] / "raw.jsonl"
    artifact.write_bytes(RAW)
    original = {"bytes": len(RAW), "sha256": hashlib.sha256(RAW).hexdigest()}
    cases = []
    for number in range(RUNS):
        profile = "baseline" if number % 2 == 0 else "hsf"
        cases.append({
            "id": f"synthetic-{number:04d}", "profile": profile,
            "scenario_sha256": f"{number // 100:064x}", "trace_sha256": f"{number:064x}",
            "traffic_seed": number % 30, "fault_seed": number // 30,
            "offered": number + 1,
            **({"policy_sha256": f"{1 + number // 100:064x}"} if profile == "hsf" else {}),
        })
    frozen = root / "plan.json"
    raw_plan = index.canonical({"schema_version": 2, "commit": COMMIT,
                                "binary_sha256": BINARY, "runs": cases})
    frozen.write_bytes(raw_plan)
    plan_digest = hashlib.sha256(raw_plan).hexdigest()
    sizes = []
    for case in cases:
        identity = {
            **{key: case[key] for key in ("profile", "scenario_sha256", "trace_sha256",
                                         "traffic_seed", "fault_seed", "offered")},
            "policy_sha256": case.get("policy_sha256"),
            "simulator_commit": COMMIT,
            "binary_sha256": BINARY,
        }
        receipt = {
            "schema_version": 1,
            "id": case["id"], "plan_sha256": plan_digest, "identity": identity,
            "original": original,
            "artifacts": [{"kind": "raw", "path": artifact.name, **original}],
        }
        raw_receipt = index.canonical(receipt)
        (paths["receipts"] / f"{case['id']}.json").write_bytes(raw_receipt)
        sizes.append(len(raw_receipt))
    return paths, frozen, plan_digest, sizes


def physical_bytes(root):
    return sum(path.stat().st_blocks * 512 for path in root.rglob("*") if path.is_file())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()
    batch = args.batch_size
    if not 1 <= batch <= index.MAX_BATCH or RUNS % batch:
        parser.error("batch size must divide the 9,600-receipt fixture")
    with tempfile.TemporaryDirectory(prefix="swsc-eff-index-fixture-") as folder:
        root = Path(folder)
        (paths, frozen, plan_digest, sizes), generation_time = measured(workload, root)
        database = root / "evidence.sqlite"
        initial, init_time = measured(index.init, database, frozen, plan_digest)
        anchor = initial["checkpoint_sha256"]
        totals = dict.fromkeys(initial["work"], 0)
        first, last = None, None
        started = perf_counter()
        for _ in range(RUNS // batch):
            current = index.append(database, plan_digest, anchor, paths["receipts"], paths["artifacts"], batch)
            if first is None:
                first = current["work"]
            last = current["work"]
            anchor = current["checkpoint_sha256"]
            for field in totals:
                totals[field] += current["work"][field]
        appending = round(perf_counter() - started, 6)
        audit, audit_time = measured(index.audit, database, frozen, plan_digest, anchor,
                                     paths["artifacts"], receipts=paths["receipts"], require_complete=True)
        assert audit["checkpoint"]["indexed"] == RUNS
        assert totals["receipts_read"] == totals["plan_entries_read"] == RUNS
        assert totals["tip_rows_read"] == RUNS // batch - 1
        restored = root / "recovered.sqlite"
        recovered, recovery_time = measured(index.recover, restored, frozen, plan_digest, anchor,
                                             paths["receipts"], paths["artifacts"], RUNS)
        assert recovered["checkpoint_sha256"] == anchor

        prefix_work = sum(range(batch, RUNS + 1, batch))
        prefix_receipt_bytes = sum(size * (RUNS // batch - i // batch) for i, size in enumerate(sizes))
        print(json.dumps({
            "fixture": {"receipts": RUNS, "batch_size": batch, "batches": RUNS // batch,
                        "plan_sha256": plan_digest, "checkpoint_sha256": anchor,
                        "raw_bytes_per_receipt": len(RAW)},
            "elapsed_seconds": {"generate": generation_time, "init": init_time,
                                "append": appending, "audit": audit_time, "recover": recovery_time},
            "measured_work": {
                "append_totals": totals, "first_batch": first, "last_batch": last,
                "integral_audit": audit["work"], "recovery": recovered["work"],
            },
            "projected_full_prefix_reread": {
                "receipts": prefix_work, "receipt_bytes": prefix_receipt_bytes,
                "artifact_bytes": prefix_work * len(RAW),
            },
            "limits_observed": {
                "index_bytes": database.stat().st_size, "recovered_index_bytes": restored.stat().st_size,
                "retained_allocated_bytes": physical_bytes(root),
                "peak_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            },
            "environment": {
                "python": ".".join(str(part) for part in sys.version_info[:3]),
                "sqlite": sqlite3.sqlite_version, "os": os.uname().sysname, "arch": os.uname().machine,
            },
        }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

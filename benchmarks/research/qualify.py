#!/usr/bin/env python3
"""Measure a bounded, public-fixture batch with the existing SWSC producer and index."""

import argparse
from datetime import datetime, timezone
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools")]
import archive_result
import evidence_index as index

GIB = 1 << 30
SOURCE = "787740ebe6dd2b03b870bc03944b0ae4eafd9740"
BINARY_SHA = "38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8"
FROZEN_PLAN = "91bbb10c9873cea6b24acf3765afe98231de96ef96f96980ab15cb41ce917b6a"


def require(condition, error):
    if not condition:
        raise ValueError(error)


def record(path, document):
    with path.open("xb") as stream:
        stream.write(index.canonical(document))


def file_pin(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest(), os.fstat(stream.fileno()).st_size


def descriptor(root, path, kind):
    digest, size = file_pin(path)
    return {"kind": kind, "path": path.relative_to(root).as_posix(), "sha256": digest, "bytes": size}


def make_plan(work):
    inputs = work / "inputs"
    subprocess.run([sys.executable, "-B", ROOT / "benchmarks/hsf_cap/prepare.py",
                    "--out", inputs], check=True, timeout=120)
    mesh = work / "mesh16"
    subprocess.run([sys.executable, "-B", ROOT / "benchmarks/cap04/fixture.py", mesh],
                   check=True, timeout=120)
    runs = []

    def add(label, scenario, source, limit, policy=None):
        trace = work / f"{label}.jsonl"
        with source.open("rb") as original, trace.open("xb") as prefix:
            prefix.writelines(islice(original, limit + 1))
        with trace.open("rb") as stream:
            count = sum(1 for _ in stream) - 1
        require(count == limit, f"incomplete public prefix: {label}")
        config = json.loads(scenario.read_bytes())
        row = {"id": f"research-qual-{label}", "profile": "hsf" if policy else "baseline",
               "offered": count, "traffic_seed": config["traffic"]["traffic_seed"],
               "fault_seed": config["traffic"]["fault_seed"]}
        for field, path in (("scenario", scenario), ("trace", trace), ("policy", policy)):
            if path is not None:
                pinned = descriptor(work, path, field)
                row[field] = pinned["path"]
                row[f"{field}_sha256"] = pinned["sha256"]
        runs.append(row)

    # Exercise a large baseline first so the next run can be interrupted predictably.
    add("16-xy", mesh / "xy.json", mesh / "trace.jsonl", 16_384)
    add("16-updown", mesh / "up_down.json", mesh / "trace.jsonl", 16_384)
    for label, case in zip(("8-low", "8-high"), json.loads(
            (inputs / "inputs.json").read_bytes())["cases"], strict=True):
        limit = min(case["offers"], 12_288)
        add(f"{label}-baseline", inputs / case["baseline"]["path"],
            inputs / case["original"]["path"], limit)
        add(f"{label}-hsf", inputs / case["scenario"]["path"],
            inputs / case["wire"]["path"], limit, inputs / case["policy"]["path"])
    plan = work / "plan.json"
    record(plan, {"schema_version": 2, "commit": SOURCE, "binary_sha256": BINARY_SHA, "runs": runs})
    require(file_pin(plan)[0] != FROZEN_PLAN, "campaign plan is outside the pilot")
    return plan, runs


def allocation(root):
    return sum(item.stat(follow_symlinks=False).st_blocks * 512 for item in root.rglob("*"))


def admit(root, minimum):
    require(shutil.disk_usage(root).free >= minimum, "no room above the reserve for bounded staging")


def execute(command, output, log, mode="normal"):
    resource_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.monotonic()
    peak = allocation(output)
    interrupted = False
    with log.open("xb") as stream, subprocess.Popen(
            command, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True) as child:
        try:
            while child.poll() is None:
                try:
                    peak = max(peak, allocation(output))
                    if mode == "interrupt" and any(
                            item.stat().st_size > 0 for item in output.glob(".swsc-run-*/result.jsonl")):
                        os.killpg(child.pid, signal.SIGKILL)
                        interrupted = True
                        break
                except FileNotFoundError:
                    pass  # The producer can publish or remove its staging between samples.
                require(time.monotonic() - started < 120, "producer exceeded the qualification timeout")
                time.sleep(0.01)
        finally:
            if child.poll() is None and not interrupted:
                os.killpg(child.pid, signal.SIGKILL)
            status = child.wait()
    require(status == {"normal": 0, "interrupt": -9, "reserve": 1}[mode],
            f"unexpected producer status {status}: {log.name}")
    require(mode != "interrupt" or interrupted, "interruption boundary was not reached")
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return {"seconds": round(time.monotonic() - started, 6),
            "user_seconds": round(after.ru_utime - resource_before.ru_utime, 6),
            "system_seconds": round(after.ru_stime - resource_before.ru_stime, 6),
            "child_rss_highwater_kib": after.ru_maxrss,
            "sampled_allocated_peak_bytes": max(peak, allocation(output)), "exit_code": status}


def qualify(binary, work, reserve):
    require(platform.system() == "Linux" and platform.machine() == "x86_64",
            "the pilot measures Linux x86-64")
    require(file_pin(binary)[0] == BINARY_SHA, "ELF does not match the selected candidate")
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    admit(work.parent, reserve + 2 * GIB)
    work.mkdir(mode=0o700)
    plan, runs = make_plan(work)
    plan_sha = file_pin(plan)[0]
    input_allocation = allocation(work)
    output, receipts, logs = (work / name for name in ("runs", "receipts", "logs"))
    output.mkdir(mode=0o700)
    receipts.mkdir(mode=0o700)
    logs.mkdir(mode=0o700)
    base = [sys.executable, "-B", ROOT / "tools/campaign.py", "--binary", binary, "--plan", plan]
    command = [*base, "--output", output, "--batch-size", "1", "--min-free-bytes"]
    minimum = reserve + GIB

    def batch(label, mode="normal"):
        admit(work, minimum)
        return execute([*command, str(minimum)], output, logs / f"{label}.txt", mode)

    events = {}
    events["reserve_rejection"] = execute([*command, str(shutil.disk_usage(output).total + 1)],
                                         output, logs / "reserve.txt", "reserve")
    require("insufficient free space" in (logs / "reserve.txt").read_text(), "wrong reserve failure")
    events["first"] = batch("first")
    first = output / runs[0]["id"] / "manifest.json"
    before = (file_pin(first), first.stat().st_mtime_ns)
    events["interrupted"] = batch("interrupted", "interrupt")
    require(not (output / runs[1]["id"]).exists(), "interrupted case was published")
    for row in runs[1:]:
        ident = row["id"]
        events[ident] = batch(ident)
    require(before == (file_pin(first), first.stat().st_mtime_ns), "resume replaced a result")
    events["verified_retry"] = batch("retry")
    require((logs / "retry.txt").read_text().count(" verified\n") == len(runs), "retry reran a result")

    replica = work / "repeated"
    admit(work, minimum)
    events["reproduction"] = execute([*base, "--output", replica, "--min-free-bytes", str(minimum)],
                                     replica, logs / "reproduction.txt")
    cases = []
    for ident, expected in index.read_plan(plan, plan_sha):
        manifest = output / ident / "manifest.json"
        scenario = output / ident / "scenario.json"
        require(file_pin(manifest) == file_pin(replica / ident / "manifest.json"),
                f"fresh result diverged: {ident}")
        data = json.loads(manifest.read_bytes())
        aliases = {"simulator_commit": "commit", "scenario_sha256": "scenario_input_sha256"}
        require(data["identity"]["id"] == ident and all(
            data["identity"].get(aliases.get(key, key)) == value for key, value in expected.items()),
            f"invalid producer identity: {ident}")
        require(file_pin(scenario)[0] == data["scenario_manifest_sha256"], "scenario differs")
        raw = {key: data["result"][key] for key in ("sha256", "bytes")}
        entry = output / ".archives" / raw["sha256"]
        archive = archive_result.verify(entry)
        require(archive == data["archive"] and archive["raw"] == raw, f"archive differs: {ident}")
        require(file_pin(replica / ".archives" / raw["sha256"] / "result.zst")[0] ==
                archive["compressed"]["sha256"], f"fresh archive diverged: {ident}")
        members = [descriptor(output, entry / "manifest.json", "archive_manifest"),
                   descriptor(output, entry / "result.zst", "archive_payload"),
                   descriptor(output, manifest, "other"), descriptor(output, scenario, "other")]
        record(receipts / f"{ident}.json", {"schema_version": 1, "id": ident, "plan_sha256": plan_sha,
                                           "identity": expected, "original": raw, "artifacts": members})
        cases.append({"id": ident, "offers": expected["offered"], "profile": expected["profile"],
                      "raw": raw, "zstd": archive["compressed"], "inputs": expected})

    db = work / "index.sqlite"
    anchor = index.init(db, plan, plan_sha)["checkpoint_sha256"]
    first_anchor = index.append(db, plan_sha, anchor, receipts, output, 1)["checkpoint_sha256"]
    final = index.append(db, plan_sha, first_anchor, receipts, output, len(runs) - 1)["checkpoint_sha256"]
    record(work / "checkpoint.json", {"plan_sha256": plan_sha, "checkpoint_sha256": final})
    recovered = work / "reconstructed.sqlite"
    rebuilt = index.recover(recovered, plan, plan_sha, final, receipts, output, len(runs))
    require(rebuilt["checkpoint_sha256"] == final, "new index diverged")
    audit = index.audit(recovered, plan, plan_sha, final, output, receipts=receipts, require_complete=True)
    require(audit["checkpoint"]["indexed"] == len(runs), "rebuild lost receipts")
    dst = work / "restored.ndjson"
    original = cases[-1]["raw"]
    admit(work, reserve + original["bytes"] + GIB)
    archive_result.restore(output / ".archives" / original["sha256"], dst)
    require(file_pin(dst) == (original["sha256"], original["bytes"]), "restore differs")
    return {"schema_version": 1, "scope": "public_qualification_only", "started_at_utc": started_at,
            "harness_sha256": file_pin(Path(__file__))[0], "os": platform.system(),
            "kernel": platform.release(), "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
            "zstd": subprocess.check_output(["zstd", "--version"], text=True).strip(),
            "binary_sha256": BINARY_SHA, "plan_sha256": plan_sha, "checkpoint_sha256": final,
            "reserve_bytes": reserve, "input_allocated_bytes": input_allocation,
            "completed_work_allocated_bytes": allocation(work),
            "events": events, "cases": cases, "receipt_count": len(cases),
            "retained_allocated_bytes": sum(allocation(path) for path in (output, receipts)) + db.stat().st_blocks * 512,
            "independent_host_verified": False, "campaign_started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True, help="new local directory in an existing parent")
    parser.add_argument("--reserve-gib", type=int, default=100, help="unallocated host reserve (default 100 GiB)")
    args = parser.parse_args()
    os.umask(0o077)
    if args.reserve_gib < 1:
        parser.error("reserve must be at least 1 GiB")
    result = qualify(args.binary.resolve(strict=True), args.work.resolve(), args.reserve_gib * GIB)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

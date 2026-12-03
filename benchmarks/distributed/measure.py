#!/usr/bin/env python3
"""Measure bounded public CAP-04 prefixes on one Linux host, with no network."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[2]
ROUTES = ("xy", "up_down")
TRAIN = 12288
SHARDS = ((4096, 20480), (8192, 16384))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def measure(binary, commit, root):
    subprocess.run([sys.executable, "-B", REPO / "benchmarks/cap04/fixture.py", root], check=True)
    trace_rows = (root / "trace.jsonl").read_bytes().splitlines(keepends=True)
    traces = {}
    for count in sorted({TRAIN, *SHARDS[0], *SHARDS[1]}):
        trace = root / f"prefix-{count}.jsonl"
        trace.write_bytes(b"".join(trace_rows[: count + 1]))
        traces[count] = (trace, digest(trace))

    def run_shard(label, counts, workspace, start):
        rows = []
        started = time.monotonic_ns() - start
        for count in counts:
            for route in ROUTES:
                output = workspace / f"{label}-{count}-{route}.ndjson"
                trace, trace_sha = traces[count]
                result = subprocess.run(
                    [sys.executable, "-B", REPO / "benchmarks/cap06/tools/measure_run.py",
                     binary, "stream", "--scenario", root / f"{route}.json",
                     "--trace", trace, "--trace-sha256", trace_sha, "--output", output,
                     "--commit", commit],
                    env={**os.environ, "TMPDIR": str(workspace)}, capture_output=True,
                    text=True, check=True, timeout=30,
                )
                observation = json.loads(result.stderr.splitlines()[-1])
                rows.append({
                    **observation, "offers": count, "route": route,
                    "raw_bytes": output.stat().st_size, "raw_sha256": digest(output),
                })
        return {"start_ns": started, "end_ns": time.monotonic_ns() - start, "cases": rows}

    windows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for mode in ("calibration", "serial", "parallel", "parallel"):
            with tempfile.TemporaryDirectory(dir=root) as path:
                workspace = Path(path)
                groups = (("calibration", (TRAIN,)),) if mode == "calibration" else tuple(
                    (str(i), counts) for i, counts in enumerate(SHARDS)
                )
                start = time.monotonic_ns()
                if mode == "parallel":
                    jobs = [pool.submit(run_shard, label, counts, workspace, start)
                            for label, counts in groups]
                    shards = [job.result() for job in jobs]
                else:
                    shards = [run_shard(label, counts, workspace, start) for label, counts in groups]
                end = time.monotonic_ns()
                # The stream writes directly to each output. All outputs remain until
                # the end of this window, so the final allocation covers both shards.
                allocated = sum(path.stat().st_blocks * 512 for path in workspace.glob("*.ndjson"))
                windows.append({"mode": mode, "wall_ns": end - start,
                                "output_allocated_bytes": allocated, "shards": shards})

    expected = [row["raw_sha256"] for shard in windows[1]["shards"] for row in shard["cases"]]
    for window in windows[2:]:
        observed = [row["raw_sha256"] for shard in window["shards"] for row in shard["cases"]]
        if observed != expected:
            raise ValueError("parallel output differs from serial output")
    return {
        "schema_version": 1, "scope": "synthetic_local_single_host",
        "checkout": commit, "binary_sha256": digest(binary),
        "python": platform.python_version(), "kernel": platform.release(),
        "clock": "monotonic_ns", "cpu_affinity_count": len(os.sched_getaffinity(0)),
        "input_allocated_bytes": sum(path.stat().st_blocks * 512 for path in root.iterdir()),
        "fixture_sha256": {path.name: digest(path) for path in sorted(root.glob("*.json"))},
        "prefix_sha256": {count: pinned for count, (_, pinned) in traces.items()},
        "windows": windows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    source = subprocess.check_output(["git", "-C", REPO, "rev-parse", "HEAD"], text=True).strip()
    with tempfile.TemporaryDirectory(prefix="swsc-synthetic-timing-") as directory:
        print(json.dumps(measure(args.binary.resolve(strict=True), source, Path(directory)), indent=2))

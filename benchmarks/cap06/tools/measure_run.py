#!/usr/bin/env python3
"""Measure one Linux capacity-validation process without instrumenting the simulator."""

import json
import resource
import subprocess
import sys
import time

if len(sys.argv) < 2:
    raise SystemExit("usage: measure_run.py PROGRAM [ARGS ...]")

start = time.monotonic_ns()
result = subprocess.run(sys.argv[1:], check=False)
elapsed = time.monotonic_ns() - start
usage = resource.getrusage(resource.RUSAGE_CHILDREN)
metrics = {
    "wall_ns": elapsed,
    "child_user_seconds": usage.ru_utime,
    "child_system_seconds": usage.ru_stime,
    "peak_rss_kib_linux": usage.ru_maxrss,
    "status": result.returncode,
}
print(json.dumps(metrics, sort_keys=True, separators=(",", ":")), file=sys.stderr)
sys.exit(result.returncode)

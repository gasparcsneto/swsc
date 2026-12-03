#!/usr/bin/env python3
"""Measure a bounded, fully synced synthetic write and read on Darwin."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

MIB = 1 << 20
SEED = b"swsc-edge-ssd-v1"
ROOT = Path(__file__).resolve().parents[2] / ".edge-node"


def run():
    chunk = hashlib.shake_256(SEED).digest(MIB)
    repeats = 256
    size = len(chunk) * repeats
    before = shutil.disk_usage(ROOT).free
    if before < (100 << 30) + size:
        raise ValueError("insufficient capacity for 100 GiB reserve and SSD fixture")

    expected = hashlib.sha256()
    for _ in range(repeats):
        expected.update(chunk)
    with tempfile.TemporaryFile(dir=ROOT) as stream:
        started = time.monotonic_ns()
        for _ in range(repeats):
            stream.write(chunk)
        stream.flush()
        fcntl.fcntl(stream, fcntl.F_FULLFSYNC)
        write_ns = time.monotonic_ns() - started

        stream.seek(0)
        fcntl.fcntl(stream, fcntl.F_NOCACHE, 1)
        actual = hashlib.sha256()
        started = time.monotonic_ns()
        for block in iter(lambda: stream.read(MIB), b""):
            actual.update(block)
        read_ns = time.monotonic_ns() - started
        if actual.digest() != expected.digest():
            raise ValueError("SSD fixture readback differs")
        return {
            "seed": SEED.decode(), "bytes": size, "sha256": actual.hexdigest(),
            "allocated_bytes": os.fstat(stream.fileno()).st_blocks * 512,
            "free_before_bytes": before, "free_after_bytes": shutil.disk_usage(ROOT).free,
            "write_fullfsync_ns": write_ns, "read_nocache_and_sha256_ns": read_ns,
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

#!/usr/bin/env python3
"""Reproducible SCES local round trips, preserving sparse simulator-independent inputs."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

MIB = 1 << 20
RAW_SEGMENT = 9 * MIB
SIZES = (100, 250, 500, 1024)
ROOT = Path(__file__).resolve().parents[2]
TIMER = ROOT / "benchmarks/cap06/tools/measure_run.py"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def generate(path, size):
    # Sparse zeros model ample compressibility, while distinct 64 KiB stripes
    # exercise ordering, hashing, and repeated-object deduplication.
    with path.open("xb") as stream:
        stream.truncate(size)
        for index, start in enumerate(range(0, size, RAW_SEGMENT)):
            stream.seek(start)
            length = min(65536, size - start)
            stripe = hashlib.shake_256(b"SWSC SCES local synthetic v1\0" +
                                       (index % 11).to_bytes(4, "big")).digest(length)
            stream.write(stripe)
        stream.seek(size - 32)
        stream.write(hashlib.sha256(str(size).encode("ascii")).digest())


def measure(command):
    task = subprocess.run([sys.executable, str(TIMER), *map(str, command)],
                          capture_output=True, text=True, check=False)
    if task.returncode:
        raise RuntimeError(task.stderr.strip())
    return task.stdout.strip(), json.loads(task.stderr.splitlines()[-1])


def allocated(path):
    return sum(entry.stat().st_blocks * 512 for entry in path.rglob("*") if entry.is_file())


def run(root, binary):
    root.mkdir()
    store = root / "store"
    store.mkdir(mode=0o700)
    records = []
    for units in SIZES:
        source = root / f"synthetic-{units}MiB.bin"
        size = units * MIB
        generate(source, size)
        original = sha(source)
        before = allocated(store)
        out, pack = measure([binary, "pack", store, source])
        if out != original:
            raise ValueError("pack returned a different artifact SHA")
        manifest_path = store / "drafts" / f"{original}.json"
        draft = json.loads(manifest_path.read_bytes())
        _, publish = measure([binary, "publish", store, original])
        basename = f"{original}.json"
        finalized = store / "manifests" / basename
        if finalized.read_bytes() != manifest_path.read_bytes():
            raise ValueError("publication changed the manifest")
        _, restore = measure([
            "bash", "-euo", "pipefail", "-c",
            '"$1" restore "$2" "$3" - | cmp -- "$4" -', "sces-probe", binary, store, original, source,
        ])
        if sha(source) != original or source.stat().st_size != size:
            raise ValueError("source changed during the round trip")
        _, verify = measure([binary, "verify", store, original])
        segments = draft["segments"]
        unique = {item["stored_sha256"]: item["stored_bytes"] for item in segments}
        records.append({
            "mib": units, "raw_sha256": original, "raw_bytes": size,
            "source_allocated_bytes": source.stat().st_blocks * 512,
            "manifest_sha256": sha(finalized), "manifest_bytes": finalized.stat().st_size,
            "segments": len(segments), "distinct_stored_segments": len(unique),
            "max_stored_segment_bytes": max(unique.values()),
            "logical_stored_bytes": sum(item["stored_bytes"] for item in segments),
            "unique_stored_bytes": sum(unique.values()),
            "allocated_store_growth_bytes": allocated(store) - before,
            "allocated_store_bytes": allocated(store),
            "filesystem_free_bytes": shutil.disk_usage(root).free,
            "pack": pack, "publish": publish, "restore_cmp": restore, "verify": verify,
            "source_sha256_preserved": True, "cmp_exact": True,
        })
    return {"schema_version": 1, "fixture": "sparse_zeros_with_deterministic_stripes",
            "binary_sha256": sha(binary), "environment": "same_vm_separate_processes",
            "archive_directory_allocated_bytes": allocated(store), "cases": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.out.resolve(), args.binary.resolve(strict=True))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

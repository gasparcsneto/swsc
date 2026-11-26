#!/usr/bin/env python3
"""Generate deterministic, non-sensitive bytes for native connector probes."""

import argparse
import hashlib
import json
from pathlib import Path

MIB = 1 << 20
DOMAIN = b"SWSC native connector synthetic transfer v1\0"


def generate(root, sizes, run):
    records = []
    for units in sizes:
        size = units * MIB
        name = f"swsc-codex-{run}-{units}MiB.bin"
        path = root / name
        prefix = DOMAIN + units.to_bytes(4, "big")
        digest = hashlib.sha256()
        with path.open("xb") as handle:
            for index in range(units):
                data = hashlib.shake_256(prefix + index.to_bytes(4, "big")).digest(MIB)
                handle.write(data)
                digest.update(data)
        records.append({"name": name, "bytes": size, "sha256": digest.hexdigest(), "path": str(path)})
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--run", required=True)
    parser.add_argument("--mib", nargs="+", type=int, required=True)
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace("-", "").isalnum():
        parser.error("run names must be ASCII letters, numbers and hyphens")
    if any(not 1 <= size <= 1024 for size in args.mib) or len(set(args.mib)) != len(args.mib):
        parser.error("fixture sizes must be distinct integers between 1 and 1024 MiB")
    print(json.dumps(generate(args.root.resolve(strict=True), args.mib, args.run), sort_keys=True))


if __name__ == "__main__":
    main()

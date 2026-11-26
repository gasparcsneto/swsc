#!/usr/bin/env python3
"""Sample allocated bytes owned by REGEN capture/rebuild staging on Linux."""

import argparse
import json
import os
from pathlib import Path
import time


def allocated(root):
    total = root.stat().st_blocks * 512
    for child in root.iterdir():
        if child.is_symlink():
            raise ValueError("staging contains a symbolic link")
        total += allocated(child) if child.is_dir() else child.stat().st_blocks * 512
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    maximum = {}
    samples = 0
    while Path(f"/proc/{args.pid}").exists():
        if args.results.is_dir():
            for case in args.results.iterdir():
                for temporary in case.glob(".regen-*"):
                    try:
                        size = allocated(temporary)
                    except FileNotFoundError:
                        continue
                    values = maximum.setdefault(case.name, {})
                    kind = temporary.name.rsplit("-", 1)[0]
                    values[kind] = max(values.get(kind, 0), size)
            samples += 1
        time.sleep(0.2)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump({"interval_seconds": 0.2, "samples": samples, "cases": maximum}, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

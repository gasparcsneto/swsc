#!/usr/bin/env python3
"""Measure exact byte restoration for the experimental evidence codec."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


PINNED = (
    "hp1-seed0-prefix-65536",
    "hp1-seed0",
    "mesh8-seed29",
    "mesh16-seed29",
    "hs2-load25-seed29",
    "exploratory-mesh16-load25-seed29",
)
DIRECTED = (
    "V05-denied-read",
    "V06-replay-before-after",
    "V06-response-congested",
    "V06-reset-in-reply",
)
VARIANTS = {
    "jsonl_zstd_1": (
        'zstd -q --single-thread --check -1 -c -- "$2"',
        'zstd -q --check -dc -- "$2" | sha256sum',
    ),
    "wire": (
        '"$1" encode "$2" -',
        '"$1" decode "$2" - | sha256sum',
    ),
    "wire_zstd_1": (
        '"$1" encode "$2" - | zstd -q --single-thread --check -1 -c',
        'zstd -q --check -dc -- "$2" | "$1" decode - - | sha256sum',
    ),
}
MEASURE = Path(__file__).resolve().parent.parent / "cap06/tools/measure_run.py"


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def measure(snippet, binary, source, stdout):
    command = [
        sys.executable, str(MEASURE), "bash", "-o", "pipefail", "-c",
        snippet, "_", str(binary), str(source),
    ]
    run = subprocess.run(command, stdout=stdout, stderr=subprocess.PIPE, check=False)
    if run.returncode:
        raise RuntimeError(f"codec pipeline exited {run.returncode}: {run.stderr.decode(errors='replace')}")
    return run.stdout, json.loads(run.stderr)


def measure_case(case, binary, stage):
    source = case.pop("source")
    expected = case["expected_sha256"]
    size = source.stat().st_size
    if shutil.disk_usage(stage).free < size + (128 << 20):
        raise RuntimeError(f"insufficient conservative temporary storage envelope for {case['id']}")
    actual = digest(source)
    if expected is not None and expected != actual:
        raise ValueError(f"source digest differs from pin for {case['id']}")
    case["input_bytes"] = size
    case["original_sha256"] = actual
    case["variants"] = {}
    for name, (encode, decode) in VARIANTS.items():
        archive = stage / "probe-archive"
        with archive.open("xb") as output:
            _, encoding = measure(encode, binary, source, output)
        restored, decoding = measure(decode, binary, archive, subprocess.PIPE)
        restored_sha = restored.decode("ascii").split()[0]
        if restored_sha != actual:
            raise ValueError(f"restored digest differs for {case['id']} {name}")
        case["variants"][name] = {
            "archive_bytes": archive.stat().st_size,
            "archive_sha256": digest(archive),
            "restored_sha256": restored_sha,
            "encode": encoding,
            "decode_with_sha256": decoding,
        }
        archive.unlink()
    if digest(source) != actual:
        raise ValueError(f"source changed during measurement: {case['id']}")
    return case


def cases(regen, diversity, directed):
    if regen:
        for ident in PINNED:
            metadata = json.loads((regen / ident / "measurement.json").read_bytes())
            yield {
                "id": ident, "kind": "regen_pinned", "source": regen / ident / ident / "result.jsonl",
                "expected_sha256": metadata["original_sha256"],
                "offers": metadata["offers"], "profile": metadata["profile"],
                "classification": metadata["classification"],
            }
    if diversity:
        index = json.loads((diversity / "diversity.json").read_bytes())
        for entry in index["cases"]:
            yield {
                **{k: v for k, v in entry.items() if k not in ("result", "result_sha256")},
                "kind": "short_technical_diversity", "source": diversity / entry["result"],
                "expected_sha256": entry["result_sha256"],
            }
    if directed:
        for ident in DIRECTED:
            yield {
                "id": ident, "kind": "directed_hsf", "source": directed / ident / "result.jsonl",
                "expected_sha256": None, "profile": "hsf",
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codec", type=Path, required=True)
    parser.add_argument("--regen", type=Path)
    parser.add_argument("--diversity", type=Path)
    parser.add_argument("--directed", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    binary = args.codec.resolve(strict=True)
    if args.output.exists() or args.output.is_symlink():
        parser.error("output report already exists")
    inventory = list(cases(args.regen, args.diversity, args.directed))
    if not inventory:
        parser.error("choose at least one source group")

    measured = []
    with tempfile.TemporaryDirectory(prefix="swsc-evidence-codec-", dir=args.scratch) as temp:
        for fixture in inventory:
            result = measure_case(fixture, binary, Path(temp))
            measured.append(result)
            print(f"{result['id']}: three lossless restorations verified", flush=True)

    result = {
        "schema_version": 1,
        "status": "local_technical_controls_only",
        "measurement": {
            "encode": "write one temporary archive, no fsync in measurement",
            "decode": "pipe restoration into sha256sum (included in wall/CPU/RSS)",
            "cache": "no eviction, host page cache, sequential cases and variants",
            "rss": "largest individual process peak over the waited process tree, KiB (Linux)",
            "zstd": subprocess.check_output(["zstd", "--version"], text=True).strip(),
            "repeats": 1,
        },
        "codec_binary_sha256": digest(binary),
        "cases": measured,
    }
    with args.output.open("x") as report:
        json.dump(result, report, indent=2, sort_keys=True, allow_nan=False)
        report.write("\n")


if __name__ == "__main__":
    main()

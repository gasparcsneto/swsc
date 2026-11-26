#!/usr/bin/env python3
"""Verify existing REGEN control originals against independently rebuilt executables."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "tools/regen.py"
MEASURE = ROOT / "benchmarks/cap06/tools/measure_run.py"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def free_bytes(path):
    stats = os.statvfs(path)
    return stats.f_bavail * stats.f_frsize


def measured(arguments):
    command = [sys.executable, str(MEASURE), sys.executable, str(CLI), *map(str, arguments)]
    process = subprocess.run(command, capture_output=True, text=True)
    if process.returncode:
        raise RuntimeError(f"{arguments[0]}: {process.stderr.strip()}")
    return process.stdout.strip(), json.loads(process.stderr.splitlines()[-1])


def verify_original(path, reference):
    if digest(path) != reference:
        raise ValueError(f"historical result hash mismatch: {path}")


def run_case(case, anchor, args, destination):
    name, profile = case["id"], case["profile"]
    spec = args.bundle / case["spec"]
    original = Path(case["original"])
    source = getattr(args, f"{profile}_source")
    capture_binary = getattr(args, f"{profile}_capture_binary")
    rebuild_binary = getattr(args, f"{profile}_rebuild_binary")
    if capture_binary.resolve() == rebuild_binary.resolve():
        raise ValueError("validation requires separately built executables")
    verify_original(original, case["original_sha256"])
    manifest = destination / f"{name}.manifest.json"
    rebuilt = destination / name
    flags = ["--bundle", args.bundle, "--source", source, "--source-attestation",
             args.bundle / anchor["path"], "--source-attestation-sha256", anchor["sha256"]]
    free_before = free_bytes(destination)
    manifest_sha, capture = measured([
        "capture", "--spec", spec, "--original", original, "--output", manifest,
        "--binary", capture_binary, *flags,
    ])
    _, rebuild = measured([
        "rebuild", "--manifest", manifest, "--manifest-sha256", manifest_sha,
        "--output", rebuilt, "--binary", rebuild_binary, *flags,
    ])
    subprocess.run(["cmp", "-s", original, rebuilt / "result.jsonl"], check=True)
    result = read(manifest)
    report_path = rebuilt / "report.json"
    report = read(report_path)
    if report["verification"] != "byte_exact" or report["result_sha256"] != case["original_sha256"]:
        raise ValueError(f"{name}: verification report disagrees with published evidence")
    files = [args.bundle / f["path"] for f in result["spec"]["inputs"].values() if f is not None]
    return {
        "id": name,
        "profile": profile,
        "classification": result["spec"]["experiment"]["classification"],
        "offers": result["spec"]["experiment"]["offered"],
        "toolchain": result["provenance"]["environment"],
        "source_commit": report["source_commit"],
        "wire_commit": report["wire_commit"],
        "binary_sha256": report["binary_sha256"],
        "original_sha256": case["original_sha256"],
        "manifest_sha256": manifest_sha,
        "source_attestation_sha256": anchor["sha256"],
        "manifest_bytes": manifest.stat().st_size,
        "report_sha256": digest(report_path),
        "report_bytes": report_path.stat().st_size,
        "input_bytes": sum(path.stat().st_size for path in files),
        "observations": result["observations"],
        "capture": capture,
        "rebuild": rebuild,
        "filesystem_free_before_bytes": free_before,
        "filesystem_free_after_bytes": free_bytes(destination),
        "byte_comparison": "identical",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", action="append", default=[])
    for profile in ("baseline", "hsf"):
        parser.add_argument(f"--{profile}-source", type=Path, required=True)
        parser.add_argument(f"--{profile}-capture-binary", type=Path, required=True)
        parser.add_argument(f"--{profile}-rebuild-binary", type=Path, required=True)
    args = parser.parse_args()
    index = read(args.bundle / "validation-inputs.json")
    cases = [case for case in index["cases"] if not args.case or case["id"] in args.case]
    if not cases or (args.case and set(args.case) != {case["id"] for case in cases}):
        parser.error("unknown validation case")
    if any(case["original"] is None for case in cases):
        parser.error("independent validation requires preserved original results")
    args.out.mkdir(mode=0o700, exist_ok=True)
    for case in cases:
        destination = args.out / case["id"]
        destination.mkdir(mode=0o700)
        record = run_case(case, index["source_attestations"][case["profile"]], args, destination)
        row = {"schema_version": 1, "host": {"isa": platform.machine(), "os": platform.system(),
               "python": platform.python_version()}, **record}
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination, delete=False) as stream:
            json.dump(row, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(stream.name, destination / "measurement.json")
        Path(stream.name).unlink()
        print(f"{case['id']}: verified {record['offers']} offers", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

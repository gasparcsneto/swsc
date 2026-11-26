#!/usr/bin/env python3
"""Measure Zstandard on retained simulator artifacts, preserving every source."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import time

LEVELS = (1, 3, 9)


def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return digest(stream)


def measure(argv, output):
    actions = [(os.POSIX_SPAWN_OPEN, 1, os.fspath(output),
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)]
    start = time.monotonic_ns()
    pid = os.posix_spawnp(argv[0], argv, os.environ, file_actions=actions)
    _, status, stats = os.wait4(pid, 0)
    elapsed = time.monotonic_ns() - start
    returncode = os.waitstatus_to_exitcode(status)
    if returncode:
        raise subprocess.CalledProcessError(returncode, argv)
    return {
        "wall_ns": elapsed,
        "user_seconds": stats.ru_utime,
        "system_seconds": stats.ru_stime,
        "peak_rss_kib_linux": stats.ru_maxrss,
    }


def baseline_sources(directory, evidence):
    manifest = json.loads(evidence.read_bytes())
    if manifest["schema_version"] != 1 or manifest["status"] != "technical_capacity_validation_only":
        raise ValueError("expected the CAP-06 capacity-v1 evidence")
    for case in manifest["cases"]:
        name = case["case"]
        result = case["result"]
        yield (name, "cap06_baseline", directory / f"{name}-result.jsonl",
               result["bytes"], result["sha256"])


def extra_source(path, evidence):
    result = json.loads(evidence.read_bytes())
    return "hs2-load25-seed29", "hsf_supplementary", path, result["bytes"], result["sha256"]


def benchmark(case, trials, scratch):
    name, group, source, nbytes, expected_sha = case
    if source.stat().st_size != nbytes or file_digest(source) != expected_sha:
        raise ValueError(f"{name}: source bytes or SHA-256 differ from retained evidence")
    print(f"{name}: {nbytes} bytes; original digest verified", flush=True)
    levels = []
    for level in LEVELS:
        observations = []
        for _ in range(trials):
            with tempfile.TemporaryDirectory(prefix="swsc-zstd-", dir=scratch) as reservation:
                archive = Path(reservation) / "artifact.jsonl.zst"
                compress = ["zstd", "-q", "--single-thread", "--check", f"-{level}", "-c", "--",
                            os.fspath(source)]
                compress_time = measure(compress, archive)
                decode = ["zstd", "-q", "-d", "--check", "-c", "--", os.fspath(archive)]
                decode_time = measure(decode, os.devnull)
                with subprocess.Popen(decode, stdout=subprocess.PIPE) as restore:
                    if restore.stdout is None:
                        raise RuntimeError("no restoration stream")
                    restored_sha = digest(restore.stdout)
                    if restore.wait():
                        raise subprocess.CalledProcessError(restore.returncode, decode)
                if restored_sha != expected_sha:
                    raise ValueError(f"{name}: restoration digest mismatch at level {level}")
                observations.append({
                    "compressed_bytes": archive.stat().st_size,
                    "archive_sha256": file_digest(archive),
                    "restored_sha256": restored_sha,
                    "compression": compress_time,
                    "decompression": decode_time,
                })
        archives = {(entry["compressed_bytes"], entry["archive_sha256"]) for entry in observations}
        if len(archives) != 1:
            raise ValueError(f"{name}: compression level {level} did not produce stable archive bytes")
        compressed, archive_sha = next(iter(archives))
        levels.append({
            "level": level,
            "compressed_bytes": compressed,
            "compressed_over_original": compressed / nbytes,
            "original_over_compressed": nbytes / compressed,
            "archive_sha256": archive_sha,
            "trials": observations,
        })
        print(f"  level {level}: {compressed} bytes; {nbytes/compressed:.3f}×", flush=True)
    if source.stat().st_size != nbytes or file_digest(source) != expected_sha:
        raise ValueError(f"{name}: source changed during benchmark")
    return {
        "name": name,
        "group": group,
        "source_filename": source.name,
        "original_bytes": nbytes,
        "original_sha256": expected_sha,
        "levels": levels,
    }


def read_cgroup(field):
    path = Path("/sys/fs/cgroup") / field
    return path.read_text().strip() if path.is_file() else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cap06-artifacts", type=Path, required=True)
    parser.add_argument("--cap06-evidence", type=Path, required=True)
    parser.add_argument("--hsf-artifact", type=Path)
    parser.add_argument("--hsf-evidence", type=Path)
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (args.hsf_artifact is None) != (args.hsf_evidence is None):
        parser.error("--hsf-artifact and --hsf-evidence must be supplied together")
    if args.trials < 1:
        parser.error("--trials must be positive")
    if args.output.exists() or args.output.is_symlink():
        parser.error("--output must name a new file")
    version = subprocess.check_output(["zstd", "--version"], text=True).strip()
    resolved_zstd = shutil.which("zstd")
    if resolved_zstd is None:
        raise FileNotFoundError("zstd")
    samples = list(baseline_sources(args.cap06_artifacts, args.cap06_evidence))
    evidence = {"cap06_sha256": file_digest(args.cap06_evidence)}
    if args.hsf_artifact is not None:
        samples.append(extra_source(args.hsf_artifact, args.hsf_evidence))
        evidence["hsf_sha256"] = file_digest(args.hsf_evidence)
    observations = [benchmark(sample, args.trials, args.scratch) for sample in samples]
    result = {
        "schema_version": 1,
        "status": "measured_local_technical_sample",
        "zstd": {"version": version, "program_sha256": file_digest(Path(resolved_zstd))},
        "environment": {
            "cpu_quota": read_cgroup("cpu.max"),
            "memory_limit_bytes": read_cgroup("memory.max"),
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "source_evidence": evidence,
        "method": {
            "compression": "zstd -q --single-thread --check -LEVEL -c -- SOURCE > TEMP_ARCHIVE",
            "decompression": "zstd -q -d --check -c -- TEMP_ARCHIVE > /dev/null",
            "restoration": "Separate untimed streaming decode; Python SHA-256 on stdout",
            "timing": "Monotonic wall clock, child Linux wait4 CPU and peak RSS; archive write "
                      "uses host page cache, with no fsync. Validation, hashing, temp cleanup and "
                      "deletion are outside timed subprocesses.",
            "scheduling": "Sequential source, ascending level, consecutive replicates; no "
                          "cache eviction. Source read before timing for input validation. "
                          "Warm or uncontrolled page cache; shared host.",
            "ratio": "Both exact byte counts and both ratio directions are given. "
                     "An archive is retained only until its own restoration has been checked.",
            "extrapolation": {
                "stored_bytes": "Stratify by simulator profile, mesh size, traffic pattern, "
                                "load, fault map and payload. Use measured paired uncompressed "
                                "and compressed bytes per representative artifact per stratum. "
                                "Sum planned artifact counts times representative compressed "
                                "bytes per stratum, with uncertainty and separate staged capacity.",
                "time": "Sum per-stratum job counts times observed compression and decode "
                        "time; separately measure concurrency, I/O contention and validation/decode "
                        "frequency. Treat sample RSS as one-process observations.",
                "space": "Account for retained archives, input/output overlap, one staging "
                         "archive per writer, maximum result sizes and operational headroom. "
                         "Do not infer a campaign total from a single compression ratio or "
                         "transfer HSF ratios to baseline.",
            },
        },
        "cases": observations,
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()

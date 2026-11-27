#!/usr/bin/env python3
"""Measure local SCES staging for a pinned historical result with a fresh lab key."""

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def identity(path):
    status = path.stat()
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns


def allocated_bytes(directory):
    allocated = 0
    seen = set()
    for base, _, files in os.walk(directory):
        for name in files:
            try:
                status = (Path(base) / name).stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            identity = (status.st_dev, status.st_ino)
            if identity not in seen:
                allocated += status.st_blocks * 512
                seen.add(identity)
    return allocated


def process_rss_tree(pid):
    total = 0
    root = Path("/proc") / str(pid)
    try:
        with (root / "status").open() as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1])
                    break
        children = set()
        for thread in (root / "task").iterdir():
            try:
                children.update((thread / "children").read_text().split())
            except FileNotFoundError:
                continue
    except FileNotFoundError:
        return total
    return total + sum(process_rss_tree(int(child)) for child in children)


def free_bytes(root):
    fs = os.statvfs(root)
    return fs.f_bavail * fs.f_frsize


class Measurements:
    def __init__(self, root):
        self.root = root
        self.stats = {}
        self.samples = []
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self.observe, daemon=True)
        self.markers = [("startup", time.monotonic_ns())]
        self.worker.start()

    def observe(self):
        # Each sample retains a phase label. Children are measured in aggregate
        # RSS, so shared pages can be counted by multiple simultaneous processes.
        while not self.stop.is_set():
            phase = self.markers[-1][0]
            try:
                cgroup = int(Path("/sys/fs/cgroup/memory.current").read_text())
            except OSError:
                cgroup = None
            self.samples.append((phase, allocated_bytes(self.root),
                                 free_bytes(self.root), process_rss_tree(os.getpid()), cgroup))
            self.stop.wait(0.05)

    def phase(self, name, method):
        started = time.monotonic_ns()
        self.markers.append((name, started))
        result = method()
        finished = time.monotonic_ns()
        self.stats[name] = {
            "wall_ms": (finished - started) // 1_000_000,
            "allocated_bytes_after": allocated_bytes(self.root),
            "filesystem_free_bytes_after": free_bytes(self.root),
        }
        return result

    def close(self):
        self.stop.set()
        self.worker.join()
        for name, stats in self.stats.items():
            points = [row for row in self.samples if row[0] == name]
            stats["samples_50ms"] = len(points)
            stats["peak_allocated_bytes_sampled"] = max(
                [stats["allocated_bytes_after"], *(p[1] for p in points)])
            stats["min_filesystem_free_bytes_sampled"] = min(
                [stats["filesystem_free_bytes_after"], *(p[2] for p in points)])
            stats["peak_process_tree_rss_kib_sampled"] = max([0, *(p[3] for p in points)])
        return self.stats


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def require(condition, context):
    if not condition:
        raise RuntimeError(context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--result", type=Path, required=True)
    opts = parser.parse_args()
    sys.path.insert(0, str(opts.repo / "tools"))
    import drive_crypto
    import sces_crypto
    import sces_receipts

    os.umask(0o077)
    source_identity = identity(opts.source)
    source_sha = digest(opts.source)
    require(source_sha == opts.sha256, "historical result checksum mismatch")
    transport_copy_ns = 0
    transport_copy_bytes = 0
    with tempfile.TemporaryDirectory(dir=opts.scratch, prefix="swsc-largest-stage-") as name:
        root = Path(name)
        measurements = Measurements(root)
        key = root / "synthetic.key"
        key.write_bytes(os.urandom(32))
        synthetic_key = drive_crypto.load_key(key)
        producer = root / "producer-cas"
        sealed_dir = root / "sealed"
        readbacks = root / "readbacks"
        book = root / "receipt-book"
        sealed_dir.mkdir(mode=0o700)
        readbacks.mkdir(mode=0o700)
        staging_free_initial = free_bytes(root)
        raw_sha = measurements.phase("sces_pack", lambda: run(
            opts.binary, "pack", producer, opts.source))
        require(raw_sha == source_sha, "packed artifact identity mismatch")
        draft_path = producer / "drafts" / f"{source_sha}.json"
        draft = json.loads(draft_path.read_bytes())
        require(draft["raw_bytes"] == source_identity[2], "packed artifact length mismatch")
        manifest_path = root / "manifest.json"
        sealed_index = readbacks / "catalog.bin"
        mapping = {}
        object_sizes = []

        def transfer(kind, source, plain_sha, number):
            nonlocal transport_copy_bytes, transport_copy_ns
            sealed = sealed_dir / f"{kind}-{number}.bin"
            entry = sces_crypto.transfer(kind, False, synthetic_key, source, plain_sha, sealed)
            is_object = kind == "object"
            ciphertext_fields = {
                "ciphertext_sha256": entry["ciphertext_sha256"],
                "ciphertext_bytes": entry["ciphertext_bytes"],
            }
            if is_object:
                op("reserve", raw_sha256=source_sha, stored_sha256=plain_sha, **ciphertext_fields)
                readback = readbacks / f"object-{number}.bin"
            else:
                op("reserve-final", raw_sha256=source_sha, manifest_sha256=plain_sha,
                   **ciphertext_fields)
                readback = sealed_index
            tick = time.monotonic_ns()
            shutil.copyfile(sealed, readback)
            transport_copy_ns += time.monotonic_ns() - tick
            transport_copy_bytes += readback.stat().st_size
            cipher = readback.read_bytes()
            require(len(cipher) == entry["ciphertext_bytes"]
                    and hashlib.sha256(cipher).hexdigest() == entry["ciphertext_sha256"],
                    "readback ciphertext pin mismatch")
            plaintext = drive_crypto.unseal(
                synthetic_key, sces_crypto._context(kind, plain_sha),
                cipher, sces_crypto.MAX_ENVELOPE)
            require(hashlib.sha256(plaintext).hexdigest() == plain_sha,
                    "readback plaintext pin mismatch")
            if is_object:
                object_sizes.append(entry["ciphertext_bytes"])
                remote_ref = f"synthetic-object-{number:04d}"
                mapping[remote_ref] = str(readback)
                op("confirm", stored_sha256=plain_sha, remote_ref=remote_ref, readback=readback)
            else:
                op("confirm-final", raw_sha256=source_sha, remote_ref="synthetic-index",
                   readback=readback, expected_ciphertext_sha256=entry["ciphertext_sha256"],
                   expected_ciphertext_bytes=entry["ciphertext_bytes"])
            return entry

        def op(command, **fields):
            return sces_receipts.run(book, SimpleNamespace(command=command, **fields))

        def populate():
            with sces_receipts.locked_state(book):
                op("register", draft=draft_path)
                unique = dict.fromkeys(seg["stored_sha256"] for seg in draft["segments"])
                for number, clear_sha in enumerate(unique):
                    transfer("object", producer / "objects" / f"{clear_sha}.zst", clear_sha, number)
                final = op("finalize", raw_sha256=source_sha, output=manifest_path)
                manifest_sha = final["manifest_sha256"]
                return manifest_sha, transfer("index", manifest_path, manifest_sha, 0)

        manifest_sha, final = measurements.phase("seal_local_readback_aead_and_receipts", populate)
        mapping_path = root / "readback-map.json"
        mapping_path.write_text(json.dumps(mapping, sort_keys=True), encoding="utf-8")
        cold = root / "cold-cas"
        require(not cold.exists(), "cold CAS already exists")
        recovered = measurements.phase("fresh_process_cold_aead_unpack_and_sha256", lambda: json.loads(run(
            sys.executable, "-B", opts.repo / "tools/sces_restore.py", "--binary", opts.binary,
            "--key", key, "--index", sealed_index, "--mapping", mapping_path, "--out", cold,
            "--sealed-sha256", final["ciphertext_sha256"], "--manifest-sha256", manifest_sha,
            "--raw-sha256", source_sha)))
        require(recovered["status"] == "restored" and recovered["raw_sha256"] == source_sha
                and recovered["raw_bytes"] == source_identity[2], "recovery result mismatch")
        measurements.phase("byte_compare", lambda: run(
            "/usr/bin/cmp", "--", opts.source, cold / "restored.bin"))
        require(identity(opts.source) == source_identity, "original metadata changed")
        stage_usage = measurements.close()
        fs_kind = run("findmnt", "-f", "-T", root, "-n", "-o", "FSTYPE")
        def size_of_files(directory):
            return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())

        summary = {
            "schema_version": 1, "kind": "historical_exploratory_hsf_infrastructure_probe",
            "class": "exploratory_outside_hs2", "capture": {
                "raw_bytes": source_identity[2], "raw_sha256": source_sha,
                "source_unchanged": True, "byte_identical": True,
                "segments": len(draft["segments"]), "distinct_segments": len(object_sizes),
                "object_envelopes": len(object_sizes), "index_envelopes": 1,
                "total_ciphertext_readback_bytes": transport_copy_bytes,
                "max_object_envelope_bytes": max(object_sizes),
                "index_envelope_bytes": final["ciphertext_bytes"],
            },
            "environment": {
                "host": platform.machine(), "python": platform.python_version(),
                "cryptography": importlib.metadata.version("cryptography"),
                "zstd": run("zstd", "--version").splitlines()[0],
                "sces_binary_sha256": digest(opts.binary), "filesystem": fs_kind,
                "same_vm_as_original": True, "separate_restore_process": True,
                "cold_cas_initially_absent": True, "synthetic_key_used": True,
                "source_disk_not_staged": True, "network_transfer_performed": False,
                "peak_rusage_self_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "peak_rusage_children_kib_linux": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            },
            "staging": {
                "startup_free_bytes": staging_free_initial,
                "peak_local_allocated_bytes": max(v["peak_allocated_bytes_sampled"] for v in stage_usage.values()),
                "local_ciphertext_copy_wall_ms_excluding_aead": transport_copy_ns // 1_000_000,
                "cgroup_memory_current_bytes_peak_global_sampled": max(
                    (p[4] for p in measurements.samples if p[4] is not None), default=None),
                "steady_inventory_bytes": {
                    "producer_cas": size_of_files(producer), "sealed": size_of_files(sealed_dir),
                    "materialized_readbacks": size_of_files(readbacks), "receipt_book": size_of_files(book),
                    "recovery_cas_plus_brute": size_of_files(cold),
                },
                "stages": stage_usage,
            },
        }
        with opts.result.open("x", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2, sort_keys=True)
            handle.write("\n")
        print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()

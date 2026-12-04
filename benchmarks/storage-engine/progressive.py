#!/usr/bin/env python3
"""Serial synthetic progression on the Monterey Edge Node."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import sces_storage as storage

MIB = 1 << 20
STAGES = (10, 64, 128, 256, 512, 1024, 2048, 5120, 10240, 25600, 51200)
MODES = ("repeated", "structured", "pseudorandom")
SEED = b"SWSC edge storage benchmark v1"
RSS_LIMIT = 384 * MIB
MIN_MEMORY_FREE = 65
MAX_SWAPOUT_BYTES = 256 * MIB
MAX_WITHOUT_THERMAL_MIB = 256
MAX_CASE_SECONDS = 120
KEY = hashlib.sha256(SEED + b" public fixture key").digest()


def command(*args, **kwargs):
    return subprocess.run(args, capture_output=True, check=True, **kwargs).stdout


def memory():
    pressure = command("/usr/bin/memory_pressure", "-Q", text=True)
    vm = command("/usr/bin/vm_stat", text=True)
    def field(pattern, text):
        return int(re.search(pattern, text).group(1))
    return {
        "free_pct": field(r"free percentage: (\d+)%", pressure),
        "page_bytes": field(r"page size of (\d+) bytes", vm),
        "swapins_pages": field(r"Swapins:\s+(\d+)", vm),
        "swapouts_pages": field(r"Swapouts:\s+(\d+)", vm),
    }


class Fixture:
    def __init__(self, mode, length):
        self.mode = mode
        self.remaining = length
        self.index = 0

    def read(self, length):
        length = min(length, self.remaining)
        if not length:
            return b""
        index = self.index
        self.index += 1
        self.remaining -= length
        if self.mode == "pseudorandom":
            return hashlib.shake_256(SEED + index.to_bytes(8, "big")).digest(length)
        if self.mode == "structured":
            row = json.dumps({"segment": index, "sensor": "fixture-26", "samples": list(range(32))}).encode() + b"\n"
            stripe = hashlib.shake_256(SEED + index.to_bytes(8, "big")).digest(min(length, 64 << 10))
            remaining = length - len(stripe)
            return stripe + (row * ((remaining + len(row) - 1) // len(row)))[:remaining]
        return b"R" * length


def elapsed(action):
    start = time.monotonic_ns()
    result = action()
    return result, time.monotonic_ns() - start


def isolated(sample):
    frame, compress_ns = elapsed(lambda: command("zstd", "-q", "-1", "--single-thread", "--check", "-c",
                                                 input=sample))
    _, sha_ns = elapsed(lambda: storage.digest(sample))
    cipher, nonce = AESGCM(KEY), os.urandom(12)
    sealed, encrypt_ns = elapsed(lambda: cipher.encrypt(nonce, frame, SEED))
    opened, authenticate_ns = elapsed(lambda: cipher.decrypt(nonce, sealed, SEED))
    raw, decompress_ns = elapsed(lambda: command("zstd", "-q", "-d", "--check", "-M64MiB", "-c",
                                                input=opened))
    assert raw == sample
    return dict(sample_bytes=len(sample), frame_bytes=len(frame), compress_ns=compress_ns,
                decompress_ns=decompress_ns, sha256_ns=sha_ns, encrypt_ns=encrypt_ns,
                authenticate_ns=authenticate_ns)


def case(root, mib, mode):
    inputs = Fixture(mode, mib * MIB)
    witness = hashlib.sha256()
    while block := inputs.read(storage.BLOCK):
        witness.update(block)
    pin = witness.hexdigest()
    id_ = storage.digest((mode + str(mib)).encode())
    sample = isolated(Fixture(mode, mib * MIB).read(storage.BLOCK))
    before = memory()
    with tempfile.TemporaryDirectory(dir=root, prefix="synthetic-") as temp:
        store = storage.Storage(Path(temp).resolve(), KEY, workers=2)
        source = Fixture(mode, mib * MIB)
        blocks = (mib * MIB + storage.BLOCK - 1) // storage.BLOCK
        budget = store.put_budget(blocks, store.index_budget(store.index, blocks))
        catalog, write_ns = elapsed(lambda: store.put(id_, source, mib * MIB, pin))
        selected = len(catalog["members"]) // 2
        member, recovery_ns = elapsed(lambda: next(store.read(id_, ordinal=selected)))
        assert storage.digest(member) == catalog["members"][selected][0]
        read_pin = hashlib.sha256()
        def full_read():
            for raw in store.read(id_):
                read_pin.update(raw)
        _, read_ns = elapsed(full_read)
        assert read_pin.hexdigest() == pin
        container = store.path(id_).stat()
        index = store.index.stat()
        usage = resource.getrusage(resource.RUSAGE_SELF)
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        return {
            "mode": mode, "logical_mib": mib, "raw_sha256": pin, "exact": True,
            "write_ns": write_ns, "read_and_hash_ns": read_ns, "selective_recovery_ns": recovery_ns,
            "write_logical_mib_s": mib * 1e9 / write_ns, "read_logical_mib_s": mib * 1e9 / read_ns,
            "container_bytes": container.st_size, "container_allocated_bytes": container.st_blocks * 512,
            "sqlite_bytes": index.st_size, "sqlite_allocated_bytes": index.st_blocks * 512,
            "estimated_peak_container_staging_bytes": container.st_size,
            "preflight_staging_budget_bytes": budget,
            "allocated_write_floor_ratio": (container.st_blocks + index.st_blocks) * 512 / (mib * MIB),
            "cpu_user_seconds": usage.ru_utime + children.ru_utime,
            "cpu_sys_seconds": usage.ru_stime + children.ru_stime,
            "peak_self_rss_bytes": usage.ru_maxrss, "peak_child_rss_bytes": children.ru_maxrss,
            "aggregate_peak_rss_upper_bound_bytes": usage.ru_maxrss + 2 * children.ru_maxrss,
            "before": before, "after": memory(), "isolated": sample,
        }


def progress(root, out, thermal):
    result = {"schema_version": 1, "seed": SEED.decode(), "workers": 2, "reserve_bytes": storage.RESERVE,
              "thermal": thermal, "stages": [], "unevaluated_mib": list(STAGES)}
    def save():
        out.write_text(json.dumps(result, indent=2) + "\n")
    for mib in STAGES:
        if mib > MAX_WITHOUT_THERMAL_MIB and not thermal["available"]:
            result["stop_reason"] = "thermal telemetry unavailable above the 256 MiB pilot cap"
            break
        if memory()["free_pct"] < MIN_MEMORY_FREE:
            result["stop_reason"] = "system memory free below threshold"
            break
        cycle = {"mib": mib, "cases": [], "passed": False}
        result["stages"].append(cycle)
        result["unevaluated_mib"].remove(mib)
        for mode in MODES:
            try:
                start = time.monotonic()
                data = json.loads(command(sys.executable, "-B", __file__, str(root), "--one", str(mib), mode,
                                          timeout=MAX_CASE_SECONDS))
                data["case_wall_seconds"] = time.monotonic() - start
                data["mean_total_cpu_pct_of_four_threads"] = 25 * (
                    data["cpu_user_seconds"] + data["cpu_sys_seconds"]) / data["case_wall_seconds"]
                cycle["cases"].append(data)
                after, before = data["after"], data["before"]
                if (data["aggregate_peak_rss_upper_bound_bytes"] > RSS_LIMIT
                        or min(before["free_pct"], after["free_pct"]) < MIN_MEMORY_FREE
                        or (after["swapouts_pages"] - before["swapouts_pages"]) * after["page_bytes"]
                        > MAX_SWAPOUT_BYTES):
                    result["stop_reason"] = "memory or swap gate"
                    save()
                    return
                save()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result["stop_reason"] = f"{mode} {mib} MiB: {type(error).__name__}"
                save()
                return
        cycle["passed"] = True
        save()
        time.sleep(2)
    save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--one", nargs=2)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if (sys.platform != "darwin" or not root.is_relative_to(ROOT / ".edge-node")):
        parser.error("use Darwin and a private subdirectory of .edge-node")
    if args.one:
        mib, mode = args.one
        if int(mib) not in STAGES or mode not in MODES:
            parser.error("unknown fixture")
        if int(mib) > MAX_WITHOUT_THERMAL_MIB:
            parser.error("larger fixtures require a separately qualified thermal gate")
        print(json.dumps(case(root, int(mib), mode)))
    elif args.out:
        therm = subprocess.run(["/usr/bin/pmset", "-g", "therm"], capture_output=True, text=True)
        # A successful command alone does not guarantee access to temperatures.
        progress(root, args.out, {"available": False, "exit_code": therm.returncode,
                                  "diagnostic": (therm.stderr or therm.stdout).strip()})
    else:
        parser.error("--out is required")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exercise local SCES with synthetic keys and leave a resumable receipt fixture."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = Path(__file__).resolve().parents[2]
MIB = 1 << 20
SEED = b"swsc-edge-sces-v1"


def main():
    binary, work = (Path(arg).resolve() for arg in sys.argv[1:])
    local_root = ROOT / ".edge-node"
    if not work.is_relative_to(local_root) or shutil.disk_usage(local_root).free < 100 * (1 << 30) + 128 * MIB:
        raise ValueError("use a fresh .edge-node subdirectory with reserve plus 128 MiB")
    os.umask(0o077)
    work.mkdir(mode=0o700)
    producer, spool = work / "producer", work / "ciphertext"
    producer.mkdir()
    spool.mkdir()
    key = work / "synthetic.key"
    key.write_bytes(os.urandom(32))

    spec = importlib.util.spec_from_file_location(
        "custody", ROOT / "benchmarks/sces/unlock-custody.py")
    custody = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(custody)
    custody.CODE = ROOT / "tools"
    custody.BIN = binary
    custody.ENV["HOME"] = str(local_root)
    payloads = (
        (b"SWSC\0" * MIB)[:4 * MIB],
        hashlib.shake_256(SEED).digest(10 * MIB),
    )

    records = []
    for index, payload in enumerate(payloads):
        sample = payload[:4 * MIB]
        start = time.monotonic_ns()
        frame = subprocess.run(["zstd", "-q", "-1", "--single-thread", "--check", "-c"],
                               input=sample, capture_output=True, check=True).stdout
        compress_ns = time.monotonic_ns() - start
        context = hashlib.sha256(frame).digest()
        nonce = os.urandom(12)
        cipher = AESGCM(key.read_bytes())
        start = time.monotonic_ns()
        ciphertext = cipher.encrypt(nonce, frame, context)
        seal_ns = time.monotonic_ns() - start
        start = time.monotonic_ns()
        opened = cipher.decrypt(nonce, ciphertext, context)
        open_ns = time.monotonic_ns() - start
        assert opened == frame

        start = time.monotonic_ns()
        art = custody.submit_artifact(producer, spool, key, payload, f"edge-{index}")
        pack_and_confirm_ns = time.monotonic_ns() - start
        state = producer / "state"
        # Rebuild a separate copy using durable authorities and no producer SQLite cache.
        replica = work / f"receipts-replica-{index}"
        shutil.copytree(state, replica, ignore=shutil.ignore_patterns("index.sqlite*"))
        start = time.monotonic_ns()
        rebuilt = json.loads(custody.python_tool("sces_receipts.py", "--state", replica, "rebuild"))
        rebuild_ns = time.monotonic_ns() - start
        status = json.loads(custody.python_tool(
            "sces_receipts.py", "--state", replica, "status", "--raw-sha256", art["raw_sha"]))
        assert status["status"] == "delivered"
        assert status["manifest_sha256"] == art["manifest_sha"]
        mapping = work / f"mapping-{index}.json"
        mapping.write_text(json.dumps(art["mapping"]))
        output = work / f"recovery-{index}"
        start = time.monotonic_ns()
        restore = (
            "--binary", binary, "--key", key, "--index", art["index"],
            "--sealed-sha256", art["sealed_sha"], "--manifest-sha256", art["manifest_sha"],
            "--raw-sha256", art["raw_sha"],
        )
        result = json.loads(custody.python_tool(
            "sces_restore.py", *restore, "--mapping", mapping, "--out", output))
        recovery_ns = time.monotonic_ns() - start
        assert result["status"] == "restored"
        assert (output / "restored.bin").read_bytes() == payload
        draft = json.loads((producer / "cas/drafts" / f"{art['raw_sha']}.json").read_bytes())
        damaged_map = dict(art["mapping"])
        damaged_id = next(iter(damaged_map))
        ciphertext = Path(damaged_map[damaged_id]).read_bytes()
        damaged = work / f"damaged-{index}.cipher"
        damaged.write_bytes(ciphertext[:-1] + bytes([ciphertext[-1] ^ 1]))
        damaged_map[damaged_id] = str(damaged)
        negative_map = work / f"damaged-mapping-{index}.json"
        negative_map.write_text(json.dumps(damaged_map))
        rejected = work / f"rejected-{index}"
        custody.python_tool("sces_restore.py", *restore, "--mapping", negative_map,
                            "--out", rejected, good=False)
        assert not (rejected / "restored.bin").exists()
        assert (output / "restored.bin").read_bytes() == payload

        records.append({
            "fixture": ("repeated_SWSC", SEED.decode())[index],
            "raw_bytes": len(payload),
            "raw_sha256": art["raw_sha"],
            "segments": len(draft["segments"]),
            "frame_bytes": sum(segment["stored_bytes"] for segment in draft["segments"]),
            "measured_raw_bytes": len(sample),
            "measured_frame_bytes": len(frame),
            "measured_ciphertext_with_tag_bytes": len(ciphertext),
            "compress_subprocess_ns": compress_ns,
            "aead_seal_ns": seal_ns,
            "aead_open_ns": open_ns,
            "ciphertext_with_index_bytes": art["cipher_bytes"],
            "pack_seal_and_confirm_ns": pack_and_confirm_ns,
            "receipt_rebuild_ns": rebuild_ns,
            "recovered_receipt_state": rebuilt,
            "restore_aead_and_decompress_ns": recovery_ns,
            "restored_exact": True,
            "corrupt_ciphertext_rejected_without_raw_output": True,
        })
    key.unlink()
    print(json.dumps({"sces_binary_sha256": custody.sha(binary), "fixtures": records}, indent=2))


if __name__ == "__main__":
    main()

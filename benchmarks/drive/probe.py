#!/usr/bin/env python3
"""Measure credential-free encrypted archive interruption and resume with local Rclone."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from drive_archive import PART_BYTES
from drive_crypto import object_id, seal


PREFIX_BYTES = 2 * PART_BYTES + (1 << 20)


def hash_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def sample(source, output):
    with output.open("xb") as target:
        if source:
            with source.open("rb") as original:
                for _ in range(PREFIX_BYTES >> 20):
                    block = original.read(1 << 20)
                    if len(block) != 1 << 20:
                        raise ValueError("source is shorter than the technical prefix")
                    target.write(block)
        else:
            block = (b'{"kind":"synthetic-control","sequence":17}\n' * 30_000)[:1 << 20]
            for _ in range(PREFIX_BYTES >> 20):
                target.write(block)


def operate(base, work, limit, arguments, expected=0):
    start = time.monotonic_ns()
    result = subprocess.run([*base, "--max-transfer", str(limit), *arguments], cwd=work,
                            capture_output=True, text=True, check=False)
    elapsed = time.monotonic_ns() - start
    if result.returncode != expected:
        raise ValueError(f"local probe failed at {arguments[0]}: {result.stderr.strip()}")
    if expected:
        if "transfer budget would be exceeded" not in result.stderr:
            raise ValueError(f"unexpected refusal at {arguments[0]}")
        return {"status": "budget_interrupted", "wall_ns": elapsed}
    return {**json.loads(result.stdout), "wall_ns": elapsed}


def run(source):
    with tempfile.TemporaryDirectory(prefix="swsc-drive-local-") as temporary:
        root = Path(temporary)
        config_path = root / "credentials"
        config_path.mkdir(mode=0o700)
        config = config_path / "rclone.conf"
        config.write_bytes(b"[probe]\ntype=local\n")
        config.chmod(0o600)
        key = os.urandom(32)
        key_path = config_path / "test-key"
        key_path.write_bytes(key)
        key_path.chmod(0o600)
        working = [root / name for name in ("store", "upload", "restore", "audit")]
        for path in working:
            path.mkdir(mode=0o700)
        remote, upload, restore, audit = working
        data = upload / "source.bin"
        sample(source, data)
        digest = hash_file(data)
        with data.open("rb") as file:
            first_size = len(seal(key, b"size-only", file.read(PART_BYTES)))
        artifact = object_id(key, digest)
        object_path = remote / "v1" / artifact[:2] / artifact
        base = [sys.executable, str(ROOT / "tools/drive_archive.py"), "--local-test",
                "--config", str(config), "--remote", "probe:" + str(remote), "--key", str(key_path)]
        options = ["--sha256", digest]
        put = ["put", "--source", str(data), *options]
        get = ["get", "--output", str(restore / "recovered.bin"), *options]
        interrupted_upload = operate(base, upload, 2 * first_size, put, 1)
        first_part = object_path / "parts" / "00000000.bin"
        if (object_path / "commit.bin").exists():
            raise ValueError("interrupted upload published its index")
        before = first_part.stat().st_ino, hash_file(first_part)
        resumed_upload = operate(base, upload, 512 << 20, put)
        if (first_part.stat().st_ino, hash_file(first_part)) != before or resumed_upload["reused_parts"] != 1:
            raise ValueError("upload resume rewrote the already verified part")
        commit_bytes = (object_path / "commit.bin").stat().st_size
        permanent = sum(path.stat().st_size for path in object_path.rglob("*") if path.is_file())
        if permanent != resumed_upload["sealed_total_bytes"]:
            raise ValueError("local ciphertext byte count disagrees with the receipt")
        interrupted_restore = operate(base, restore, commit_bytes + first_size, get, 1)
        partial, = restore.glob(".swsc-restore-*.part")
        if partial.stat().st_size != PART_BYTES or Path(get[2]).exists():
            raise ValueError("interrupted restore exposed an incorrect prefix")
        resumed_restore = operate(base, restore, 512 << 20, get)
        if resumed_restore["resumed_parts"] != 1 or hash_file(Path(get[2])) != digest:
            raise ValueError("resumed restore did not reconstruct the committed bytes")
        verified = operate(base, audit, 512 << 20, ["audit", *options])
        dedup = operate(base, upload, 512 << 20, put)
        if dedup["status"] != "deduplicated" or dedup["transfer"]["upload_bytes"]:
            raise ValueError("deduplication uploaded content")
        return {
            "schema_version": 1,
            "scope": "private_rclone_local_backend_separate_processes_same_vm",
            "fixture": "existing_control_prefix" if source else "synthetic_repeated_control",
            "raw_sha256": digest,
            "raw_bytes": data.stat().st_size,
            "total_encrypted_bytes": permanent,
            "envelope_index_bytes": commit_bytes,
            "source_read_only": True,
            "interrupted_upload": interrupted_upload, "resumed_upload": resumed_upload,
            "interrupted_restore": interrupted_restore, "resumed_restore": resumed_restore,
            "audit": verified, "deduplicated": dedup,
            "max_child_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.source), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Publish or restore a lossless, encrypted SWSC artifact using a private Drive area."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

import drive_crypto as crypto


VERSION = 1
PART_BYTES = 32 << 20
MAX_PARTS = 65_536
MAX_INDEX_BYTES = 24 << 20
BLOCK = 1 << 20
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_sha(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def is_uint(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def same_file(file):
    meta = os.fstat(file.fileno())
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns


def hash_input(file):
    digest = hashlib.sha256()
    while chunk := file.read(BLOCK):
        digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def read_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        require(stat.S_ISREG(os.fstat(file.fileno()).st_mode), "expected an ordinary local file")
        yield file


def private_file(path, flags):
    descriptor = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    try:
        meta = os.fstat(descriptor)
        require(stat.S_ISREG(meta.st_mode) and meta.st_uid == os.geteuid()
                and meta.st_mode & 0o077 == 0 and meta.st_nlink == 1,
                "restore staging files must be private, owned, and singly linked")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Archive:
    def __init__(self, store, key, part_bytes=PART_BYTES):
        require(type(part_bytes) is int and 1 <= part_bytes <= PART_BYTES, "invalid part size")
        self.store = store
        self.key = key
        self.part_bytes = part_bytes

    def prefix(self, object_id):
        return f"v1/{object_id[:2]}/{object_id}"

    def context(self, object_id, part=None):
        # The version, artifact and purpose bind each ciphertext to one position.
        kind = b"index" if part is None else b"part" + part.to_bytes(8, "big")
        return b"SWSCDrive/1\0" + bytes.fromhex(object_id) + kind

    def part_key(self, object_id, number):
        return f"{self.prefix(object_id)}/parts/{number:08d}.bin"

    def expected_size(self, raw_bytes, part_bytes, number):
        return min(part_bytes, raw_bytes - number * part_bytes)

    def manifest(self, digest, *, missing=False):
        require(is_sha(digest), "expected a lowercase SHA-256")
        object_id = crypto.object_id(self.key, digest)
        location = self.prefix(object_id) + "/commit.bin"
        size = self.store.size(location)
        if size is None:
            if missing:
                return object_id, None
            raise ValueError("no committed index for the expected artifact")
        require(0 < size <= crypto.MAX_SEALED, "invalid encrypted index size")
        raw = crypto.unseal(self.key, self.context(object_id), self.store.get(location, size), MAX_INDEX_BYTES)
        manifest = json.loads(raw)
        require(isinstance(manifest, dict) and canonical(manifest) == raw
                and set(manifest) == {"version", "object_id", "raw_sha256", "raw_bytes", "part_bytes", "parts"}
                and type(manifest["version"]) is int and manifest["version"] == VERSION
                and manifest["object_id"] == object_id and manifest["raw_sha256"] == digest,
                "invalid canonical artifact index")
        part_bytes, raw_bytes, parts = manifest["part_bytes"], manifest["raw_bytes"], manifest["parts"]
        require(is_uint(part_bytes, PART_BYTES) and part_bytes > 0
                and is_uint(raw_bytes, part_bytes * MAX_PARTS) and isinstance(parts, list)
                and len(parts) == (raw_bytes + part_bytes - 1) // part_bytes,
                "invalid artifact bounds or part count")
        for number, part in enumerate(parts):
            require(isinstance(part, dict) and set(part) == {
                "raw_sha256", "raw_bytes", "sealed_sha256", "sealed_bytes"
            } and is_uint(part["raw_bytes"], part_bytes)
                and part["raw_bytes"] == self.expected_size(raw_bytes, part_bytes, number)
                and is_sha(part["raw_sha256"])
                and is_uint(part["sealed_bytes"], crypto.MAX_SEALED) and part["sealed_bytes"] > 0
                and is_sha(part["sealed_sha256"]), "invalid part metadata")
        return object_id, manifest

    def describe(self, digest):
        return self.manifest(digest)[1]

    def check_capacity(self, raw_bytes, explicit_free, reserve):
        quota = self.store.quota()
        known = quota.get("free")
        if not is_uint(known, (1 << 63) - 1):
            known = None
        candidates = [value for value in (known, explicit_free) if value is not None]
        require(bool(candidates), "quota unavailable; supply independently verified remaining bytes")
        total_parts = (raw_bytes + self.part_bytes - 1) // self.part_bytes
        # Allow zstd's worst-case block overhead, the encrypted index and key metadata.
        conservative = raw_bytes + raw_bytes // 64 + total_parts * 2048 + (MAX_INDEX_BYTES + (1 << 20))
        require(min(candidates) >= conservative + reserve, "insufficient free space with reserve")
        return min(candidates)

    def upload_part(self, object_id, number, raw):
        location = self.part_key(object_id, number)
        context = self.context(object_id, number)
        size = self.store.size(location)
        if size is None:
            sealed = crypto.seal(self.key, context, raw)
            self.store.put(location, sealed)
            alternate = self.store.get(location, len(sealed))
            require(alternate == sealed, "uploaded ciphertext failed read-back verification")
            reused = False
        else:
            require(0 < size <= crypto.MAX_SEALED, "invalid prior part size")
            sealed = self.store.get(location, size)
            require(crypto.unseal(self.key, context, sealed, len(raw)) == raw,
                    "previous part does not match the local source")
            reused = True
        return {
            "raw_sha256": sha256(raw), "raw_bytes": len(raw),
            "sealed_sha256": sha256(sealed), "sealed_bytes": len(sealed),
        }, reused

    def put(self, source, digest, *, explicit_free=None, reserve=0):
        require(is_sha(digest), "expected a lowercase SHA-256")
        require(is_uint(reserve, (1 << 63) - 1)
                and (explicit_free is None or is_uint(explicit_free, (1 << 63) - 1)),
                "invalid quota guard")
        with read_regular(source) as file:
            initial = same_file(file)
            raw_bytes = initial[2]
            require(raw_bytes <= self.part_bytes * MAX_PARTS, "artifact exceeds this format's size bound")
            require(hash_input(file) == digest and same_file(file) == initial, "source SHA-256 mismatch or change")
            object_id, existing = self.manifest(digest, missing=True)
            if existing is not None:
                require(existing["raw_bytes"] == raw_bytes, "committed index has the wrong size")
                self.verify_artifact(object_id, existing)
                require(same_file(file) == initial, "source changed during deduplication")
                return {"status": "deduplicated", "verification": "full_sha256",
                        "raw_bytes": raw_bytes, "raw_sha256": digest}
            free = self.check_capacity(raw_bytes, explicit_free, reserve)
            file.seek(0)
            readback = hashlib.sha256()
            parts = []
            reused = 0
            for number in range((raw_bytes + self.part_bytes - 1) // self.part_bytes):
                size = self.expected_size(raw_bytes, self.part_bytes, number)
                raw = file.read(size)
                require(len(raw) == size and same_file(file) == initial, "source changed during upload")
                readback.update(raw)
                part, present = self.upload_part(object_id, number, raw)
                parts.append(part)
                reused += present
            require(not file.read(1) and same_file(file) == initial and readback.hexdigest() == digest,
                    "source changed during upload")
            index = canonical({"version": VERSION, "object_id": object_id, "raw_sha256": digest,
                               "raw_bytes": raw_bytes, "part_bytes": self.part_bytes, "parts": parts})
            require(len(index) <= MAX_INDEX_BYTES, "encrypted index exceeds the format bound")
            sealed = crypto.seal(self.key, self.context(object_id), index)
            path = self.prefix(object_id) + "/commit.bin"
            self.store.put(path, sealed)
            require(self.store.get(path, len(sealed)) == sealed, "committed index read-back failed")
            return {"status": "committed", "raw_sha256": digest, "raw_bytes": raw_bytes,
                    "parts": len(parts), "reused_parts": reused,
                    "effective_free_before_bytes": free,
                    "sealed_total_bytes": len(sealed) + sum(part["sealed_bytes"] for part in parts)}

    def receive(self, object_id, number, part):
        sealed = self.store.get(self.part_key(object_id, number), part["sealed_bytes"])
        require(len(sealed) == part["sealed_bytes"] and sha256(sealed) == part["sealed_sha256"],
                "remote part SHA-256 or length mismatch")
        raw = crypto.unseal(self.key, self.context(object_id, number), sealed, part["raw_bytes"])
        require(len(raw) == part["raw_bytes"] and sha256(raw) == part["raw_sha256"],
                "restored part SHA-256 or length mismatch")
        return raw

    def verify_artifact(self, object_id, manifest):
        output = hashlib.sha256()
        for number, part in enumerate(manifest["parts"]):
            output.update(self.receive(object_id, number, part))
        require(output.hexdigest() == manifest["raw_sha256"], "artifact SHA-256 mismatch")

    def audit(self, digest):
        object_id, manifest = self.manifest(digest)
        self.verify_artifact(object_id, manifest)
        return {"status": "audited", "raw_bytes": manifest["raw_bytes"], "raw_sha256": digest,
                "parts": len(manifest["parts"])}

    def restore(self, digest, output):
        object_id, manifest = self.manifest(digest)
        output = Path(output)
        parent = output.parent.resolve(strict=True)
        meta = parent.stat()
        require(stat.S_ISDIR(meta.st_mode) and meta.st_uid == os.geteuid() and meta.st_mode & 0o022 == 0,
                "restore parent must be an owned directory protected from other writers")
        output = parent / output.name
        suffix = sha256(os.fsencode(output.name))[:16]
        stage = parent / f".swsc-restore-{object_id}-{suffix}.part"
        lock = stage.with_suffix(".lock")
        with os.fdopen(private_file(lock, os.O_RDWR | os.O_CREAT), "r+b") as mutex:
            fcntl.flock(mutex, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if os.path.lexists(output):
                with read_regular(output) as ready:
                    before = same_file(ready)
                    require(before[2] == manifest["raw_bytes"] and hash_input(ready) == digest
                            and before == same_file(ready), "existing output differs from the expected artifact")
                # Crash after linking may leave a second name for the published inode.
                if os.path.lexists(stage) and os.path.samestat(stage.lstat(), output.lstat()):
                    stage.unlink()
                    sync_directory(parent)
                return {"status": "already_restored", "raw_sha256": digest, "resumed_parts": 0}
            with os.fdopen(private_file(stage, os.O_RDWR | os.O_CREAT), "r+b") as partial:
                resumed = self.restore_parts(partial, object_id, manifest)
                os.fsync(partial.fileno())
            os.link(stage, output, follow_symlinks=False)
            sync_directory(parent)
            stage.unlink()
            sync_directory(parent)
        return {"status": "restored", "raw_sha256": digest, "raw_bytes": manifest["raw_bytes"],
                "parts": len(manifest["parts"]), "resumed_parts": resumed}

    def restore_parts(self, stream, object_id, manifest):
        remaining = os.fstat(stream.fileno()).st_size
        require(remaining <= manifest["raw_bytes"], "private partial output is longer than the artifact")
        capacity = os.fstatvfs(stream.fileno())
        require(capacity.f_bavail * capacity.f_frsize >= manifest["raw_bytes"] - remaining,
                "insufficient local space to restore the remaining artifact")
        hasher = hashlib.sha256()
        resumed = 0
        for number, part in enumerate(manifest["parts"]):
            count = part["raw_bytes"]
            if remaining >= count:
                raw = stream.read(count)
                require(len(raw) == count and sha256(raw) == part["raw_sha256"],
                        "private partial output has a corrupted complete part")
                remaining -= count
                resumed += 1
            else:
                if remaining:
                    stream.truncate(stream.tell())
                    remaining = 0
                raw = self.receive(object_id, number, part)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            hasher.update(raw)
        require(hasher.hexdigest() == manifest["raw_sha256"], "artifact SHA-256 mismatch")
        return resumed


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, required=True)
    cli.add_argument("--remote", required=True)
    cli.add_argument("--key", type=Path)
    cli.add_argument("--max-transfer", type=int)
    cli.add_argument("--local-test", action="store_true", help="require a local-only rclone backend")
    operations = cli.add_subparsers(dest="operation", required=True)
    for name in ("put", "get", "audit", "index"):
        command = operations.add_parser(name)
        command.add_argument("--sha256", required=True)
        if name == "put":
            command.add_argument("--source", type=Path, required=True)
            command.add_argument("--available-bytes", type=int, help="independently verified effective free space")
            command.add_argument("--reserve-bytes", type=int, default=0)
        if name == "get":
            command.add_argument("--output", type=Path, required=True)
    operations.add_parser("quota")
    return cli


def main():
    from drive_transport import RcloneStore

    cli = parser()
    args = cli.parse_args()
    try:
        if args.operation != "quota":
            require(args.key is not None and type(args.max_transfer) is int and args.max_transfer > 0,
                    "artifact operations require a private key and explicit positive transfer cap")
        store = RcloneStore(args.config, args.remote, drive=not args.local_test,
                            transfer_limit=args.max_transfer)
        if args.operation == "quota":
            result = store.quota()
        else:
            archive = Archive(store, crypto.load_key(args.key))
            if args.operation == "put":
                result = archive.put(args.source, args.sha256,
                                     explicit_free=args.available_bytes, reserve=args.reserve_bytes)
            elif args.operation == "get":
                result = archive.restore(args.sha256, args.output)
            elif args.operation == "audit":
                result = archive.audit(args.sha256)
            else:
                result = archive.describe(args.sha256)
            result["transfer"] = dict(store.counts)
        print(canonical(result).decode().rstrip())
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"drive_archive: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

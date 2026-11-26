#!/usr/bin/env python3
"""Publish and restore content-addressed, lossless SWSC result archives."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


SCHEMA_VERSION = 1
RESULT = "result.zst"
MANIFEST = "manifest.json"
BLOCK_SIZE = 1 << 20
MANIFEST_LIMIT = 8192
PROFILE = {"codec": "zstd", "level": 1, "threads": 1}
ZSTD_MAGIC = bytes.fromhex("28b52ffd")


def _is_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _zstd_env():
    # Compression level and worker count are fixed by this archive format.
    return {key: value for key, value in os.environ.items() if key not in {
        "ZSTD_CLEVEL", "ZSTD_NBTHREADS",
    }}


def _zstd():
    binary = shutil.which("zstd")
    if binary is None:
        raise ValueError("zstd executable not found")
    return str(Path(binary).resolve(strict=True))


def _version(binary):
    completed = subprocess.run(
        [binary, "--version"], check=True, capture_output=True,
        text=True, env=_zstd_env(),
    )
    version = completed.stdout.strip()
    if not 0 < len(version) <= 256:
        raise ValueError("unexpected zstd version output")
    return version


def _private(info):
    return info.st_uid == os.geteuid() and not info.st_mode & (stat.S_IRWXG | stat.S_IRWXO)


def _directory_info(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or not _private(info):
        raise ValueError(f"archive directory must be owned by the caller and private: {path}")
    return info


@contextmanager
def _regular(path, *, private=False):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb", buffering=0) as reader:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (private and not _private(info)):
            raise ValueError(f"expected {'private ' if private else ''}regular file: {path}")
        yield reader, info


def _fingerprint(info):
    return (
        info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
        info.st_size, info.st_mtime_ns, info.st_ctime_ns,
    )


def _unchanged(path, reader, original):
    expected = _fingerprint(original)
    if (
        _fingerprint(os.fstat(reader.fileno())) != expected
        or _fingerprint(path.lstat()) != expected
    ):
        raise ValueError(f"file changed during read: {path}")


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _create_file(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    return os.fdopen(fd, "wb")


def _hash(reader, writer=None, *, limit=None):
    checksum = hashlib.sha256()
    length = 0
    while block := reader.read(BLOCK_SIZE):
        length += len(block)
        if limit is not None and length > limit:
            raise ValueError("result exceeds expected byte count")
        checksum.update(block)
        if writer is not None:
            writer.write(block)
    return {"bytes": length, "sha256": checksum.hexdigest()}


def _validate_source(source, reader, info, expected, pipe=None):
    raw = _hash(reader, pipe, limit=info.st_size)
    _unchanged(source, reader, info)
    if raw["bytes"] != info.st_size or raw["sha256"] != expected:
        raise ValueError("source bytes disagree with the expected raw SHA-256")
    return raw


def _manifest_object(raw_text):
    def unique(pairs):
        output = {}
        for key, value in pairs:
            if key in output:
                raise ValueError(f"duplicate archive manifest field: {key}")
            output[key] = value
        return output

    manifest = json.loads(raw_text, object_pairs_hook=unique)
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schema_version", "raw", "compressed"}
        or type(manifest["schema_version"]) is not int
        or manifest["schema_version"] != SCHEMA_VERSION
    ):
        raise ValueError("invalid archive manifest schema")
    for name, extra_fields in (
        ("raw", set()), ("compressed", set(PROFILE) | {"encoder"}),
    ):
        section = manifest[name]
        if (
            not isinstance(section, dict) or set(section) != {"bytes", "sha256"} | extra_fields
            or type(section["bytes"]) is not int or not 0 <= section["bytes"] < 1 << 64
            or not _is_sha(section["sha256"])
        ):
            raise ValueError(f"invalid {name} archive manifest")
    compressed = manifest["compressed"]
    if (
        any(type(compressed[key]) is not type(value) or compressed[key] != value
            for key, value in PROFILE.items())
        or not isinstance(compressed["encoder"], str)
        or not 0 < len(compressed["encoder"]) <= 256
    ):
        raise ValueError("unsupported compressed archive profile")
    return manifest


def _read_manifest(entry):
    path = entry / MANIFEST
    with _regular(path, private=True) as (reader, info):
        raw = reader.read(MANIFEST_LIMIT + 1)
        if len(raw) > MANIFEST_LIMIT:
            raise ValueError("archive manifest too large")
        _unchanged(path, reader, info)
        return _manifest_object(raw)


def _decode(binary, reader, limit, writer):
    with subprocess.Popen(
        [binary, "-q", "-d", "-c", "--check", "--memory=64MB"],
        stdin=reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=_zstd_env(),
    ) as process:
        raw = _hash(process.stdout, writer, limit=limit)
        if process.wait() != 0:
            raise ValueError("zstd decompression failed")
        return raw


def _verify(entry, expected_sha, binary, writer=None):
    _directory_info(entry)
    if {path.name for path in entry.iterdir()} != {MANIFEST, RESULT}:
        raise ValueError("archive entry requires exactly a result and manifest")
    manifest = _read_manifest(entry)
    if manifest["raw"]["sha256"] != expected_sha:
        raise ValueError("archive directory name disagrees with raw SHA-256")
    path = entry / RESULT
    with _regular(path, private=True) as (reader, info):
        compressed = manifest["compressed"]
        if reader.read(len(ZSTD_MAGIC)) != ZSTD_MAGIC:
            raise ValueError("archive payload lacks a Zstandard frame")
        reader.seek(0)
        if info.st_size != compressed["bytes"] or _hash(
            reader, limit=compressed["bytes"],
        ) != {"bytes": compressed["bytes"], "sha256": compressed["sha256"]}:
            raise ValueError("compressed bytes disagree with archive manifest")
        reader.seek(0)
        raw = _decode(binary, reader, manifest["raw"]["bytes"], writer)
        _unchanged(path, reader, info)
    if raw != manifest["raw"]:
        raise ValueError("decoded raw bytes disagree with archive manifest")
    return manifest


def metadata(entry):
    """Read the validated small manifest before reserving restoration space."""
    entry = Path(entry)
    _directory_info(entry)
    manifest = _read_manifest(entry)
    if manifest["raw"]["sha256"] != entry.name:
        raise ValueError("archive directory name disagrees with raw SHA-256")
    return manifest


def verify(entry):
    """Return the validated manifest after checking compressed and decoded bytes."""
    entry = Path(entry)
    if not _is_sha(entry.name):
        raise ValueError("expected archive entry named by its raw SHA-256")
    return _verify(entry, entry.name, _zstd())


def _compress(binary, source, reader, info, expected, target):
    with _create_file(target) as output, subprocess.Popen(
        [binary, "-q", f"-{PROFILE['level']}", "--single-thread", "--check", "-c"],
        stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL,
        env=_zstd_env(),
    ) as process:
        raw = _validate_source(source, reader, info, expected, process.stdin)
        process.stdin.close()
        if process.wait() != 0:
            raise ValueError("zstd compression failed")
        os.fsync(output.fileno())
    return raw


def _absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


@contextmanager
def _publication_lock(root):
    _directory_info(root)
    fd = os.open(root, os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        locked = os.fstat(fd)
        current = _directory_info(root)
        if not _private(locked) or (locked.st_dev, locked.st_ino) != (
            current.st_dev, current.st_ino,
        ):
            raise ValueError("archive root changed before publication")
        yield
    finally:
        os.close(fd)


def _ensure_root(root):
    # Sync the newly created directory entries from the top down.
    missing = []
    parent = root
    while _absent(parent):
        missing.append(parent)
        parent = parent.parent
    for path in reversed(missing):
        path.mkdir(mode=0o700, exist_ok=True)
        _directory_info(path)
        _sync_directory(path.parent)
    _directory_info(root)


def publish(source, root, expected_sha):
    """Archive source bytes at root/<expected_sha>, or verify a prior publication."""
    if not _is_sha(expected_sha):
        raise ValueError("expected a lowercase raw SHA-256")
    source = Path(source)
    root = Path(root)
    _ensure_root(root)
    entry = root / expected_sha
    binary = _zstd()
    with _regular(source) as (reader, info):
        if not _absent(entry):
            _validate_source(source, reader, info, expected_sha)
            _verify(entry, expected_sha, binary)
            return entry
        with tempfile.TemporaryDirectory(prefix=".archive-", dir=root) as directory:
            staging = Path(directory)
            compressed = staging / RESULT
            raw = _compress(binary, source, reader, info, expected_sha, compressed)
            with _regular(compressed, private=True) as (data, stored):
                encoded = _hash(data)
                _unchanged(compressed, data, stored)
            manifest = {
                "schema_version": SCHEMA_VERSION,
                "raw": raw,
                "compressed": {**encoded, **PROFILE, "encoder": _version(binary)},
            }
            with _create_file(staging / MANIFEST) as output:
                output.write(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode() + b"\n")
                output.flush()
                os.fsync(output.fileno())
            _verify(staging, expected_sha, binary)
            _sync_directory(staging)
            with _publication_lock(root):
                _unchanged(source, reader, info)
                if _absent(entry):
                    os.rename(staging, entry)
                    _sync_directory(root)
                    return entry
            _verify(entry, expected_sha, binary)
    return entry


def _verify_existing_restore(output, expected):
    with _regular(output, private=True) as (reader, info):
        if info.st_size != expected["bytes"] or _hash(reader, limit=info.st_size) != expected:
            raise ValueError(f"restore destination already contains different bytes: {output}")
        _unchanged(output, reader, info)


def restore(entry, output):
    """Write verified raw bytes atomically, without overwriting existing content."""
    entry = Path(entry)
    output = Path(output)
    if not _is_sha(entry.name):
        raise ValueError("expected archive entry named by its raw SHA-256")
    binary = _zstd()
    if not _absent(output):
        manifest = _verify(entry, entry.name, binary)
        _verify_existing_restore(output, manifest["raw"])
        return output
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=output.parent) as directory:
        staging = Path(directory) / "result"
        with _create_file(staging) as target:
            manifest = _verify(entry, entry.name, binary, target)
            target.flush()
            os.fsync(target.fileno())
        try:
            os.link(staging, output, follow_symlinks=False)
        except FileExistsError:
            _verify_existing_restore(output, manifest["raw"])
        _sync_directory(output.parent)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    archive_cmd = subcommands.add_parser("archive")
    archive_cmd.add_argument("--source", type=Path, required=True)
    archive_cmd.add_argument("--root", type=Path, required=True)
    archive_cmd.add_argument("--expected-sha256", required=True)
    verify_cmd = subcommands.add_parser("verify")
    verify_cmd.add_argument("--entry", type=Path, required=True)
    restore_cmd = subcommands.add_parser("restore")
    restore_cmd.add_argument("--entry", type=Path, required=True)
    restore_cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "archive":
            print(publish(args.source, args.root, args.expected_sha256))
        elif args.command == "verify":
            print(json.dumps(verify(args.entry), sort_keys=True, separators=(",", ":")))
        else:
            print(restore(args.entry, args.output))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"archive: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

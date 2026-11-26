#!/usr/bin/env python3
"""Seal SCES compressed objects and private indexes for capped remote storage."""

from __future__ import annotations

import argparse
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import drive_crypto
from drive_archive import is_sha, read_regular, same_file, sha256, sync_directory


MAX_ENVELOPE = 10 << 20
VERSION = 1
DOMAIN = b"SWSC SCES remote artifact v1\0"
KINDS = ("object", "index")


def _context(kind: str, expected_sha256: str) -> bytes:
    if kind not in KINDS or not is_sha(expected_sha256):
        raise ValueError("expected an artifact kind and a lowercase SHA-256")
    return DOMAIN + kind.encode("ascii") + b"\0" + bytes.fromhex(expected_sha256)


def opaque_name(key: bytes, kind: str, expected_sha256: str) -> str:
    """Return a private, purpose-separated name for a pinned plaintext."""
    return drive_crypto.object_id(key, sha256(_context(kind, expected_sha256)))


def _read(path: Path, *, private: bool = False) -> bytes:
    with read_regular(path) as source:
        before = same_file(source)
        meta = os.fstat(source.fileno())
        if private and (meta.st_uid != os.geteuid() or meta.st_mode & 0o077):
            raise ValueError("existing local output must be owned and private")
        if meta.st_size > MAX_ENVELOPE:
            raise ValueError("file exceeds the native 10 MiB limit")
        data = source.read(MAX_ENVELOPE + 1)
        if len(data) > MAX_ENVELOPE or len(data) != meta.st_size or before != same_file(source):
            raise ValueError("local input changed or exceeded its limit while reading")
        return data


def _existing(path: Path) -> bytes | None:
    try:
        return _read(path, private=True)
    except FileNotFoundError:
        return None


def _publish(path: Path, data: bytes, accept_existing=None) -> tuple[bytes, str]:
    """Install a fully synced private file without replacing a prior path."""
    fd, name = tempfile.mkstemp(prefix=".sces-", dir=path.parent)
    stage = Path(name)
    try:
        with os.fdopen(fd, "wb") as target:
            os.fchmod(target.fileno(), 0o600)
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        try:
            os.link(stage, path, follow_symlinks=False)
        except FileExistsError:
            if accept_existing is None:
                raise
            prior = _read(path, private=True)
            accept_existing(prior)
            sync_directory(path.parent)
            return prior, "reused"
        sync_directory(path.parent)
        return data, "created"
    finally:
        stage.unlink(missing_ok=True)


def _verify_digest(data: bytes, expected_sha256: str) -> None:
    if not hmac.compare_digest(sha256(data), expected_sha256):
        raise ValueError("plaintext does not match the expected SHA-256")


def transfer(kind: str, opening: bool, key: bytes, source: Path, expected_sha256: str,
             output: Path, *, expected_seal: tuple[str, int | None] | None = None) -> dict:
    """Seal or open one artifact against an externally supplied plaintext digest."""
    ctx = _context(kind, expected_sha256)
    data = _read(source)

    if opening:
        sealed = data
        if expected_seal is not None:
            seal_digest, seal_bytes = expected_seal
            if seal_bytes is not None and len(sealed) != seal_bytes:
                raise ValueError("ciphertext length differs from the committed index")
            if not hmac.compare_digest(sha256(sealed), seal_digest):
                raise ValueError("ciphertext does not match the expected SHA-256")
        plaintext = drive_crypto.unseal(key, ctx, sealed, MAX_ENVELOPE)
        _verify_digest(plaintext, expected_sha256)

        def accept_prior(prior: bytes) -> None:
            if not hmac.compare_digest(prior, plaintext):
                raise ValueError("existing plaintext output does not match the pinned artifact")
    else:
        plaintext = data
        _verify_digest(plaintext, expected_sha256)

        def accept_prior(prior: bytes) -> None:
            recovered = drive_crypto.unseal(key, ctx, prior, MAX_ENVELOPE)
            if not hmac.compare_digest(recovered, plaintext):
                raise ValueError("existing encrypted output does not match the pinned artifact")

    prior = _existing(output)
    if prior is not None:
        accept_prior(prior)
        sync_directory(output.parent)
        published, status = prior, "reused"
    else:
        candidate = plaintext if opening else drive_crypto.seal(key, ctx, plaintext)
        if len(candidate) > MAX_ENVELOPE:
            raise ValueError("sealed envelope exceeds the native 10 MiB limit")
        published, status = _publish(output, candidate, accept_prior)
    if not opening:
        sealed = published

    return {
        "schema_version": VERSION,
        "operation": f"{'open' if opening else 'seal'}-{kind}",
        "artifact_kind": kind,
        "id": opaque_name(key, kind, expected_sha256),
        "plaintext_sha256": expected_sha256,
        "plaintext_bytes": len(plaintext),
        "ciphertext_sha256": sha256(sealed),
        "ciphertext_bytes": len(sealed),
        "status": status,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    keygen = commands.add_parser("keygen", help="create a new private 32-byte key")
    keygen.add_argument("output", type=Path)
    name = commands.add_parser("name", help="compute an opaque, purpose-separated name")
    name.add_argument("--kind", choices=KINDS, required=True)
    forms = [name]
    for direction in ("seal", "open"):
        for kind in KINDS:
            command = commands.add_parser(f"{direction}-{kind}")
            command.add_argument("--source", type=Path, required=True)
            command.add_argument("--output", type=Path, required=True)
            if direction == "open":
                command.add_argument("--expected-ciphertext-sha256")
                command.add_argument("--expected-ciphertext-bytes", type=int)
            forms.append(command)
    for command in forms:
        command.add_argument("--key", type=Path, required=True)
        command.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "keygen":
            _publish(args.output, os.urandom(32))
            report = {"schema_version": VERSION, "status": "created", "key_bytes": 32}
        else:
            key = drive_crypto.load_key(args.key)
            if args.command == "name":
                report = {"id": opaque_name(key, args.kind, args.expected_sha256)}
            else:
                direction, kind = args.command.split("-")
                pin = None
                if direction == "open":
                    cipher_sha = args.expected_ciphertext_sha256
                    cipher_bytes = args.expected_ciphertext_bytes
                    if cipher_sha is not None:
                        if not is_sha(cipher_sha) or (cipher_bytes is not None and
                                                       not 0 < cipher_bytes <= MAX_ENVELOPE):
                            raise ValueError("invalid ciphertext SHA-256 or length")
                        pin = (cipher_sha, cipher_bytes)
                    elif cipher_bytes is not None:
                        raise ValueError("ciphertext length requires a pinned SHA-256")
                report = transfer(kind, direction == "open", key, args.source,
                                  args.expected_sha256, args.output, expected_seal=pin)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"SCES crypto: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

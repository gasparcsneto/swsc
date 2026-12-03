#!/usr/bin/env python3
"""Evaluate opaque SCES envelope packing locally with synthetic inputs only."""

import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys

from cryptography import __version__ as cryptography_version

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import drive_crypto
import sces_crypto

MAGIC = b"SWSCCT\x01\0"
HEADER = struct.Struct(">8sI")
ENTRY = struct.Struct(">QQ32s")
MAX_BYTES = 10 << 20
MAX_MEMBERS = 256
FIXTURE_KIB = (64, 192, 640, 2048, 4096, 96, 256, 448, 768, 4096, 1024, 96)
SEED_DOMAIN = b"SWSC Container Layer probe v1\0"


def sha(data):
    return hashlib.sha256(data).digest()


def pack(envelopes):
    if not 1 <= len(envelopes) <= MAX_MEMBERS:
        raise ValueError("member count")
    if HEADER.size + len(envelopes) * ENTRY.size + sum(map(len, envelopes)) > MAX_BYTES:
        raise ValueError("container size")
    table = bytearray()
    offset = 0
    for item in envelopes:
        table += ENTRY.pack(offset, len(item), sha(item))
        offset += len(item)
    return HEADER.pack(MAGIC, len(envelopes)) + table + b"".join(envelopes)


def unpack(blob, expected):
    if not HEADER.size <= len(blob) <= MAX_BYTES or sha(blob) != expected:
        raise ValueError("outer pin or size")
    magic, count = HEADER.unpack_from(blob)
    table_end = HEADER.size + count * ENTRY.size
    if magic != MAGIC or not 1 <= count <= MAX_MEMBERS or table_end >= len(blob):
        raise ValueError("header or table bounds")
    cursor, members = 0, {}
    for i in range(count):
        offset, length, digest = ENTRY.unpack_from(blob, HEADER.size + i * ENTRY.size)
        if offset != cursor or not 0 < length <= len(blob) - table_end - cursor:
            raise ValueError("entry bounds")
        member = blob[table_end + offset : table_end + offset + length]
        if digest in members or sha(member) != digest:
            raise ValueError("duplicate or incorrect member pin")
        members[digest] = member
        cursor += length
    if table_end + cursor != len(blob):
        raise ValueError("unindexed bytes")
    return members


def reject(operation, reason):
    try:
        operation()
    except ValueError as failure:
        if reason == str(failure):
            return
        raise AssertionError("unexpected rejection reason") from failure
    raise AssertionError("damaged input accepted")


def run():
    key = os.urandom(32)
    expected = []
    for index, kib in enumerate(FIXTURE_KIB):
        source = hashlib.shake_256(SEED_DOMAIN + index.to_bytes(2, "big")).digest(kib << 10)
        frame = subprocess.run(
            ["zstd", "-q", "-1", "--single-thread", "--check", "-c"],
            input=source, capture_output=True, check=True,
        ).stdout
        context = sces_crypto._context("object", sha(frame).hex())
        envelope = drive_crypto.seal(key, context, frame)
        expected.append((source, frame, context, envelope))

    containers, group = [], []
    used = HEADER.size
    for _, _, _, envelope in expected:
        next_used = used + ENTRY.size + len(envelope)
        if next_used > MAX_BYTES or len(group) == MAX_MEMBERS:
            containers.append(pack(group))
            group, used = [], HEADER.size
        group.append(envelope)
        used += ENTRY.size + len(envelope)
    containers.append(pack(group))

    recovered = {}
    for blob in containers:
        for digest, envelope in unpack(blob, sha(blob)).items():
            if digest in recovered:
                raise ValueError("duplicate between containers")
            recovered[digest] = envelope
    for source, frame, context, envelope in expected:
        restored = drive_crypto.unseal(key, context, recovered[sha(envelope)], sces_crypto.MAX_ENVELOPE)
        raw = subprocess.run(
            ["zstd", "-q", "-d", "--check", "-c"], input=restored, capture_output=True, check=True,
        ).stdout
        if restored != frame or raw != source:
            raise ValueError("recovered bytes differ")

    blob = containers[0]
    changed = blob[:-1] + bytes([blob[-1] ^ 1])
    reject(lambda: unpack(changed, sha(blob)), "outer pin or size")
    reject(lambda: unpack(changed, sha(changed)), "duplicate or incorrect member pin")
    gap = bytearray(blob)
    struct.pack_into(">Q", gap, HEADER.size, 1)
    reject(lambda: unpack(gap, sha(gap)), "entry bounds")
    reject(lambda: unpack(blob + b"\0", sha(blob + b"\0")), "unindexed bytes")
    blank = HEADER.pack(MAGIC, MAX_MEMBERS + 1)
    reject(lambda: unpack(blank, sha(blank)), "header or table bounds")
    envelope = expected[0][3]
    duplicate = pack([envelope, envelope])
    reject(lambda: unpack(duplicate, sha(duplicate)), "duplicate or incorrect member pin")
    reject(lambda: pack([bytes(MAX_BYTES)]), "container size")
    # Having a consistent outer index cannot replace AEAD verification.
    damaged = envelope[:-1] + bytes([envelope[-1] ^ 1])
    repinned = pack([damaged])
    received = unpack(repinned, sha(repinned))[sha(damaged)]
    reject(lambda: drive_crypto.unseal(key, expected[0][2], received, MAX_BYTES),
           "envelope authentication failed")

    source_bytes = sum(len(row[0]) for row in expected)
    envelope_bytes = sum(len(row[3]) for row in expected)
    return {
        "scope": "local_synthetic_container_probe",
        "python": platform.python_version(),
        "cryptography": cryptography_version,
        "zstd": subprocess.check_output(["zstd", "--version"], text=True).strip(),
        "raw_bytes": source_bytes,
        "envelopes": len(expected),
        "envelope_bytes": envelope_bytes,
        "container_bytes": [len(blob) for blob in containers],
        "container_members": [HEADER.unpack_from(blob)[1] for blob in containers],
        "overhead_bytes": sum(map(len, containers)) - envelope_bytes,
        "recovered_exact": len(recovered),
        "negative_cases_passed": 8,
        "remote_transfers": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

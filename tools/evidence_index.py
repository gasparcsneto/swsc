#!/usr/bin/env python3
"""Maintain a transactionally appended index for externally pinned C07 evidence."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile


VERSION = 1
MAX_PLAN_BYTES = 16 << 20
MAX_RECEIPT_BYTES = 1 << 20
MAX_RUNS = 100_000
MAX_BATCH = 4096
BUFFER = 1 << 20
RUN_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
ARTIFACT_KINDS = {
    "raw", "archive_manifest", "archive_payload",
    "regeneration_manifest", "regeneration_report", "other",
}
DDL = """
CREATE TABLE checkpoint (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    plan_sha256 TEXT NOT NULL,
    plan_root_sha256 TEXT NOT NULL,
    total INTEGER NOT NULL,
    indexed INTEGER NOT NULL,
    head TEXT NOT NULL
);
CREATE TABLE plan_entry (
    position INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    identity BLOB NOT NULL,
    proof BLOB NOT NULL
);
CREATE TABLE receipt (
    position INTEGER PRIMARY KEY REFERENCES plan_entry (position),
    id TEXT NOT NULL UNIQUE REFERENCES plan_entry (id),
    payload BLOB NOT NULL,
    payload_sha256 TEXT NOT NULL,
    preceding_sha256 TEXT NOT NULL,
    chain_sha256 TEXT NOT NULL
);
"""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def json_obj(raw):
    if not isinstance(raw, (str, bytes, bytearray)):
        raise ValueError("expected textual JSON")
    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError(f"duplicate JSON field: {name}")
            result[name] = value
        return result

    def bad_constant(name):
        raise ValueError(f"invalid JSON constant: {name}")

    value = json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def keys(mapping, fields, label):
    if not isinstance(mapping, dict) or set(mapping) != set(fields):
        raise ValueError(f"unexpected or missing fields in {label}")


def is_hex(value, width=64):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{width}}}", value) is not None


def is_uint(value, limit=1 << 64):
    return type(value) is int and 0 <= value < limit


def ordinary_directory(path):
    path = Path(path).absolute()
    if ".." in path.parts:
        raise ValueError(f"unsafe directory path: {path}")
    directory = Path(path.anchor)
    for part in path.parts[1:]:
        directory /= part
        if not stat.S_ISDIR(directory.lstat().st_mode):
            raise ValueError(f"expected ordinary directory: {directory}")
    return path


@contextmanager
def opened_file(root, relative):
    if not isinstance(relative, str) or "\\" in relative or "\x00" in relative:
        raise ValueError("invalid relative file path")
    components = relative.split("/")
    if any(part in ("", ".", "..") for part in components):
        raise ValueError(f"unsafe relative file path: {relative}")
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        for component in components[:-1]:
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW,
                            dir_fd=directory)
            os.close(directory)
            directory = child
        file = os.open(components[-1], os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
                       dir_fd=directory)
        with os.fdopen(file, "rb") as stream:
            before = os.fstat(file)
            if not stat.S_ISREG(before.st_mode):
                raise ValueError(f"expected ordinary file: {relative}")
            yield stream
            after = os.fstat(file)
            current = os.stat(components[-1], dir_fd=directory, follow_symlinks=False)
            stamp = lambda info: (
                info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            )
            if stamp(before) != stamp(after) or stamp(before) != stamp(current):
                raise ValueError(f"file changed during verification: {relative}")
    finally:
        os.close(directory)


def read_limited(root, relative, limit):
    with opened_file(root, relative) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"metadata exceeds byte limit: {relative}")
    return raw


def read_plan(path, expected):
    path = Path(path)
    raw = read_limited(ordinary_directory(path.parent), path.name, MAX_PLAN_BYTES)
    if not is_hex(expected) or sha256(raw) != expected:
        raise ValueError("external C07 plan SHA-256 mismatch")
    plan = json_obj(raw)
    if (
        type(plan.get("schema_version")) is not int or plan["schema_version"] != 2
        or not is_hex(plan.get("commit"), 40) or not is_hex(plan.get("binary_sha256"))
        or not isinstance(plan.get("runs"), list) or not 1 <= len(plan["runs"]) <= MAX_RUNS
    ):
        raise ValueError("expected a frozen v2 campaign plan")
    seen = set()
    entries = []
    for run in plan["runs"]:
        if not isinstance(run, dict):
            raise ValueError("expected plan run object")
        ident = run.get("id")
        if not isinstance(ident, str) or RUN_ID.fullmatch(ident) is None or ident in seen:
            raise ValueError("invalid or duplicate plan run ID")
        seen.add(ident)
        profile = run.get("profile")
        if (
            profile not in ("baseline", "hsf")
            or any(not is_hex(run.get(key)) for key in ("scenario_sha256", "trace_sha256"))
            or (profile == "hsf" and not is_hex(run.get("policy_sha256")))
            or (profile == "baseline" and run.get("policy_sha256") is not None)
            or not is_uint(run.get("traffic_seed")) or not is_uint(run.get("fault_seed"))
            or not is_uint(run.get("offered"), (1 << 24) + 1)
        ):
            raise ValueError(f"invalid plan evidence identity: {ident}")
        entries.append((ident, {
            "profile": profile,
            "scenario_sha256": run["scenario_sha256"], "trace_sha256": run["trace_sha256"],
            "policy_sha256": run.get("policy_sha256"),
            "simulator_commit": plan["commit"], "binary_sha256": plan["binary_sha256"],
            "traffic_seed": run["traffic_seed"], "fault_seed": run["fault_seed"],
            "offered": run["offered"],
        }))
    return entries


def plan_leaf(position, ident, identity):
    return hashlib.sha256(
        b"SWSC-EFF-PLAN-LEAF-v1\x00" + canonical({"position": position, "id": ident, "identity": identity})
    ).digest()


def plan_branch(left, right):
    return hashlib.sha256(b"SWSC-EFF-PLAN-BRANCH-v1\x00" + left + right).digest()


def plan_tree(entries):
    empty = hashlib.sha256(b"SWSC-EFF-PLAN-EMPTY-v1\x00").digest()
    leaves = [plan_leaf(position, ident, identity)
              for position, (ident, identity) in enumerate(entries, 1)]
    leaf_count = 1 << (len(leaves) - 1).bit_length()
    level = leaves + [empty] * (leaf_count - len(leaves))
    levels = []
    while len(level) > 1:
        levels.append(level)
        level = [plan_branch(left, right) for left, right in zip(level[::2], level[1::2])]
    return level[0].hex(), levels


def plan_proof(levels, position):
    index = position - 1
    return b"".join(level[(index >> depth) ^ 1] for depth, level in enumerate(levels))


def check_plan_proof(current, position, ident, identity, proof):
    if not isinstance(proof, bytes) or len(proof) != (current["total"] - 1).bit_length() * 32:
        raise ValueError(f"invalid cached plan proof: {ident}")
    digest = plan_leaf(position, ident, identity)
    index = position - 1
    for offset in range(0, len(proof), 32):
        sibling = proof[offset:offset + 32]
        digest = plan_branch(sibling, digest) if index & 1 else plan_branch(digest, sibling)
        index >>= 1
    if digest.hex() != current["plan_root_sha256"]:
        raise ValueError(f"cached plan proof differs from frozen plan: {ident}")


def genesis(plan_sha256, plan_root, total):
    return sha256(b"SWSC-EFF-INDEX-GENESIS-v1\x00" + bytes.fromhex(plan_sha256)
                  + bytes.fromhex(plan_root) + total.to_bytes(8, "big"))


def link_hash(previous, position, payload_sha256):
    return sha256(b"SWSC-EFF-INDEX-RECEIPT-v1\x00" + bytes.fromhex(previous)
                  + position.to_bytes(8, "big") + bytes.fromhex(payload_sha256))


def checkpoint(plan, plan_root, total, indexed, head):
    return {"schema_version": VERSION, "plan_sha256": plan, "plan_root_sha256": plan_root,
            "total": total, "indexed": indexed, "head_sha256": head}


def checkpoint_digest(value):
    return sha256(canonical(value))


def sync_parent(path):
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def index_path(value):
    path = Path(value)
    return ordinary_directory(path.parent) / path.name


def check_database(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("index must be a private ordinary file owned by the caller")


@contextmanager
def connection(path, *, read_only=False):
    check_database(path)
    mode = "ro" if read_only else "rw"
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, isolation_level=None)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        if not read_only and db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise ValueError("index requires SQLite rollback-journal mode")
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def create_db(path, plan_digest, entries):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    os.close(fd)
    plan_root, levels = plan_tree(entries)
    with connection(path) as db:
        # The database is still a private staging file at this point.
        db.executescript(DDL)
        with transaction(db, write=True):
            db.execute(f"PRAGMA user_version={VERSION}")
            initial = genesis(plan_digest, plan_root, len(entries))
            db.execute("INSERT INTO checkpoint VALUES (1, ?, ?, ?, 0, ?)",
                       (plan_digest, plan_root, len(entries), initial))
            db.executemany("INSERT INTO plan_entry VALUES (?, ?, ?, ?)", (
                (position, ident, canonical(identity), plan_proof(levels, position))
                for position, (ident, identity) in enumerate(entries, 1)
            ))
    return checkpoint(plan_digest, plan_root, len(entries), 0, initial)


def check_payload(position, payload, payload_sha256, preceding, chain):
    if (
        not isinstance(payload, bytes) or not is_hex(payload_sha256)
        or not is_hex(preceding) or not is_hex(chain)
        or sha256(payload) != payload_sha256 or link_hash(preceding, position, payload_sha256) != chain
    ):
        raise ValueError(f"invalid receipt hash chain at position {position}")


def load_checkpoint(db, plan_digest, expected_anchor):
    if not is_hex(plan_digest) or not is_hex(expected_anchor):
        raise ValueError("pinned plan and checkpoint SHA-256 are required")
    if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        raise ValueError("unsupported evidence index version")
    row = db.execute("SELECT plan_sha256,plan_root_sha256,total,indexed,head FROM checkpoint WHERE singleton=1").fetchone()
    if row is None:
        raise ValueError("missing index checkpoint")
    plan, plan_root, total, indexed, head = row
    if (
        plan != plan_digest or not is_hex(plan_root)
        or not is_uint(total, MAX_RUNS + 1) or total == 0
        or not is_uint(indexed, total + 1) or not is_hex(head)
    ):
        raise ValueError("invalid index checkpoint or mismatched pinned plan")
    value = checkpoint(plan, plan_root, total, indexed, head)
    if checkpoint_digest(value) != expected_anchor:
        raise ValueError("checkpoint SHA-256 differs from the external anchor")
    # SQLite can read the end by primary key. Never scan older receipt pages
    # when appending after an externally anchored checkpoint.
    tip = db.execute(
        "SELECT position,payload,payload_sha256,preceding_sha256,chain_sha256 "
        "FROM receipt ORDER BY position DESC LIMIT 1"
    ).fetchone()
    if tip is None:
        if indexed != 0 or head != genesis(plan, plan_root, total):
            raise ValueError("empty index disagrees with its checkpoint")
    else:
        if tip[0] != indexed or tip[4] != head:
            raise ValueError("index tip disagrees with its checkpoint")
        check_payload(*tip)
    return value, int(tip is not None)


def receipt_metrics():
    return {"receipts_read": 0, "receipt_bytes_read": 0, "artifact_bytes_read": 0,
            "plan_entries_read": 0, "tip_rows_read": 0}


def hash_artifact(root, location, expected_size, counters, keep=False):
    if not is_uint(expected_size):
        raise ValueError(f"invalid artifact size: {location}")
    digest = hashlib.sha256()
    consumed = 0
    collected = bytearray() if keep else None
    if keep and expected_size > MAX_RECEIPT_BYTES:
        raise ValueError("archive manifest exceeds metadata byte limit")
    with opened_file(root, location) as stream:
        if os.fstat(stream.fileno()).st_size != expected_size:
            raise ValueError(f"artifact size mismatch: {location}")
        while chunk := stream.read(BUFFER):
            consumed += len(chunk)
            counters["artifact_bytes_read"] += len(chunk)
            if consumed > expected_size:
                raise ValueError(f"artifact grew while reading: {location}")
            digest.update(chunk)
            if collected is not None:
                collected.extend(chunk)
    if consumed != expected_size:
        raise ValueError(f"artifact size mismatch: {location}")
    return digest.hexdigest(), collected


def validate_receipt(value, ident, expected_identity, plan_digest, artifacts, counters):
    keys(value, {"schema_version", "id", "plan_sha256", "identity", "original", "artifacts"}, "receipt")
    if (
        type(value["schema_version"]) is not int or value["schema_version"] != VERSION
        or value["id"] != ident or value["plan_sha256"] != plan_digest
        or canonical(value["identity"]) != canonical(expected_identity)
    ):
        raise ValueError(f"receipt identity disagrees with frozen plan: {ident}")
    original = value["original"]
    keys(original, {"sha256", "bytes"}, "original evidence")
    if not is_hex(original["sha256"]) or not is_uint(original["bytes"]):
        raise ValueError(f"invalid original evidence identity: {ident}")
    parts = value["artifacts"]
    if not isinstance(parts, list) or not 1 <= len(parts) <= 32:
        raise ValueError(f"expected bounded available artifact list: {ident}")

    known = {}
    paths = set()
    archive_manifest = None
    for artifact in parts:
        keys(artifact, {"kind", "path", "sha256", "bytes"}, "artifact")
        kind, path = artifact["kind"], artifact["path"]
        if (
            not isinstance(kind, str) or kind not in ARTIFACT_KINDS
            or not isinstance(path, str) or path in paths
            or kind != "other" and kind in known
            or not is_hex(artifact["sha256"])
        ):
            raise ValueError(f"invalid or duplicate artifact: {ident}")
        paths.add(path)
        observed, raw = hash_artifact(artifacts, path, artifact["bytes"], counters,
                                      keep=kind == "archive_manifest")
        if observed != artifact["sha256"]:
            raise ValueError(f"artifact SHA-256 mismatch: {path}")
        known[kind] = {"sha256": observed, "bytes": artifact["bytes"]}
        if raw is not None:
            archive_manifest = json_obj(raw)
    if "raw" in known and known["raw"] != original:
        raise ValueError(f"raw artifact disagrees with original evidence: {ident}")
    if ("archive_manifest" in known) != ("archive_payload" in known):
        raise ValueError(f"archive artifacts must be paired: {ident}")
    if archive_manifest is not None:
        keys(archive_manifest, {"schema_version", "raw", "compressed"}, "archive manifest")
        compressed = archive_manifest["compressed"]
        keys(compressed, {"sha256", "bytes", "codec", "encoder", "level", "threads"}, "archive profile")
        if (
            type(archive_manifest["schema_version"]) is not int
            or archive_manifest["schema_version"] != 1
            or canonical(archive_manifest["raw"]) != canonical(original)
            or compressed["codec"] != "zstd"
            or not all(type(compressed[key]) is int and compressed[key] == 1 for key in ("level", "threads"))
            or not isinstance(compressed["encoder"], str) or not 1 <= len(compressed["encoder"]) <= 256
            or canonical({key: compressed[key] for key in ("sha256", "bytes")})
            != canonical(known["archive_payload"])
        ):
            raise ValueError(f"archive manifest does not bind original and payload: {ident}")
    if "raw" not in known and archive_manifest is None:
        raise ValueError(f"receipt lacks available raw or lossless archive evidence: {ident}")


def read_receipt(directory, ident, counters):
    raw = read_limited(directory, f"{ident}.json", MAX_RECEIPT_BYTES)
    counters["receipts_read"] += 1
    counters["receipt_bytes_read"] += len(raw)
    return json_obj(raw)


def append_rows(db, current, limit, receipts, artifacts, counters):
    if not is_uint(limit, current["total"] - current["indexed"] + 1) or limit < 1:
        raise ValueError("batch exceeds the remaining frozen plan")
    previous = current["head_sha256"]
    for position in range(current["indexed"] + 1, current["indexed"] + limit + 1):
        row = db.execute("SELECT id,identity,proof FROM plan_entry WHERE position=?", (position,)).fetchone()
        if row is None:
            raise ValueError(f"missing plan entry {position}")
        counters["plan_entries_read"] += 1
        ident, stored_identity, proof = row
        identity = json_obj(stored_identity)
        check_plan_proof(current, position, ident, identity, proof)
        value = read_receipt(receipts, ident, counters)
        validate_receipt(value, ident, identity, current["plan_sha256"], artifacts, counters)
        payload = canonical(value)
        receipt_sha = sha256(payload)
        chain = link_hash(previous, position, receipt_sha)
        db.execute("INSERT INTO receipt VALUES (?, ?, ?, ?, ?, ?)",
                   (position, ident, payload, receipt_sha, previous, chain))
        previous = chain
    indexed = current["indexed"] + limit
    db.execute("UPDATE checkpoint SET indexed=?,head=? WHERE singleton=1", (indexed, previous))
    return checkpoint(current["plan_sha256"], current["plan_root_sha256"],
                      current["total"], indexed, previous)


def status(value, metrics):
    return {"checkpoint": value, "checkpoint_sha256": checkpoint_digest(value), "work": metrics}


def init(index, plan, plan_digest):
    index = index_path(index)
    entries = read_plan(plan, plan_digest)
    counters = receipt_metrics()
    counters["plan_entries_read"] = len(entries)
    with tempfile.TemporaryDirectory(prefix=".evidence-index-", dir=index.parent) as folder:
        staging = Path(folder) / "index.sqlite"
        current = create_db(staging, plan_digest, entries)
        os.link(staging, index, follow_symlinks=False)
        sync_parent(index)
    return status(current, counters)


def append(index, plan_digest, anchor, receipts, artifacts, limit):
    if not is_uint(limit, MAX_BATCH + 1) or limit < 1:
        raise ValueError(f"batch size must be in 1..{MAX_BATCH}")
    index = index_path(index)
    receipts = ordinary_directory(receipts)
    artifacts = ordinary_directory(artifacts)
    counters = receipt_metrics()
    with connection(index) as db, transaction(db, write=True):
        current, counters["tip_rows_read"] = load_checkpoint(db, plan_digest, anchor)
        current = append_rows(db, current, limit, receipts, artifacts, counters)
    return status(current, counters)


def audit(index, plan, plan_digest, anchor, artifacts, *, receipts=None, require_complete=False):
    index = index_path(index)
    entries = read_plan(plan, plan_digest)
    artifacts = ordinary_directory(artifacts)
    if receipts is not None:
        receipts = ordinary_directory(receipts)
    counters = receipt_metrics()
    with connection(index, read_only=True) as db, transaction(db, write=False):
        current, counters["tip_rows_read"] = load_checkpoint(db, plan_digest, anchor)
        if len(entries) != current["total"] or (
            require_complete and current["indexed"] != current["total"]
        ):
            raise ValueError("index scope or completeness disagrees with frozen plan")
        root, levels = plan_tree(entries)
        if root != current["plan_root_sha256"]:
            raise ValueError("indexed plan Merkle root differs from frozen plan")
        plan_rows = db.execute("SELECT position,id,identity,proof FROM plan_entry ORDER BY position")
        for position, pair in enumerate(entries, 1):
            counters["plan_entries_read"] += 1
            ident, identity = pair
            if plan_rows.fetchone() != (position, ident, canonical(identity), plan_proof(levels, position)):
                raise ValueError(f"cached plan row differs from frozen plan: {ident}")
        if plan_rows.fetchone() is not None:
            raise ValueError("unexpected cached plan rows")
        previous = genesis(plan_digest, root, current["total"])
        rows = db.execute(
            "SELECT position,id,payload,payload_sha256,preceding_sha256,chain_sha256 "
            "FROM receipt ORDER BY position"
        )
        verified = 0
        for position, ident, payload, receipt_sha, preceding, chain in rows:
            if position != verified + 1 or position > current["indexed"] or preceding != previous:
                raise ValueError("receipt chain has a gap or broken link")
            expect_id, identity = entries[position - 1]
            if ident != expect_id:
                raise ValueError("receipt ID disagrees with frozen plan")
            check_payload(position, payload, receipt_sha, preceding, chain)
            value = json_obj(payload)
            counters["receipts_read"] += 1
            counters["receipt_bytes_read"] += len(payload)
            if canonical(value) != payload:
                raise ValueError(f"noncanonical stored receipt: {ident}")
            if receipts is not None and canonical(read_receipt(receipts, ident, counters)) != payload:
                raise ValueError(f"authoritative receipt differs from index: {ident}")
            validate_receipt(value, ident, identity, plan_digest, artifacts, counters)
            previous = chain
            verified = position
        if verified != current["indexed"] or previous != current["head_sha256"]:
            raise ValueError("integral audit does not reproduce the external checkpoint")
    return status(current, counters)


def recover(index, plan, plan_digest, anchor, receipts, artifacts, count):
    index = index_path(index)
    entries = read_plan(plan, plan_digest)
    receipts = ordinary_directory(receipts)
    artifacts = ordinary_directory(artifacts)
    if not is_uint(count, len(entries) + 1) or not is_hex(anchor):
        raise ValueError("invalid recovery count or external checkpoint digest")
    counters = receipt_metrics()
    counters["plan_entries_read"] = len(entries)
    with tempfile.TemporaryDirectory(prefix=".evidence-recovery-", dir=index.parent) as folder:
        staging = Path(folder) / "index.sqlite"
        current = create_db(staging, plan_digest, entries)
        if count:
            with connection(staging) as db, transaction(db, write=True):
                current = append_rows(db, current, count, receipts, artifacts, counters)
                if checkpoint_digest(current) != anchor:
                    raise ValueError("authoritative receipts do not reproduce the external checkpoint")
        elif checkpoint_digest(current) != anchor:
            raise ValueError("empty recovery does not reproduce the external checkpoint")
        os.link(staging, index, follow_symlinks=False)
        sync_parent(index)
    return status(current, counters)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "append", "audit", "recover"):
        sub = commands.add_parser(name)
        sub.add_argument("--index", required=True, type=Path)
        sub.add_argument("--plan-sha256", required=True)
        if name != "append":
            sub.add_argument("--plan", required=True, type=Path)
        if name != "init":
            sub.add_argument("--checkpoint-sha256", required=True)
            sub.add_argument("--artifacts", required=True, type=Path)
            sub.add_argument("--receipts", required=name != "audit", type=Path)
        if name == "append":
            sub.add_argument("--limit", required=True, type=int)
        elif name == "recover":
            sub.add_argument("--count", required=True, type=int)
        elif name == "audit":
            sub.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = init(args.index, args.plan, args.plan_sha256)
        elif args.command == "append":
            result = append(args.index, args.plan_sha256, args.checkpoint_sha256,
                            args.receipts, args.artifacts, args.limit)
        elif args.command == "audit":
            result = audit(args.index, args.plan, args.plan_sha256, args.checkpoint_sha256,
                           args.artifacts, receipts=args.receipts, require_complete=args.require_complete)
        else:
            result = recover(args.index, args.plan, args.plan_sha256, args.checkpoint_sha256,
                             args.receipts, args.artifacts, args.count)
        print(canonical(result).decode(), end="")
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        print(f"evidence index: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

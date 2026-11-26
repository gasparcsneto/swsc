#!/usr/bin/env python3
"""Coordinate immutable SCES transfer receipts and rebuildable local lookup."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile


MAX_JSON = 10 << 20
MAX_CIPHER = 10 << 20
MAX_SEGMENTS = 32768
RAW_BLOCK = 9 << 20
HEX = re.compile(r"[0-9a-f]{64}")
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,255}")
CATEGORIES = ("plans", "receipts", "manifests", "deliveries")
REBUILD_MARKER = ".index-rebuild.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS plans(raw TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS objects(
    stored TEXT PRIMARY KEY,
    stored_bytes INTEGER NOT NULL,
    raw TEXT NOT NULL,
    raw_bytes INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS missing(
    raw TEXT NOT NULL,
    position INTEGER NOT NULL,
    stored TEXT NOT NULL,
    PRIMARY KEY(raw, position)
);
CREATE INDEX IF NOT EXISTS missing_object ON missing(stored);
CREATE TABLE IF NOT EXISTS receipts(stored TEXT PRIMARY KEY, stored_bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries(raw TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS remote_refs(
    ref TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    key TEXT NOT NULL
);
"""


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def stable_state(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def regular_file(path, maximum):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 <= info.st_size <= maximum:
            raise ValueError("expected a bounded regular file")
        yield source, info.st_size
        if stable_state(info) != stable_state(os.fstat(source.fileno())) or (
            stable_state(info) != stable_state(os.stat(path, follow_symlinks=False))
        ):
            raise ValueError("file changed while reading")


def read_json(path, *, require_canonical=False):
    with regular_file(path, MAX_JSON) as (source, size):
        raw = source.read(size + 1)
    if len(raw) != size:
        raise ValueError("JSON size changed while reading")
    value = json.loads(raw, object_pairs_hook=unique_object)
    if require_canonical and canonical(value) != raw:
        raise ValueError("authoritative JSON is not canonical")
    return value


def verify_readback(path, expected_sha, expected_bytes):
    with regular_file(path, expected_bytes) as (source, size):
        if size != expected_bytes or hashlib.file_digest(source, "sha256").hexdigest() != expected_sha:
            raise ValueError("readback differs from the pinned ciphertext")


def fsync_directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def present(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def exclusive_json(path, value):
    payload = canonical(value)
    if len(payload) > MAX_JSON:
        raise ValueError("JSON exceeds the supported metadata limit")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".sces-write-") as temporary:
        temporary.write(payload)
        temporary.flush()
        os.fsync(temporary.fileno())
        try:
            os.link(temporary.name, path, follow_symlinks=False)
        except FileExistsError:
            with regular_file(path, MAX_JSON) as (existing, size):
                if size != len(payload) or existing.read(size + 1) != payload:
                    raise ValueError("immutable JSON already exists with different bytes") from None
    fsync_directory(path.parent)
    return digest(payload)


def remove_internal(path):
    path.unlink(missing_ok=True)
    fsync_directory(path.parent)


def sha(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError("invalid SHA-256 pin")
    return value


def size(value, bound, minimum=1):
    if type(value) is not int or not minimum <= value <= bound:
        raise ValueError("invalid byte count")
    return value


def ref(value):
    if not isinstance(value, str) or not REF.fullmatch(value):
        raise ValueError("expected a logical remote reference without URL or path")
    return value


def fields(value, keys):
    if not isinstance(value, dict) or value.keys() != set(keys.split()) or type(value["schema_version"]) is not int:
        raise ValueError("unexpected JSON fields")
    if value["schema_version"] != 1:
        raise ValueError("unsupported schema version")


def draft(value):
    fields(value, "schema_version codec raw_sha256 raw_bytes segments")
    if value["codec"] != "zstd-l1":
        raise ValueError("unsupported SCES draft codec")
    sha(value["raw_sha256"])
    raw_size = size(value["raw_bytes"], RAW_BLOCK * MAX_SEGMENTS, 0)
    segments = value["segments"]
    if not isinstance(segments, list) or len(segments) != (raw_size + RAW_BLOCK - 1) // RAW_BLOCK:
        raise ValueError("invalid segment list")
    total = 0
    observed = {}
    for position, segment in enumerate(segments):
        keys = {"index", "raw_sha256", "raw_bytes", "stored_sha256", "stored_bytes"}
        if not isinstance(segment, dict) or segment.keys() != keys:
            raise ValueError("unexpected segment fields")
        if type(segment["index"]) is not int or segment["index"] != position:
            raise ValueError("segment positions must be contiguous and begin at zero")
        raw_sha = sha(segment["raw_sha256"])
        raw_bytes = size(segment["raw_bytes"], RAW_BLOCK)
        if raw_bytes != min(RAW_BLOCK, raw_size - total):
            raise ValueError("segment length disagrees with SCES block size")
        stored_sha = sha(segment["stored_sha256"])
        stored_bytes = size(segment["stored_bytes"], MAX_CIPHER)
        identity = stored_bytes, raw_sha, raw_bytes
        if observed.setdefault(stored_sha, identity) != identity:
            raise ValueError("different identities for one stored segment")
        total += raw_bytes
    if total != raw_size or (not segments and value["raw_sha256"] != digest(b"")) or (
        len(segments) == 1 and value["raw_sha256"] != segments[0]["raw_sha256"]
    ):
        raise ValueError("draft segments disagree with raw result")
    return value


def object_receipt(value):
    fields(value, "schema_version stored_sha256 stored_bytes ciphertext_sha256 ciphertext_bytes remote_ref")
    sha(value["stored_sha256"])
    size(value["stored_bytes"], MAX_CIPHER)
    sha(value["ciphertext_sha256"])
    size(value["ciphertext_bytes"], MAX_CIPHER)
    ref(value["remote_ref"])
    return value


def delivery(value):
    fields(value, "schema_version raw_sha256 manifest_sha256 ciphertext_sha256 ciphertext_bytes remote_ref")
    sha(value["raw_sha256"])
    sha(value["manifest_sha256"])
    sha(value["ciphertext_sha256"])
    size(value["ciphertext_bytes"], MAX_CIPHER)
    ref(value["remote_ref"])
    return value


def state_directory(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if path.resolve(strict=True) != path or not stat.S_ISDIR(info.st_mode) or (
        info.st_uid != os.geteuid() or info.st_mode & 0o077
    ):
        raise ValueError("SCES state must be in an ordinary owner-only directory")
    return path


@contextmanager
def locked_state(path):
    root = state_directory(Path(path).absolute(), create=True)
    for category in CATEGORIES:
        state_directory(root / category, create=True)
    fd = os.open(root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("invalid state lock")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield root
    finally:
        os.close(fd)


@contextmanager
def database(path):
    if present(path) and not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("invalid derived index path")
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA synchronous=FULL")
        connection.executescript(SCHEMA)
        yield connection
    finally:
        connection.close()


def record_path(root, category, key):
    return root / category / (sha(key) + ".json")


def cache_plan(db, value):
    current = value["raw_sha256"]
    db.execute("INSERT OR IGNORE INTO plans VALUES (?)", (current,))
    seen = set()
    for segment in value["segments"]:
        stored = segment["stored_sha256"]
        if stored in seen:
            continue
        seen.add(stored)
        identity = segment["stored_bytes"], segment["raw_sha256"], segment["raw_bytes"]
        db.execute("INSERT OR IGNORE INTO objects VALUES (?,?,?,?)", (stored, *identity))
        if db.execute("SELECT stored_bytes, raw, raw_bytes FROM objects WHERE stored=?", (stored,)).fetchone() != identity:
            raise ValueError("stored object conflicts with a registered plan")
        prior = db.execute("SELECT stored_bytes FROM receipts WHERE stored=?", (stored,)).fetchone()
        if prior is not None:
            if prior != (identity[0],):
                raise ValueError("stored size conflicts with an authoritative receipt")
        else:
            db.execute("INSERT OR IGNORE INTO missing VALUES (?,?,?)", (current, segment["index"], stored))


def unique_remote(db, kind, key, remote_ref):
    prior = db.execute("SELECT kind, key FROM remote_refs WHERE ref=?", (remote_ref,)).fetchone()
    if prior is not None and prior != (kind, key):
        raise ValueError("remote reference already belongs to a different confirmation")


def cache_receipt(db, value):
    stored, length = value["stored_sha256"], value["stored_bytes"]
    expected = db.execute("SELECT stored_bytes FROM objects WHERE stored=?", (stored,)).fetchone()
    if expected != (length,):
        raise ValueError("receipt does not match any registered object")
    unique_remote(db, "receipts", stored, value["remote_ref"])
    db.execute("INSERT OR IGNORE INTO remote_refs VALUES (?,?,?)", (value["remote_ref"], "receipts", stored))
    db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?)", (stored, length))
    db.execute("DELETE FROM missing WHERE stored=?", (stored,))


def cache_delivery(db, value):
    raw = value["raw_sha256"]
    if db.execute("SELECT 1 FROM plans WHERE raw=?", (raw,)).fetchone() is None:
        raise ValueError("delivery has no registered plan")
    if db.execute("SELECT 1 FROM missing WHERE raw=? LIMIT 1", (raw,)).fetchone() is not None:
        raise ValueError("delivery has unconfirmed objects")
    unique_remote(db, "deliveries", raw, value["remote_ref"])
    db.execute("INSERT OR IGNORE INTO remote_refs VALUES (?,?,?)", (value["remote_ref"], "deliveries", raw))
    db.execute("INSERT OR IGNORE INTO deliveries VALUES (?)", (raw,))


def authority(root, category, key):
    path = record_path(root, category, key)
    value = read_json(path, require_canonical=True)
    if category == "plans":
        value = draft(value)
    elif category == "receipts":
        value = object_receipt(value)
    else:
        value = delivery(value)
    if value["stored_sha256" if category == "receipts" else "raw_sha256"] != key:
        raise ValueError("authoritative filename disagrees with its identity")
    return value


def update_index(root, db, category, key):
    value = authority(root, category, key)
    if category == "plans":
        cache_plan(db, value)
    elif category == "receipts":
        cache_receipt(db, value)
    else:
        if manifest_pin(root, key) != value["manifest_sha256"]:
            raise ValueError("delivery manifest pin differs from its prepared manifest")
        cache_delivery(db, value)


def replay_intent(root, db):
    path = root / ".intent.json"
    if not present(path):
        return
    value = read_json(path, require_canonical=True)
    fields(value, "schema_version category key")
    category, key = value["category"], sha(value["key"])
    if category not in {"plans", "receipts", "deliveries"}:
        raise ValueError("invalid index recovery intent")
    if present(record_path(root, category, key)):
        with db:
            update_index(root, db, category, key)
    remove_internal(path)


def commit_authority(root, db, category, key, value):
    path = record_path(root, category, key)
    if present(path):
        if authority(root, category, key) != value:
            raise ValueError("immutable authority already exists with different data")
        return
    intent = root / ".intent.json"
    exclusive_json(intent, {"schema_version": 1, "category": category, "key": key})
    exclusive_json(path, value)
    replay_intent(root, db)


def lookup_pending(root):
    path = root / "pending.json"
    if not present(path):
        return None
    pending = read_json(path, require_canonical=True)
    kind = pending.get("kind") if isinstance(pending, dict) else None
    required = "schema_version kind raw_sha256 ciphertext_sha256 ciphertext_bytes"
    if kind == "object":
        fields(pending, required + " stored_sha256 stored_bytes")
        key = sha(pending["stored_sha256"])
        size(pending["stored_bytes"], MAX_CIPHER)
        confirmed = "receipts"
    elif kind == "final":
        fields(pending, required + " manifest_sha256")
        key = sha(pending["raw_sha256"])
        sha(pending["manifest_sha256"])
        confirmed = "deliveries"
    else:
        raise ValueError("invalid pending transfer type")
    sha(pending["raw_sha256"])
    sha(pending["ciphertext_sha256"])
    size(pending["ciphertext_bytes"], MAX_CIPHER)
    if present(record_path(root, confirmed, key)):
        previous = authority(root, confirmed, key)
        except_fields = {"schema_version", "kind"} | ({"raw_sha256"} if kind == "object" else set())
        if any(previous[field] != expected for field, expected in pending.items() if field not in except_fields):
            raise ValueError("pending transfer conflicts with confirmed authority")
        remove_internal(path)
        return None
    return pending


def next_transfer(root, db, raw):
    sha(raw)
    if db.execute("SELECT 1 FROM plans WHERE raw=?", (raw,)).fetchone() is None:
        raise ValueError("register the artifact draft first")
    pending = lookup_pending(root)
    if pending is not None:
        if pending["raw_sha256"] == raw:
            return {"status": "pending", **pending}
        return {"status": "blocked", "pending": pending}
    row = db.execute(
        "SELECT missing.position, missing.stored, objects.stored_bytes "
        "FROM missing JOIN objects ON objects.stored=missing.stored "
        "WHERE missing.raw=? ORDER BY missing.position LIMIT 1", (raw,),
    ).fetchone()
    if row is None:
        return {"status": "complete", "raw_sha256": raw}
    return {"status": "ready", "raw_sha256": raw, "index": row[0],
            "stored_sha256": row[1], "stored_bytes": row[2]}


def reserve(root, db, args, *, final=False):
    raw = sha(args.raw_sha256)
    pending = {"schema_version": 1, "kind": "final" if final else "object", "raw_sha256": raw,
               "ciphertext_sha256": sha(args.ciphertext_sha256),
               "ciphertext_bytes": size(args.ciphertext_bytes, MAX_CIPHER)}
    old = lookup_pending(root)
    if old is not None:
        remembered = {key: value for key, value in old.items() if key != "stored_bytes"}
        supplied = {**pending, "manifest_sha256" if final else "stored_sha256":
                    sha(args.manifest_sha256 if final else args.stored_sha256)}
        if remembered != supplied:
            raise ValueError("one other transfer is pending; confirm its readback first")
        return {"status": "pending", **old}
    if final:
        pending["manifest_sha256"] = sha(args.manifest_sha256)
        if manifest_pin(root, raw) != pending["manifest_sha256"]:
            raise ValueError("ciphertext must be prepared from the pinned final manifest")
        if present(record_path(root, "deliveries", raw)):
            raise ValueError("the final manifest delivery is already confirmed")
    else:
        next_object = next_transfer(root, db, raw)
        want = sha(args.stored_sha256)
        if next_object["status"] != "ready" or next_object["stored_sha256"] != want:
            raise ValueError("reserve the next unconfirmed object")
        pending["stored_sha256"], pending["stored_bytes"] = want, next_object["stored_bytes"]
    exclusive_json(root / "pending.json", pending)
    return {"status": "pending", **pending}


def confirm(root, db, args, *, final=False):
    key = sha(args.raw_sha256 if final else args.stored_sha256)
    category = "deliveries" if final else "receipts"
    remote_ref = ref(args.remote_ref)
    if present(record_path(root, category, key)):
        value = authority(root, category, key)
        if value["remote_ref"] != remote_ref:
            raise ValueError("remote reference differs from the prior confirmation")
    else:
        pending = lookup_pending(root)
        id_field = "raw_sha256" if final else "stored_sha256"
        if pending is None or pending["kind"] != ("final" if final else "object") or pending[id_field] != key:
            raise ValueError("the requested transfer has no matching reservation")
        keep = {"schema_version", "ciphertext_sha256", "ciphertext_bytes"}
        keep |= {"raw_sha256", "manifest_sha256"} if final else {"stored_sha256", "stored_bytes"}
        value = {field: pending[field] for field in keep}
        value["remote_ref"] = remote_ref
    if final and (
        sha(args.expected_ciphertext_sha256) != value["ciphertext_sha256"]
        or size(args.expected_ciphertext_bytes, MAX_CIPHER) != value["ciphertext_bytes"]
        or manifest_pin(root, key) != value["manifest_sha256"]
    ):
        raise ValueError("final response differs from the externally pinned ciphertext or manifest")
    unique_remote(db, category, key, remote_ref)
    verify_readback(args.readback, value["ciphertext_sha256"], value["ciphertext_bytes"])
    commit_authority(root, db, category, key, value)
    lookup_pending(root)
    return {"status": "delivered" if final else "confirmed", **value}


def prepare_manifest(root, db, raw, output):
    if next_transfer(root, db, raw)["status"] != "complete":
        raise ValueError("all distinct objects must be confirmed before finalizing")
    plan = authority(root, "plans", raw)
    receipts = []
    seen = set()
    for segment in plan["segments"]:
        key = segment["stored_sha256"]
        if key in seen:
            continue
        seen.add(key)
        receipt = authority(root, "receipts", key)
        if receipt["stored_bytes"] != segment["stored_bytes"]:
            raise ValueError("receipt size does not match the frozen draft")
        receipts.append({k: v for k, v in receipt.items() if k != "schema_version"})
    value = {"schema_version": 1, "draft": plan, "objects": receipts}
    expected = exclusive_json(record_path(root, "manifests", raw), value)
    if exclusive_json(output, value) != expected:
        raise ValueError("manifest copy disagrees with its immutable local reference")
    return {"status": "prepared", "raw_sha256": raw, "manifest_sha256": expected,
            "objects": len(receipts)}


def manifest_pin(root, raw):
    value = read_json(record_path(root, "manifests", raw), require_canonical=True)
    fields(value, "schema_version draft objects")
    if draft(value["draft"]) != authority(root, "plans", raw):
        raise ValueError("prepared manifest disagrees with its authoritative draft")
    objects = value["objects"]
    if not isinstance(objects, list):
        raise ValueError("invalid prepared manifest object list")
    expected = list(dict.fromkeys(segment["stored_sha256"] for segment in value["draft"]["segments"]))
    if len(objects) != len(expected):
        raise ValueError("prepared manifest missing confirmed objects")
    for key, receipt in zip(expected, objects, strict=True):
        if receipt != {k: v for k, v in authority(root, "receipts", key).items() if k != "schema_version"}:
            raise ValueError("prepared manifest disagrees with an authoritative receipt")
    return digest(canonical(value))


def old_index_sidecars(root):
    sidecars = []
    for name in ("index.sqlite", "index.sqlite-journal", "index.sqlite-wal", "index.sqlite-shm"):
        path = root / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise ValueError("expected a regular owner-controlled index cache file")
        if name != "index.sqlite":
            sidecars.append(path)
    return sidecars


def rebuild(root):
    counts = {}
    with tempfile.TemporaryDirectory(dir=root, prefix=".sces-index-") as staging:
        index = Path(staging) / "index.sqlite"
        with database(index) as db, db:
            for category in ("plans", "receipts", "deliveries"):
                count = 0
                for path in sorted((root / category).iterdir()):
                    if path.suffix != ".json":
                        continue
                    update_index(root, db, category, path.stem)
                    count += 1
                counts[category] = count
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("rebuilt index failed integrity check")

        # A hot rollback journal or WAL belongs to the old database. Block all
        # index use if the process stops between discarding them and replacing it.
        sidecars = old_index_sidecars(root)
        exclusive_json(root / REBUILD_MARKER, {"schema_version": 1, "kind": "index-rebuild"})
        for path in sidecars:
            path.unlink()
        fsync_directory(root)
        os.replace(index, root / "index.sqlite")
    fsync_directory(root)
    remove_internal(root / ".intent.json")
    lookup_pending(root)
    remove_internal(root / REBUILD_MARKER)
    return {"status": "rebuilt", **counts}


def run(root, args):
    command = args.command
    if command == "rebuild":
        return rebuild(root)
    if command == "status":
        raw = sha(args.raw_sha256)
        if present(record_path(root, "deliveries", raw)):
            value = authority(root, "deliveries", raw)
            if manifest_pin(root, raw) != value["manifest_sha256"]:
                raise ValueError("delivery disagrees with its prepared manifest")
            return {"status": "delivered", **value}
        return {"status": "prepared" if present(record_path(root, "manifests", raw)) else "undelivered",
                "raw_sha256": raw}

    if present(root / REBUILD_MARKER):
        raise ValueError("derived index replacement was interrupted; run rebuild")
    index = root / "index.sqlite"
    if not present(index) and any(
        any((root / category).glob("*.json")) for category in ("plans", "receipts", "deliveries")
    ):
        raise ValueError("derived index is missing; run rebuild")
    with database(index) as db:
        replay_intent(root, db)
        if command == "register":
            plan = draft(read_json(args.draft))
            raw = plan["raw_sha256"]
            if not present(record_path(root, "plans", raw)):
                # Check cross-plan identity conflicts without modifying the index.
                db.execute("SAVEPOINT check_plan")
                try:
                    cache_plan(db, plan)
                finally:
                    db.execute("ROLLBACK TO check_plan")
                    db.execute("RELEASE check_plan")
            commit_authority(root, db, "plans", raw, plan)
            return {"status": "registered", "raw_sha256": raw}
        if command == "next":
            return next_transfer(root, db, args.raw_sha256)
        if command in {"reserve", "reserve-final"}:
            return reserve(root, db, args, final=command == "reserve-final")
        if command in {"confirm", "confirm-final"}:
            return confirm(root, db, args, final=command == "confirm-final")
        if command == "finalize":
            return prepare_manifest(root, db, args.raw_sha256, args.output)
    raise ValueError("unknown SCES command")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("register").add_argument("--draft", type=Path, required=True)
    for name in ("next", "status", "finalize", "reserve", "reserve-final", "confirm-final"):
        command = commands.add_parser(name)
        command.add_argument("--raw-sha256", required=True)
        if name == "finalize":
            command.add_argument("--output", type=Path, required=True)
        if name in {"reserve", "reserve-final"}:
            command.add_argument("--manifest-sha256" if name == "reserve-final" else "--stored-sha256", required=True)
            command.add_argument("--ciphertext-sha256", required=True)
            command.add_argument("--ciphertext-bytes", required=True, type=int)
        if name == "confirm-final":
            command.add_argument("--expected-ciphertext-sha256", required=True)
            command.add_argument("--expected-ciphertext-bytes", required=True, type=int)
            command.add_argument("--readback", type=Path, required=True)
            command.add_argument("--remote-ref", required=True)
    command = commands.add_parser("confirm")
    command.add_argument("--stored-sha256", required=True)
    command.add_argument("--readback", type=Path, required=True)
    command.add_argument("--remote-ref", required=True)
    commands.add_parser("rebuild")
    args = parser.parse_args()
    try:
        with locked_state(args.state) as root:
            result = run(root, args)
        sys.stdout.buffer.write(canonical(result))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"sces receipts: {error}\n")


if __name__ == "__main__":
    cli()

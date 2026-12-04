"""Experimental local SCES container storage. The authenticated catalog is authoritative."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import struct
import tempfile

import drive_crypto as crypto
from drive_archive import canonical, read_regular, sync_directory
from sces_receipts import exclusive_json, state_directory

BLOCK = 4 << 20
MAX_BLOCKS = 16_384
MAX_CATALOG = 12 << 20
MAX_ENVELOPE = BLOCK + (1 << 20)
RESERVE = 100 << 30
METADATA_MARGIN = 1 << 20
INDEX_BYTES_PER_MEMBER = 4 << 10
INDEX_SUFFIXES = ("journal", "wal", "shm")
MAGIC = b"SWSCST01"
TRAILER = struct.Struct(">8sQ")
HEX = re.compile(r"[a-f0-9]{64}\Z")
DOMAIN = b"SWSC experimental storage v1\0"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def context(container, raw_hash=None):
    return DOMAIN + bytes.fromhex(container) + (
        b"catalog" if raw_hash is None else b"member" + bytes.fromhex(raw_hash)
    )


def read_at(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    require(len(data) == length, "incomplete container")
    return data


def read_block(source, length):
    data = bytearray()
    while len(data) < length:
        part = source.read(length - len(data))
        if not part:
            break
        data.extend(part)
    return bytes(data)


def validate_catalog(value, payload_end):
    require(type(value) is dict and set(value) == {"version", "raw_sha256", "raw_bytes", "members"}
            and type(value["version"]) is int and value["version"] == 1
            and isinstance(value["raw_sha256"], str) and HEX.fullmatch(value["raw_sha256"])
            and type(value["raw_bytes"]) is int and 0 <= value["raw_bytes"] <= BLOCK * MAX_BLOCKS,
            "invalid experimental catalog")
    members = value["members"]
    require(type(members) is list and len(members) == (value["raw_bytes"] + BLOCK - 1) // BLOCK,
            "invalid catalog member count")
    unique, cursor = {}, 0
    for ordinal, row in enumerate(members):
        require(type(row) is list and len(row) == 5, "invalid member")
        raw_sha, wire_sha, off, length, raw_bytes = row
        require(all(isinstance(sha, str) and HEX.fullmatch(sha) for sha in (raw_sha, wire_sha))
                and all(type(n) is int for n in (off, length, raw_bytes))
                and 0 < length <= MAX_ENVELOPE and 0 <= off <= payload_end - length
                and raw_bytes == min(BLOCK, value["raw_bytes"] - ordinal * BLOCK),
                "invalid member range")
        if raw_sha in unique:
            require(row == unique[raw_sha], "inconsistent duplicate")
        else:
            require(off == cursor, "unordered or overlapping member data")
            unique[raw_sha] = row
            cursor += length
    require(cursor == payload_end, "unindexed member data")


class Storage:
    """One publisher, at most two compression workers, and immutable containers."""

    def __init__(self, root, key, *, workers=2):
        require(type(workers) is int and 1 <= workers <= 2, "use one or two workers")
        require(isinstance(key, bytes) and len(key) == 32, "expected a 32-byte fixture key")
        root = Path(root).absolute()
        if not os.path.lexists(root):
            self.check_space(root.parent, METADATA_MARGIN)
        self.root = state_directory(root, create=True)
        self.key = key
        self.workers = workers
        self.index = self.root / "index.sqlite"
        self.rebuild_marker = self.root / ".index-rebuild"

    @contextmanager
    def lock(self, *, shared=False):
        path = self.root / ".lock"
        if not os.path.lexists(path):
            self.ensure_space(METADATA_MARGIN)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            require(stat.S_ISREG(os.fstat(fd).st_mode), "invalid storage lock")
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    @staticmethod
    def check_space(path, need):
        if shutil.disk_usage(path).free < RESERVE + need:
            raise OSError("insufficient capacity above 100 GiB reserve")

    def ensure_space(self, need):
        self.check_space(self.root, need)

    @staticmethod
    def check_index_path(path):
        if os.path.lexists(path):
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid(), "invalid SQLite path")

    def sidecars(self):
        paths = [self.root / f"index.sqlite-{suffix}" for suffix in INDEX_SUFFIXES]
        return [path for path in paths if os.path.lexists(path)]

    def containers(self):
        with os.scandir(self.root) as entries:
            for entry in entries:
                if entry.name.endswith(".s1"):
                    yield Path(entry.path)

    @contextmanager
    def ready_index(self):
        # The caller holds the store lock. A legacy partial cache also fails
        # closed, even if it has no marker from this version.
        require(not os.path.lexists(self.rebuild_marker), "index transition interrupted; run reconcile")
        self.check_index_path(self.index)
        require(not self.sidecars(), "SQLite sidecars require reconcile")
        if not self.index.exists():
            require(next(self.containers(), None) is None, "index missing; run reconcile")
            yield None
            return
        # Immutable SQLite does not consult sidecars. Reject WAL header versions too.
        with read_regular(self.index) as file:
            require(2 not in file.read(20)[18:20], "SQLite WAL cache requires reconcile")
        with closing(sqlite3.connect(self.index.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            count = 0
            for path in self.containers():
                count += 1
                summary = db.execute("""
                    SELECT containers.raw_bytes, count(ordinal), min(ordinal), max(ordinal)
                    FROM containers LEFT JOIN members USING (id) WHERE id=? GROUP BY id
                    """, (path.stem,)).fetchone()
                require(summary is not None, "incomplete index; run reconcile")
                size, members, first, last = summary
                require(type(size) is int and 0 <= size <= BLOCK * MAX_BLOCKS
                        and members == (size + BLOCK - 1) // BLOCK
                        and (members == 0 or (first, last) == (0, members - 1)),
                        "incomplete index; run reconcile")
            require(db.execute("SELECT count(*) FROM containers").fetchone() == (count,),
                    "incomplete index; run reconcile")
            yield db

    def begin_index_change(self):
        self.ensure_space(METADATA_MARGIN)
        exclusive_json(self.rebuild_marker, {"schema_version": 1, "kind": "storage-index-transition"})

    def finish_index_change(self):
        self.ensure_space(METADATA_MARGIN)
        with read_regular(self.index) as file:
            os.fsync(file.fileno())
        sync_directory(self.root)
        self.rebuild_marker.unlink()
        sync_directory(self.root)

    @staticmethod
    def index_budget(path, members):
        # A transaction can journal existing pages and allocate new ones.
        existing = path.stat().st_size if path.exists() else 0
        return existing + METADATA_MARGIN + members * INDEX_BYTES_PER_MEMBER

    @staticmethod
    def put_budget(blocks, index_budget):
        return blocks * MAX_ENVELOPE + MAX_CATALOG + METADATA_MARGIN + index_budget

    def write_index(self, path, id_=None, catalog=None):
        members = len(catalog["members"]) if catalog is not None else 0
        budget = self.index_budget(path, members)
        self.ensure_space(budget)
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            require(db.execute("PRAGMA journal_mode").fetchone() == ("delete",),
                    "SQLite writer requires rollback journal")
            db.execute("PRAGMA synchronous=FULL")
            page_bytes = db.execute("PRAGMA page_size").fetchone()[0]
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            growth_pages = (METADATA_MARGIN + members * INDEX_BYTES_PER_MEMBER) // page_bytes
            db.execute(f"PRAGMA max_page_count={pages + growth_pages}")
            db.execute("BEGIN IMMEDIATE")
            self.ensure_space(budget)
            db.execute("""CREATE TABLE IF NOT EXISTS containers (
                id TEXT PRIMARY KEY, raw_sha TEXT NOT NULL, raw_bytes INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS members (
                id TEXT NOT NULL, ordinal INTEGER NOT NULL, raw_sha TEXT NOT NULL,
                wire_sha TEXT NOT NULL, offset INTEGER NOT NULL, length INTEGER NOT NULL,
                raw_bytes INTEGER NOT NULL, PRIMARY KEY (id, ordinal)) WITHOUT ROWID""")
            if catalog is not None:
                self.record(db, id_, catalog)
            self.ensure_space(budget)
            db.commit()

    def record(self, db, id_, catalog):
        db.execute("REPLACE INTO containers VALUES (?,?,?)",
                   (id_, catalog["raw_sha256"], catalog["raw_bytes"]))
        db.execute("DELETE FROM members WHERE id=?", (id_,))
        db.executemany("INSERT INTO members VALUES (?,?,?,?,?,?,?)",
                       ((id_, i, *row) for i, row in enumerate(catalog["members"])))

    def catalog(self, stream, id_):
        end = stream.seek(0, os.SEEK_END)
        require(end >= TRAILER.size, "incomplete container trailer")
        magic, length = TRAILER.unpack(read_at(stream, end - TRAILER.size, TRAILER.size))
        start = end - TRAILER.size - length
        require(magic == MAGIC and 0 < length <= MAX_CATALOG + (1 << 20) and start >= 0,
                "invalid experimental trailer")
        sealed = read_at(stream, start, length)
        data = crypto.unseal(self.key, context(id_), sealed, MAX_CATALOG)
        result = json.loads(data)
        require(canonical(result) == data, "noncanonical catalog")
        validate_catalog(result, start)
        return result

    def path(self, id_):
        require(isinstance(id_, str) and HEX.fullmatch(id_), "invalid container identifier")
        return self.root / f"{id_}.s1"

    @staticmethod
    def verify_payload(stream, catalog):
        for offset, length, wire_sha in sorted({(r[2], r[3], r[1]) for r in catalog["members"]}):
            require(digest(read_at(stream, offset, length)) == wire_sha,
                    "ciphertext SHA-256 mismatch")

    def member(self, stream, id_, row):
        raw_sha, wire_sha, offset, length, raw_bytes = row
        sealed = read_at(stream, offset, length)
        require(digest(sealed) == wire_sha, "ciphertext SHA-256 mismatch")
        raw = crypto.unseal(self.key, context(id_, raw_sha), sealed, raw_bytes)
        require(len(raw) == raw_bytes and digest(raw) == raw_sha, "raw member mismatch")
        return raw

    def write_payload(self, target, id_, source, size, index_budget):
        raw_hash = hashlib.sha256()
        rows, seen = [], {}
        remaining = size
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            while remaining:
                batch = []
                for _ in range(self.workers):
                    if not remaining:
                        break
                    length = min(BLOCK, remaining)
                    raw = read_block(source, length)
                    require(len(raw) == length, "source truncated")
                    remaining -= length
                    raw_hash.update(raw)
                    sha = digest(raw)
                    if sha not in seen:
                        seen[sha] = pool.submit(crypto.seal, self.key, context(id_, sha),
                                                raw, timeout=60)
                    batch.append((sha, length))
                for sha, length in batch:
                    row = seen[sha]
                    if not isinstance(row, list):
                        sealed = row.result()
                        require(0 < len(sealed) <= MAX_ENVELOPE, "sealed member exceeds bound")
                        self.ensure_space(len(sealed) + MAX_CATALOG + METADATA_MARGIN + index_budget)
                        row = [sha, digest(sealed), target.tell(), len(sealed), length]
                        target.write(sealed)
                        seen[sha] = row
                    rows.append(row)
        require(not source.read(1), "source exceeds declared length")
        return {"version": 1, "raw_sha256": raw_hash.hexdigest(), "raw_bytes": size, "members": rows}

    def put(self, id_, source, size, expected_sha):
        require(type(size) is int and 0 <= size <= BLOCK * MAX_BLOCKS and
                isinstance(expected_sha, str) and HEX.fullmatch(expected_sha), "invalid source pin")
        final = self.path(id_)
        with self.lock():
            blocks = (size + BLOCK - 1) // BLOCK
            self.ensure_space(METADATA_MARGIN)
            with self.ready_index():
                pass
            if final.exists():
                with read_regular(final) as stream:
                    catalog = self.catalog(stream, id_)
                    self.verify_payload(stream, catalog)
                require((catalog["raw_bytes"], catalog["raw_sha256"]) == (size, expected_sha),
                        "task identifier already represents different bytes")
                return catalog

            index_budget = self.index_budget(self.index, blocks)
            self.ensure_space(self.put_budget(blocks, index_budget))
            fd, name = tempfile.mkstemp(prefix=".container-", suffix=".part", dir=self.root)
            stage = Path(name)
            try:
                with os.fdopen(fd, "wb") as target:
                    catalog = self.write_payload(target, id_, source, size, index_budget)
                    require(catalog["raw_sha256"] == expected_sha, "source SHA-256 mismatch")
                    validate_catalog(catalog, target.tell())
                    data = canonical(catalog)
                    require(len(data) <= MAX_CATALOG, "catalog exceeds bound")
                    sealed = crypto.seal(self.key, context(id_), data, timeout=60)
                    self.ensure_space(len(sealed) + TRAILER.size + index_budget)
                    target.write(sealed)
                    target.write(TRAILER.pack(MAGIC, len(sealed)))
                    target.flush()
                    os.fchmod(target.fileno(), 0o400)
                    os.fsync(target.fileno())
                self.ensure_space(index_budget + METADATA_MARGIN)
                self.begin_index_change()
                self.ensure_space(index_budget)
                os.link(stage, final)
                stage.unlink()
                sync_directory(self.root)
                self.write_index(self.index, id_, catalog)
                self.finish_index_change()
                return catalog
            finally:
                stage.unlink(missing_ok=True)

    def read(self, id_, *, ordinal=None):
        """Yield authenticated members. Full consumers must exhaust and check the iterator."""
        with read_regular(self.path(id_)) as stream:
            catalog = self.catalog(stream, id_)
            rows = catalog["members"]
            if ordinal is not None:
                require(type(ordinal) is int and 0 <= ordinal < len(rows), "invalid ordinal")
                with self.lock(shared=True):
                    with self.ready_index() as db:
                        require(db is not None, "index missing; run reconcile")
                        cached = db.execute("SELECT raw_sha,wire_sha,offset,length,raw_bytes FROM members "
                                        "WHERE id=? AND ordinal=?", (id_, ordinal)).fetchone()
                require(cached == tuple(rows[ordinal]), "index differs from authenticated catalog")
                yield self.member(stream, id_, rows[ordinal])
                return
            full_hash = hashlib.sha256()
            for row in rows:
                raw = self.member(stream, id_, row)
                full_hash.update(raw)
                yield raw
            require(full_hash.hexdigest() == catalog["raw_sha256"], "artifact SHA-256 mismatch")

    def restore(self, id_, name):
        """Publish verified raw bytes under a new basename in the private store."""
        require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]+\.raw", name),
                "expected a new .raw basename")
        with self.lock():
            target = self.root / name
            with read_regular(self.path(id_)) as stream:
                size = self.catalog(stream, id_)["raw_bytes"]
            self.ensure_space(size + METADATA_MARGIN)
            fd, staging = tempfile.mkstemp(prefix=".restore-", suffix=".part", dir=self.root)
            stage = Path(staging)
            try:
                with os.fdopen(fd, "wb") as output:
                    for block in self.read(id_):
                        self.ensure_space(len(block) + METADATA_MARGIN)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
                self.ensure_space(METADATA_MARGIN)
                os.link(stage, target)
            finally:
                stage.unlink(missing_ok=True)
            sync_directory(self.root)
            return target

    def reconcile(self):
        """Recover index from authenticated catalogs. Leave incomplete staging out of the index."""
        with self.lock():
            self.ensure_space(METADATA_MARGIN)
            self.check_index_path(self.index)
            sidecars = self.sidecars()
            for path in sidecars:
                self.check_index_path(path)
            self.begin_index_change()
            count = 0
            self.ensure_space(METADATA_MARGIN)
            with tempfile.TemporaryDirectory(prefix=".index-", dir=self.root) as directory:
                stage = Path(directory) / "index.sqlite"
                self.write_index(stage)
                for final in self.containers():
                    id_ = final.stem
                    self.path(id_)
                    with read_regular(final) as stream:
                        catalog = self.catalog(stream, id_)
                        self.verify_payload(stream, catalog)
                    self.write_index(stage, id_, catalog)
                    count += 1
                with closing(sqlite3.connect(stage.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                    require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                            "rebuilt index failed integrity check")
                if sidecars:
                    self.ensure_space(METADATA_MARGIN)
                    quarantine = Path(tempfile.mkdtemp(prefix=".index-sidecars-", dir=self.root))
                    for sidecar in sidecars:
                        self.ensure_space(METADATA_MARGIN)
                        os.rename(sidecar, quarantine / sidecar.name)
                    sync_directory(quarantine)
                    sync_directory(self.root)
                self.ensure_space(METADATA_MARGIN)
                os.replace(stage, self.index)
                sync_directory(stage.parent)
                self.finish_index_change()
            with os.scandir(self.root) as entries:
                incomplete = sum(e.name.startswith(".container-") and e.name.endswith(".part") for e in entries)
            return {"containers": count, "incomplete": incomplete}

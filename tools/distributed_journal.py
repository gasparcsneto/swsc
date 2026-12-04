"""Owner-controlled, append-only authority for the synthetic runtime."""

from contextlib import contextmanager
import os
from pathlib import Path
import stat
import tempfile
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import distributed_protocol as protocol
from distributed_protocol import require
import evidence_index as index


GENESIS_EPOCH = 1
SQLITE_INT_MAX = (1 << 63) - 1
MAX_ANCHOR_BYTES = 4 << 10
ANCHOR_FIELDS = ("authority_id", "manifest_sha256", "seq", "epoch", "tip_sha256")
RECEIPT_FIELDS = ("seq", "epoch", "previous", "time", "command", "body", "outcome")


def verify_authority_anchor(public_key, raw, seq=None):
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ANCHOR_BYTES,
            "expected a bounded signed authority anchor")
    signed = protocol.decode(raw, "anchor", (*ANCHOR_FIELDS, "signature"))
    anchor = protocol.verify(public_key, signed)
    position = anchor["seq"]
    require(index.is_uint(position, SQLITE_INT_MAX + 1) and (seq is None or position == seq)
            and protocol.positive(anchor["epoch"], min(SQLITE_INT_MAX, position + GENESIS_EPOCH))
            and index.is_hex(anchor["authority_id"], 32) and index.is_hex(anchor["manifest_sha256"])
            and index.is_hex(anchor["tip_sha256"]), "invalid signed authority high-water")
    return signed


class Authority:
    """Keep the signed tip and the complete receipt prefix outside the cache."""

    def __init__(self, path, public_key):
        require(isinstance(public_key, Ed25519PublicKey), "expected an Ed25519 authority public key")
        self.path = index.index_path(Path(path).absolute())
        self.public_key = public_key
        self.check_parent()

    def check_parent(self):
        index.ordinary_directory(self.path.parent)
        parent = self.path.parent.lstat()
        require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077,
                "authority directory must be owner-only")

    @staticmethod
    def check_private_file(path):
        details = path.lstat()
        require(stat.S_ISREG(details.st_mode) and details.st_uid == os.geteuid()
                and not details.st_mode & 0o077, "authority must use private, owned regular files")

    @classmethod
    def create(cls, path, manifest, private_key):
        require(isinstance(private_key, Ed25519PrivateKey), "expected an Ed25519 authority signing key")
        protocol.validate_manifest(manifest)
        raw_manifest = index.canonical(manifest)
        require(len(raw_manifest) <= protocol.MAX_RECEIPT, "authority manifest exceeds its byte limit")
        manifest_sha = index.sha256(raw_manifest)
        authority = cls(path, private_key.public_key())
        genesis = protocol.sign(private_key, protocol.message(
            "anchor", authority_id=uuid4().hex, manifest_sha256=manifest_sha, seq=0,
            epoch=GENESIS_EPOCH, tip_sha256=manifest_sha,
        ))

        with tempfile.TemporaryDirectory(prefix=".swsc-authority-", dir=authority.path.parent) as directory:
            staging = Path(directory) / "journal.sqlite"
            fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
            os.close(fd)
            with index.connection(staging) as db, index.transaction(db, write=True):
                db.execute("CREATE TABLE manifest (id INTEGER PRIMARY KEY CHECK (id = 1), data BLOB NOT NULL)")
                db.execute("CREATE TABLE journal (seq INTEGER PRIMARY KEY CHECK (seq > 0), "
                           "epoch INTEGER NOT NULL CHECK (epoch > 0), data BLOB NOT NULL)")
                db.execute("CREATE INDEX journal_epoch ON journal (epoch)")
                db.execute("CREATE TABLE anchors (seq INTEGER PRIMARY KEY CHECK (seq >= 0), data BLOB NOT NULL)")
                db.execute("INSERT INTO manifest VALUES (1, ?)", (raw_manifest,))
                db.execute("INSERT INTO anchors VALUES (0, ?)", (index.canonical(genesis),))
            os.link(staging, authority.path, follow_symlinks=False)
            staging.unlink()
            index.sync_parent(authority.path)
        return authority

    @contextmanager
    def session(self, *, write=False):
        self.check_parent()
        self.check_private_file(self.path)
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = self.path.with_name(self.path.name + suffix)
            if os.path.lexists(sidecar):
                self.check_private_file(sidecar)
        with index.connection(self.path, read_only=not write) as db, index.transaction(db, write=write):
            yield db

    def read_anchor(self, db, sequence=None):
        if sequence is None:
            row = db.execute("SELECT seq, typeof(data), length(data) FROM anchors "
                             "ORDER BY seq DESC LIMIT 1").fetchone()
        else:
            row = db.execute("SELECT seq, typeof(data), length(data) FROM anchors WHERE seq = ?",
                             (sequence,)).fetchone()
        require(row is not None, "missing signed authority high-water")
        seq, data_type, size = row
        require(index.is_uint(seq, SQLITE_INT_MAX + 1) and data_type == "blob"
                and 0 < size <= MAX_ANCHOR_BYTES, "invalid signed authority anchor metadata")
        raw = db.execute("SELECT data FROM anchors WHERE seq = ?", (seq,)).fetchone()[0]
        return self.verify_anchor(raw, seq)

    def verify_anchor(self, raw, seq=None):
        return verify_authority_anchor(self.public_key, raw, seq)

    def require_extension(self, db, known, latest):
        require(known["authority_id"] == latest["authority_id"],
                "authority identity differs from the known anchor")
        require(known["manifest_sha256"] == latest["manifest_sha256"],
                "authority manifest differs from the known anchor")
        require(latest["seq"] >= known["seq"] and latest["epoch"] >= known["epoch"],
                "authority sequence or epoch regressed below the known anchor")
        require(self.read_anchor(db, known["seq"]) == known,
                "authority history does not contain the known anchor")

    def confirm_recovery_tip(self, db, known, latest):
        self.require_extension(db, known, latest)
        require(known == latest, "independent anchor does not attest the current authority tip")

    @staticmethod
    def check_epoch_budget(count, size):
        require(count <= protocol.MAX_EVENTS and size <= protocol.MAX_SNAPSHOT - protocol.MAX_RECEIPT,
                "authority generation exceeds its receipt budget")

    @classmethod
    def check_journal_metadata(cls, db, latest):
        epoch, count, total, seq = GENESIS_EPOCH, 0, 0, 0
        rows = db.execute("SELECT seq, epoch, typeof(data), length(data) FROM journal ORDER BY seq")
        for seq, (actual, stored_epoch, data_type, size) in enumerate(rows, 1):
            require(seq <= latest["seq"] and actual == seq and type(stored_epoch) is int
                    and stored_epoch in (epoch, epoch + 1) and data_type == "blob"
                    and 0 < size <= protocol.MAX_RECEIPT,
                    "invalid receipt metadata in authority journal")
            if stored_epoch != epoch:
                epoch, count, total = stored_epoch, 0, 0
            count += 1
            total += size
            cls.check_epoch_budget(count, total)
        require(seq == latest["seq"] and epoch == latest["epoch"], "authority journal differs from signed high-water")

    @staticmethod
    def check_transition(receipt, seq, epoch, tip):
        require(type(receipt["seq"]) is int and receipt["seq"] == seq
                and type(receipt["epoch"]) is int and receipt["previous"] == tip
                and index.is_uint(receipt["time"], SQLITE_INT_MAX + 1)
                and isinstance(receipt["command"], str) and type(receipt["body"]) is dict,
                "broken authority receipt chain")
        if receipt["command"] == "rotate":
            require(receipt["epoch"] == epoch + 1 and not receipt["body"] and receipt["outcome"] == "Rotated",
                    "invalid authority generation boundary")
        else:
            require(receipt["epoch"] == epoch, "receipt is outside its authority generation")

    def read(self, db):
        latest = self.read_anchor(db)
        rows = db.execute("SELECT id, typeof(data), length(data) FROM manifest LIMIT 2").fetchall()
        require(len(rows) == 1 and rows[0][0] == 1 and rows[0][1] == "blob"
                and 0 < rows[0][2] <= protocol.MAX_RECEIPT, "invalid authority manifest metadata")
        raw_manifest = db.execute("SELECT data FROM manifest WHERE id = 1").fetchone()[0]
        manifest = protocol.decode(raw_manifest, "manifest", ("plan_sha256", "tasks", "policy"))
        protocol.validate_manifest(manifest)
        manifest_sha = index.sha256(raw_manifest)
        genesis = latest if latest["seq"] == 0 else self.read_anchor(db, 0)
        require(genesis["epoch"] == GENESIS_EPOCH and genesis["tip_sha256"] == manifest_sha
                and genesis["manifest_sha256"] == latest["manifest_sha256"] == manifest_sha
                and genesis["authority_id"] == latest["authority_id"], "authority genesis differs")

        anchors = db.execute("SELECT seq, typeof(data), length(data) FROM anchors ORDER BY seq")
        count = 0
        for count, (seq, data_type, size) in enumerate(anchors, 1):
            require(seq == count - 1 and data_type == "blob" and 0 < size <= MAX_ANCHOR_BYTES,
                    "invalid metadata in retained authority anchors")
        require(count == latest["seq"] + 1, "retained authority anchors differ from signed high-water")

        self.check_journal_metadata(db, latest)
        entries, tip, epoch = [], manifest_sha, GENESIS_EPOCH
        records = db.execute("SELECT j.epoch, j.data, a.data FROM journal j "
                             "JOIN anchors a ON j.seq = a.seq ORDER BY j.seq")
        for seq, (stored_epoch, raw, signed) in enumerate(records, 1):
            receipt = protocol.decode(raw, "receipt", RECEIPT_FIELDS)
            require(receipt["epoch"] == stored_epoch, "authority receipt epoch differs from its storage metadata")
            self.check_transition(receipt, seq, epoch, tip)
            epoch, tip = receipt["epoch"], index.sha256(raw)
            anchor = latest if seq == latest["seq"] else self.verify_anchor(signed, seq)
            require(anchor["authority_id"] == latest["authority_id"]
                    and anchor["manifest_sha256"] == manifest_sha and anchor["epoch"] == epoch
                    and anchor["tip_sha256"] == tip, "authority receipt chain differs from signed high-water")
            entries.append(raw)
        require(latest["tip_sha256"] == tip and latest["epoch"] == epoch,
                "authority receipt chain differs from signed high-water")
        return manifest, entries, latest

    def append(self, db, receipt, anchor, private_key):
        """Commit the next receipt using the anchor read within this write transaction."""
        require(db.in_transaction, "authority append requires a transaction")
        current = self.read_anchor(db)
        require(anchor == current, "stale authority anchor")
        seq, epoch, tip = current["seq"] + 1, current["epoch"], current["tip_sha256"]
        require(seq <= SQLITE_INT_MAX, "authority sequence exceeds SQLite integer limit")
        protocol.validate_message(receipt, "receipt", RECEIPT_FIELDS)
        self.check_transition(receipt, seq, epoch, tip)
        raw = index.canonical(receipt)
        require(0 < len(raw) <= protocol.MAX_RECEIPT, "authority receipt exceeds its byte limit")
        count, size = db.execute("SELECT count(*), coalesce(sum(length(data)), 0) FROM journal "
                                 "WHERE epoch = ?", (receipt["epoch"],)).fetchone()
        self.check_epoch_budget(count + 1, size + len(raw))
        signed = protocol.sign(private_key, protocol.message(
            "anchor", authority_id=current["authority_id"], manifest_sha256=current["manifest_sha256"],
            seq=seq, epoch=receipt["epoch"], tip_sha256=index.sha256(raw),
        ))
        protocol.verify(self.public_key, signed)
        db.execute("INSERT INTO journal VALUES (?, ?, ?)", (seq, receipt["epoch"], raw))
        db.execute("INSERT INTO anchors VALUES (?, ?)", (seq, index.canonical(signed)))
        return signed

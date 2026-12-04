"""Independently held, append-only high-water for the synthetic runtime."""

from contextlib import contextmanager
import os
from pathlib import Path
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from distributed_journal import Authority, SQLITE_INT_MAX
from distributed_protocol import require
import distributed_witness as witness_protocol
import evidence_index as index


MAX_STATE_BYTES = witness_protocol.MAX_MESSAGE


class TrustWitness:
    """Attest only a producer tip already recorded by the independent witness."""

    def __init__(self, path, witness_id, private_key, producer_key):
        require(index.is_hex(witness_id, 32), "expected a pinned witness identity")
        require(isinstance(private_key, Ed25519PrivateKey) and isinstance(producer_key, Ed25519PublicKey),
                "expected an Ed25519 witness signing key and pinned producer public key")
        self.public_key = private_key.public_key()
        require(self.public_key.public_bytes_raw() != producer_key.public_bytes_raw(),
                "witness and producer Ed25519 keys must be distinct")
        self.path = index.index_path(Path(path).absolute())
        self.witness_id = witness_id
        self.private_key = private_key
        self.producer_key = producer_key
        self._check_directory()

    def _check_directory(self):
        parent = index.ordinary_directory(self.path.parent).lstat()
        require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o077,
                "trust witness directory must be owner-only")

    @contextmanager
    def _session(self, *, write=False):
        self._check_directory()
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = self.path.with_name(self.path.name + suffix)
            if os.path.lexists(sidecar):
                index.check_database(sidecar)
        with index.connection(self.path, read_only=not write) as db, index.transaction(db, write=write):
            yield db

    def _producer(self, authority_path):
        producer = Authority(authority_path, self.producer_key)
        require(not self.path.is_relative_to(producer.path.parent)
                and not producer.path.is_relative_to(self.path.parent),
                "trust witness and producer must use separate private directories")
        require(not self.path.exists() or not producer.path.exists() or not self.path.samefile(producer.path),
                "trust witness and producer cannot use the same database")
        return producer

    @classmethod
    def create(cls, path, witness_id, private_key, producer_key, authority_path, *, observed_anchor):
        """Pin the independently observed producer tip for a new witness."""
        witness = cls(path, witness_id, private_key, producer_key)
        producer = witness._producer(authority_path)
        known = producer.verify_anchor(observed_anchor)
        with producer.session() as db:
            _, _, tip = producer.read(db)
            producer.confirm_recovery_tip(db, known, tip)
            state = witness_protocol.state(private_key, witness_id, producer_key, tip, None)
            witness._install(state)
        return witness, state

    def _install(self, state):
        with tempfile.TemporaryDirectory(prefix=".swsc-witness-", dir=self.path.parent) as scratch:
            staging = Path(scratch) / "witness.sqlite"
            fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
            os.close(fd)
            with index.connection(staging) as db, index.transaction(db, write=True):
                db.execute("CREATE TABLE states (position INTEGER PRIMARY KEY CHECK (position > 0), "
                           "producer_seq INTEGER NOT NULL UNIQUE CHECK (producer_seq >= 0), data BLOB NOT NULL)")
                self._append(db, 1, state)
            os.link(staging, self.path, follow_symlinks=False)
            staging.unlink()
            index.sync_parent(self.path)

    @staticmethod
    def _append(db, position, state):
        raw = index.canonical(state)
        require(0 < len(raw) <= MAX_STATE_BYTES and index.is_uint(position, SQLITE_INT_MAX + 1),
                "trust witness state exceeds its storage bound")
        db.execute("INSERT INTO states VALUES (?, ?, ?)", (position, state["anchor"]["seq"], raw))

    def _read_current(self, db, known_state_sha256):
        require(index.is_hex(known_state_sha256), "expected the independently known witness state SHA-256")
        row = db.execute("SELECT position, CASE WHEN typeof(data) = 'blob' "
                         "AND length(data) BETWEEN 1 AND ? THEN data END "
                         "FROM states ORDER BY position DESC LIMIT 1", (MAX_STATE_BYTES,)).fetchone()
        require(row is not None and row[1] is not None, "missing or invalid current trust witness state")
        position, raw_tip = row
        require(index.is_uint(position, SQLITE_INT_MAX + 1) and position > 0
                and index.sha256(raw_tip) == known_state_sha256,
                "trust witness state differs from the independently known SHA-256")

        prior_anchor, prior_sha, signed, seen = None, None, None, 0
        history = db.execute("SELECT position, producer_seq, CASE WHEN typeof(data) = 'blob' "
                             "AND length(data) BETWEEN 1 AND ? THEN data END "
                             "FROM states ORDER BY position", (MAX_STATE_BYTES,))
        for seen, (actual, sequence, raw) in enumerate(history, 1):
            require(actual == seen and raw is not None, "invalid retained trust witness history")
            signed = witness_protocol.read_message(raw)
            state = witness_protocol.verify_state(self.public_key, self.witness_id, self.producer_key, signed)
            anchor = state["anchor"]
            require(anchor["seq"] == sequence and state["previous"] == prior_sha,
                    "broken trust witness state chain")
            if prior_anchor is not None:
                require(anchor["authority_id"] == prior_anchor["authority_id"]
                        and anchor["manifest_sha256"] == prior_anchor["manifest_sha256"]
                        and anchor["seq"] > prior_anchor["seq"] and anchor["epoch"] >= prior_anchor["epoch"],
                        "trust witness history changed authority or regressed")
            prior_anchor, prior_sha = anchor, index.sha256(raw)
        require(seen == position and prior_sha == known_state_sha256,
                "retained trust witness history differs from the known state")
        return signed, position

    def current(self, known_state_sha256):
        with self._session() as db:
            signed, _ = self._read_current(db, known_state_sha256)
        return signed

    def observe(self, authority_path, *, observed_anchor, known_state_sha256):
        """Advance only from the exact externally retained witness state."""
        producer = self._producer(authority_path)
        observed = producer.verify_anchor(observed_anchor)
        with producer.session() as source, self._session(write=True) as db:
            current, position = self._read_current(db, known_state_sha256)
            _, _, tip = producer.read(source)
            producer.confirm_recovery_tip(source, observed, tip)
            producer.require_extension(source, current["anchor"], tip)
            if current["anchor"] == tip:
                return current
            signed = witness_protocol.state(
                self.private_key, self.witness_id, self.producer_key, tip, known_state_sha256,
            )
            self._append(db, position + 1, signed)
            return signed

    def confirm(self, challenge, *, known_state_sha256):
        """Sign a challenge for the exact externally retained witness state."""
        witness_protocol.validate_challenge(challenge)
        require(challenge["witness_id"] == self.witness_id
                and challenge["state_sha256"] == known_state_sha256,
                "challenge is not pinned to the current trust witness state")
        with self._session() as db:
            current, _ = self._read_current(db, known_state_sha256)
            return witness_protocol.confirmation(self.private_key, challenge, current)

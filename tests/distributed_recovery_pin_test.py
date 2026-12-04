"""Defensive tests for recovery with an independently retained signed high-water."""

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import distributed_protocol as protocol
from distributed_runtime import Coordinator
from evidence_index import canonical, json_obj


TASK = {"id": "fixture", "seed": 7, "steps": 64, "weight": 40,
        "capability": "synthetic", "staging_bytes": 16}
INTERRUPT_RECOVERY = """
import os, sys
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
sys.path.insert(0, sys.argv[1])
from distributed_runtime import Coordinator

original = Coordinator._update_cache
def stop_after_writes(db, active, anchor):
    original(db, active, anchor)
    os._exit(73)

Coordinator._update_cache = staticmethod(stop_after_writes)
path, authority, checkpoint, witness = map(Path, sys.argv[2:6])
key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(sys.argv[6]))
Coordinator.recover(path, checkpoint.read_bytes(), authority=authority, public_key=key,
                    known_anchor=witness.read_bytes())
"""


def manifest(lease_seconds=10):
    tasks = [TASK.copy()]
    return protocol.message("manifest", plan_sha256=protocol.plan_digest(tasks), tasks=tasks,
                            policy={"lease_seconds": lease_seconds, "max_attempts": 3, "max_in_flight": 4})


def read_cached_anchor(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        encoded, = db.execute("SELECT data FROM anchor").fetchone()
    return encoded


class DistributedRecoveryPinTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        authority_dir = self.root / "authority"
        cache_dir = self.root / "cache"
        authority_dir.mkdir(mode=0o700)
        cache_dir.mkdir(mode=0o700)
        self.authority = authority_dir / "current.sqlite"
        self.cache = cache_dir / "current.sqlite"
        self.private_key = Ed25519PrivateKey.generate()
        self.key = self.private_key.public_key()
        self.manifest = manifest()
        self.coordinator = Coordinator.create(self.cache, self.manifest,
                                              authority=self.authority, private_key=self.private_key)
        self.genesis = self.coordinator.checkpoint()
        self.genesis_pin = canonical(self.coordinator.status()["anchor"])

    def clone(self, source, name):
        target = source.with_name(name + ".sqlite")
        shutil.copyfile(source, target)
        target.chmod(0o600)
        return target

    def recover(self, raw, known_anchor, *, path=None, authority=None, writable=False):
        return Coordinator.recover(path or self.cache, raw, authority=authority or self.authority,
                                   public_key=self.key, known_anchor=known_anchor,
                                   private_key=self.private_key if writable else None)

    def export(self, known_anchor, authority=None):
        return Coordinator.authority_checkpoint(authority or self.authority, self.key,
                                                known_anchor=known_anchor)

    def branch_at_genesis(self, name):
        authority = self.clone(self.authority, name)
        cache = self.cache.with_name(name + ".sqlite")
        return self.recover(self.genesis, self.genesis_pin, path=cache, authority=authority, writable=True)

    @staticmethod
    def register(coordinator, name, now=1):
        return coordinator.submit(now, "register", worker={
            "id": name, "capabilities": ["synthetic"], "slots": 1, "speed": 1, "staging_bytes": 64,
        })

    def finish_fixture(self):
        self.register(self.coordinator, "alpha")
        signed, = self.coordinator.submit(2, "dispatch")["outcome"]
        grant = protocol.validate_assignment(signed, self.manifest, self.key)
        request = {"task": grant["task"], "lease": grant["lease"]}
        self.coordinator.submit(3, "start", **request)
        value = protocol.expected_progress(TASK, TASK["steps"])
        artifact = protocol.result_identity(grant["task"], value)
        self.coordinator.submit(4, "complete", **request, value=value, artifact=artifact, sces=None)
        self.coordinator.submit(5, "verify", task=grant["task"], artifact=artifact)
        status = self.coordinator.status()
        self.assertEqual(status["anchor"]["seq"], 5)
        self.assertEqual(status["deliveries"], {grant["task"]: artifact})
        return status

    def assert_intact(self, before):
        self.assertEqual(self.coordinator.status(), before)
        self.assertEqual(read_cached_anchor(self.cache), canonical(before["anchor"]))

    def test_old_signed_authority_cannot_rewind_verified_delivery_or_reuse_positions(self):
        old = self.clone(self.authority, "old")
        verified = self.finish_fixture()
        current_pin = canonical(verified["anchor"])
        with self.assertRaises(ValueError):
            self.recover(self.genesis, current_pin)
        with self.assertRaises(ValueError):
            self.export(current_pin, old)
        self.assertEqual(self.export(self.genesis_pin, old), self.genesis)
        with self.assertRaises(ValueError):
            self.recover(self.genesis, current_pin, authority=old)
        # Even a stale but genuinely retained witness cannot override the newer cache.
        with self.assertRaises(ValueError):
            self.recover(self.genesis, self.genesis_pin, authority=old, writable=True)
        stale_writer = Coordinator(self.cache, authority=old, public_key=self.key, private_key=self.private_key)
        with self.assertRaisesRegex(ValueError, "cache differs from the latest external anchor"):
            self.register(stale_writer, "unrecorded")
        self.assertEqual(self.export(self.genesis_pin, old), self.genesis)
        self.assert_intact(verified)
        advanced = self.coordinator.submit(6, "pause", paused=True)
        self.assertEqual(advanced["seq"], 6)
        self.assertEqual(advanced["previous"], verified["anchor"]["tip_sha256"])
        self.assertEqual(self.coordinator.status()["deliveries"], verified["deliveries"])
        with closing(sqlite3.connect(self.authority.as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT seq FROM journal ORDER BY seq").fetchall(),
                             [(position,) for position in range(1, 7)])

    def test_different_authority_with_same_key_and_manifest_cannot_rebind_cache(self):
        verified = self.finish_fixture()
        other = Coordinator.create(self.cache.with_name("other.sqlite"), self.manifest,
                                   authority=self.authority.with_name("other.sqlite"), private_key=self.private_key)
        other_status = other.status()
        self.assertNotEqual(verified["anchor"]["authority_id"], other_status["anchor"]["authority_id"])
        self.assertEqual(verified["anchor"]["manifest_sha256"], other_status["anchor"]["manifest_sha256"])
        with self.assertRaisesRegex(ValueError, "authority identity differs"):
            self.recover(other.checkpoint(), canonical(other_status["anchor"]), authority=other.authority.path)
        self.assert_intact(verified)

    def test_different_manifest_with_same_plan_and_authority_is_rejected(self):
        verified = self.finish_fixture()
        other_manifest = manifest(lease_seconds=11)
        self.assertEqual(self.manifest["plan_sha256"], other_manifest["plan_sha256"])
        label = verified["anchor"]["authority_id"]
        with patch("distributed_journal.uuid4", return_value=SimpleNamespace(hex=label)):
            other = Coordinator.create(self.cache.with_name("other.sqlite"), other_manifest,
                                       authority=self.authority.with_name("other.sqlite"), private_key=self.private_key)
        for position in range(1, 6):
            self.register(other, f"worker-{position}", now=position)
        new_anchor = other.status()["anchor"]
        self.assertEqual(new_anchor["authority_id"], label)
        self.assertEqual(new_anchor["seq"], verified["anchor"]["seq"])
        self.assertNotEqual(new_anchor["manifest_sha256"], verified["anchor"]["manifest_sha256"])
        with self.assertRaisesRegex(ValueError, "manifest differs"):
            self.recover(other.checkpoint(), canonical(new_anchor), authority=other.authority.path)
        self.assert_intact(verified)

    def test_signed_same_sequence_fork_cannot_replace_observed_cache(self):
        other = self.branch_at_genesis("fork")
        self.register(self.coordinator, "alpha")
        self.register(other, "beta")
        current, fork = self.coordinator.status(), other.status()["anchor"]
        for field in ("authority_id", "manifest_sha256", "seq", "epoch"):
            self.assertEqual(current["anchor"][field], fork[field])
        self.assertNotEqual(current["anchor"]["tip_sha256"], fork["tip_sha256"])
        with self.assertRaisesRegex(ValueError, "history does not contain"):
            self.recover(other.checkpoint(), canonical(fork), authority=other.authority.path)
        self.assert_intact(current)

    def test_higher_sequence_cannot_regress_observed_epoch(self):
        other = self.branch_at_genesis("earlier-epoch")
        self.register(self.coordinator, "alpha")
        self.coordinator.submit(2, "rotate")
        self.register(other, "alpha")
        self.register(other, "beta", now=2)
        self.register(other, "gamma", now=3)
        current, wrong = self.coordinator.status(), other.status()["anchor"]
        self.assertGreater(wrong["seq"], current["anchor"]["seq"])
        self.assertLess(wrong["epoch"], current["anchor"]["epoch"])
        with self.assertRaisesRegex(ValueError, "sequence or epoch regressed"):
            self.recover(other.checkpoint(), canonical(wrong), authority=other.authority.path)
        self.assert_intact(current)

    def test_legitimate_forward_recovery_carries_verified_delivery_across_epoch(self):
        stale = self.clone(self.cache, "stale")
        verified = self.finish_fixture()
        self.coordinator.submit(6, "rotate")
        current = self.coordinator.status()
        known = canonical(current["anchor"])
        self.assertGreater(current["anchor"]["epoch"], verified["anchor"]["epoch"])
        self.assertEqual(read_cached_anchor(stale), self.genesis_pin)
        restored = self.recover(self.export(known), known, path=stale)
        self.assertEqual(restored.status(), current)
        self.assertEqual(restored.status()["deliveries"], verified["deliveries"])

    def test_missing_cache_requires_independent_current_witness(self):
        current = self.finish_fixture()
        known = canonical(current["anchor"])
        fresh = self.cache.with_name("fresh.sqlite")
        raw = self.export(known)
        with self.assertRaises(ValueError):
            self.recover(raw, self.genesis_pin, path=fresh)
        self.assertFalse(fresh.exists())
        self.assertEqual(self.recover(raw, known, path=fresh).status(), current)

    def test_corrupt_cache_is_preserved_and_recovery_uses_a_fresh_path(self):
        current = self.finish_fixture()
        known = canonical(current["anchor"])
        corrupt = self.cache.with_name("damaged.sqlite")
        corrupt.write_bytes(b"synthetic unreadable cache")
        corrupt.chmod(0o600)
        raw = self.export(known)
        with self.assertRaisesRegex(ValueError, "unreadable|new database"):
            self.recover(raw, known, path=corrupt)
        self.assertEqual(corrupt.read_bytes(), b"synthetic unreadable cache")
        fresh = self.cache.with_name("fresh.sqlite")
        self.assertEqual(self.recover(raw, known, path=fresh).status(), current)

    def test_no_independent_witness_cannot_export_or_recover(self):
        verified = self.finish_fixture()
        raw = self.coordinator.checkpoint()
        fresh = self.cache.with_name("fresh.sqlite")
        with self.assertRaises(ValueError):
            self.export(None)
        with self.assertRaises(ValueError):
            self.export(self.genesis_pin)
        with self.assertRaises(ValueError):
            self.recover(raw, None, path=fresh)
        self.assertFalse(fresh.exists())
        with self.assertRaises(ValueError):
            self.recover(raw, None)
        self.assert_intact(verified)

    def test_process_interruption_rolls_back_cache_replacement(self):
        stale = self.clone(self.cache, "stale")
        known_file, checkpoint_file = self.root / "witness.json", self.root / "checkpoint.json"
        verified = self.finish_fixture()
        known = canonical(verified["anchor"])
        known_file.write_bytes(known)
        checkpoint_file.write_bytes(self.export(known))
        outcome = subprocess.run(
            [sys.executable, "-B", "-c", INTERRUPT_RECOVERY, TOOLS, stale, self.authority,
             checkpoint_file, known_file, self.key.public_bytes_raw().hex()], capture_output=True, timeout=15,
        )
        self.assertEqual(outcome.returncode, 73, outcome.stderr.decode())
        # Opening writable permits SQLite to roll back a possibly hot journal.
        with closing(sqlite3.connect(stale)) as db:
            encoded, = db.execute("SELECT data FROM anchor").fetchone()
        self.assertEqual(encoded, self.genesis_pin)
        self.assertEqual(json_obj(encoded)["seq"], 0)
        self.assert_intact(verified)
        restored = self.recover(checkpoint_file.read_bytes(), known, path=stale)
        self.assertEqual(restored.status(), verified)

"""Defensive recovery tests with an independent disposable witness."""

from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import distributed_protocol as protocol
from distributed_runtime import Coordinator
import distributed_witness as witness_protocol
from distributed_witness import RecoverySession
from distributed_witness_store import TrustWitness
from evidence_index import canonical, json_obj, sha256


WITNESS_ID = "3" * 32
TASK = {"id": "fixture", "seed": 7, "steps": 64, "weight": 40,
        "capability": "synthetic", "staging_bytes": 16}


def state_hash(state):
    return sha256(canonical(state))


def cached_anchor(path):
    with closing(sqlite3.connect(path)) as db:
        anchor, = db.execute("SELECT data FROM anchor").fetchone()
    return anchor


class TrustWitnessRecoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for name in ("producer", "cache", "witness"):
            (self.root / name).mkdir(mode=0o700)
        self.cache = self.root / "cache" / "current.sqlite"
        self.authority = self.root / "producer" / "current.sqlite"
        self.witness_path = self.root / "witness" / "tip.sqlite"
        self.producer_key = Ed25519PrivateKey.generate()
        self.producer_public_key = self.producer_key.public_key()
        self.witness_key = Ed25519PrivateKey.generate()
        self.witness_public_key = self.witness_key.public_key()
        self.fingerprint = sha256(self.witness_public_key.public_bytes_raw())
        tasks = [TASK.copy()]
        self.manifest = protocol.message("manifest", plan_sha256=protocol.plan_digest(tasks), tasks=tasks,
                                         policy={"lease_seconds": 10, "max_attempts": 3, "max_in_flight": 4})
        self.producer = Coordinator.create(self.cache, self.manifest, authority=self.authority,
                                           private_key=self.producer_key)
        self.genesis = self.producer.status()
        self.witness, self.initial_state = TrustWitness.create(
            self.witness_path, WITNESS_ID, self.witness_key, self.producer_public_key, self.authority,
            observed_anchor=canonical(self.genesis["anchor"]),
        )
        self.state = self.initial_state

    @staticmethod
    def register(producer, name, now=1):
        return producer.submit(now, "register", worker={
            "id": name, "capabilities": ["synthetic"], "slots": 1, "speed": 1, "staging_bytes": 64,
        })

    def finish_fixture(self):
        self.register(self.producer, "alpha")
        signed, = self.producer.submit(2, "dispatch")["outcome"]
        grant = protocol.validate_assignment(signed, self.manifest, self.producer_public_key)
        lease = {"task": grant["task"], "lease": grant["lease"]}
        self.producer.submit(3, "start", **lease)
        value = protocol.expected_progress(TASK, TASK["steps"])
        artifact = protocol.result_identity(grant["task"], value)
        self.producer.submit(4, "complete", **lease, artifact=artifact, value=value, sces=None)
        self.producer.submit(5, "verify", task=grant["task"], artifact=artifact)
        current = self.producer.status()
        self.assertEqual(current["anchor"]["seq"], 5)
        self.assertEqual(current["deliveries"], {grant["task"]: artifact})
        return self.observe(current)

    def observe(self, status):
        self.state = self.witness.observe(self.authority, observed_anchor=canonical(status["anchor"]),
                                          known_state_sha256=state_hash(self.state))
        return status

    def session(self, state=None, *, witness_id=WITNESS_ID, key=None, fingerprint=None):
        return RecoverySession.create(witness_id, key or self.witness_public_key,
                                      public_key_sha256=fingerprint or self.fingerprint,
                                      state_sha256=state_hash(self.state if state is None else state))

    def confirm(self, session, state=None):
        return self.witness.confirm(session.challenge,
                                    known_state_sha256=state_hash(self.state if state is None else state))

    def candidate(self, authority=None):
        return Coordinator.candidate_checkpoint(authority or self.authority, self.producer_public_key)

    def recover(self, fresh, session, reply, *, authority=None, raw=None, writable=False):
        source = authority or self.authority
        return Coordinator.recover(fresh, self.candidate(source) if raw is None else raw,
                                   authority=source, public_key=self.producer_public_key,
                                   witness=session, confirmation=reply,
                                   private_key=self.producer_key if writable else None)

    @staticmethod
    def clone(source, name):
        backup = source.with_name(name + ".sqlite")
        shutil.copyfile(source, backup)
        backup.chmod(0o600)
        return backup

    def fork_at_genesis(self, name):
        authority = self.clone(self.authority, name)
        cache = self.clone(self.cache, name)
        return Coordinator(cache, authority=authority, public_key=self.producer_public_key,
                           private_key=self.producer_key)

    def assert_current_intact(self, current):
        self.assertEqual(self.producer.status(), current)
        self.assertEqual(cached_anchor(self.cache), canonical(current["anchor"]))

    def test_copying_stale_signed_producer_anchor_to_sibling_is_no_witness(self):
        old = self.clone(self.authority, "old")
        old_checkpoint = self.candidate(old)
        producer_anchor = self.authority.with_name("old-anchor.json")
        producer_anchor.write_bytes(canonical(self.genesis["anchor"]))
        sibling_anchor = self.witness_path.with_name("copied-producer-anchor.json")
        shutil.copyfile(producer_anchor, sibling_anchor)
        self.assertEqual(producer_anchor.read_bytes(), sibling_anchor.read_bytes())
        current = self.finish_fixture()
        for name, reply in (("copied", json_obj(sibling_anchor.read_bytes())), ("missing", None)):
            with self.subTest(name=name):
                fresh = self.cache.with_name(f"{name}.sqlite")
                with self.assertRaises((TypeError, ValueError)):
                    self.recover(fresh, self.session(), reply, authority=old, raw=old_checkpoint)
                self.assertFalse(fresh.exists())
        self.assert_current_intact(current)

    def test_valid_confirmation_signed_by_producer_key_is_rejected(self):
        current = self.finish_fixture()
        fresh = self.cache.with_name("fresh.sqlite")
        session = self.session()
        valid = self.confirm(session)
        unsigned = {key: val for key, val in valid.items() if key != "signature"}
        for asserted in (witness_protocol.sign(self.producer_key, unsigned),
                         protocol.sign(self.witness_key, unsigned)):
            with self.assertRaisesRegex(ValueError, "Trust Witness signature"):
                self.recover(fresh, session, asserted)
        self.assertFalse(fresh.exists())
        self.assert_current_intact(current)

    def test_wrong_witness_fingerprint_id_and_producer_key_are_rejected(self):
        outsider = Ed25519PrivateKey.generate().public_key()
        with self.assertRaises(ValueError):
            self.session(key=outsider)
        with self.assertRaises(ValueError):
            self.confirm(self.session(witness_id="4" * 32))

        target = self.witness_path.with_name("producer-as-witness.sqlite")
        with self.assertRaises(ValueError):
            TrustWitness.create(target, WITNESS_ID, self.producer_key, self.producer_public_key,
                                self.authority, observed_anchor=canonical(self.genesis["anchor"]))
        self.assertFalse(target.exists())

    def test_old_nonce_and_replayed_confirmation_do_not_install_a_second_cache(self):
        current = self.finish_fixture()
        original = self.session()
        original_reply = self.confirm(original)
        first = self.cache.with_name("already-recovered.sqlite")
        self.assertEqual(self.recover(first, original, original_reply).status(), current)

        second = self.cache.with_name("never-recovered.sqlite")
        with self.assertRaises(ValueError):
            self.recover(second, original, original_reply)
        self.assertFalse(second.exists())
        fresh = self.session()
        self.assertNotEqual(fresh.challenge, original.challenge)
        with self.assertRaises(ValueError):
            self.recover(second, fresh, original_reply)
        self.assertFalse(second.exists())
        incorrect = {key: val for key, val in self.confirm(fresh).items() if key != "signature"}
        incorrect["nonce"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "does not match this recovery challenge"):
            self.recover(second, fresh, witness_protocol.sign(self.witness_key, incorrect))
        self.assertFalse(second.exists())

    def test_rolled_back_witness_and_old_signed_reply_under_wrong_state_pin(self):
        old_authority = self.clone(self.authority, "old")
        old_witness = self.clone(self.witness_path, "old")
        current = self.finish_fixture()
        latest_hash = state_hash(self.state)
        self.assertNotEqual(latest_hash, state_hash(self.initial_state))
        shutil.copyfile(old_witness, self.witness_path)

        configured = self.session()
        with self.assertRaises(ValueError):
            self.witness.confirm(configured.challenge, known_state_sha256=latest_hash)

        # Model a separately pinned old test session. It has the same witness
        # key but its signed reply is tied to the old state, not the new pin.
        stale = self.session(self.initial_state)
        old_reply = self.confirm(stale, self.initial_state)
        fresh = self.cache.with_name("fresh.sqlite")
        with self.assertRaises(ValueError):
            self.recover(fresh, configured, old_reply, authority=old_authority)
        self.assertFalse(fresh.exists())
        # Receipt freshness alone would still accept a nonce-bound obsolete state.
        challenge = configured.challenge
        stale_state_reply = witness_protocol.sign(self.witness_key, witness_protocol.message(
            "confirmation", nonce=challenge["nonce"], challenge_sha256=state_hash(challenge),
            state=self.initial_state))
        with self.assertRaisesRegex(ValueError, "independently retained latest witness state"):
            self.recover(fresh, configured, stale_state_reply, authority=old_authority)
        self.assertFalse(fresh.exists())
        self.assert_current_intact(current)

    def test_witness_refuses_same_height_fork(self):
        fork = self.fork_at_genesis("fork")
        self.register(self.producer, "alpha")
        self.register(fork, "beta")
        current = self.observe(self.producer.status())
        wrong = fork.status()["anchor"]
        for field in ("authority_id", "manifest_sha256", "seq", "epoch"):
            self.assertEqual(current["anchor"][field], wrong[field])
        self.assertNotEqual(current["anchor"]["tip_sha256"], wrong["tip_sha256"])
        with self.assertRaises(ValueError):
            self.witness.observe(fork.authority.path, observed_anchor=canonical(wrong),
                                 known_state_sha256=state_hash(self.state))
        session = self.session()
        reply = self.confirm(session)
        fresh = self.cache.with_name("fresh.sqlite")
        with self.assertRaises(ValueError):
            self.recover(fresh, session, reply, authority=fork.authority.path)
        self.assertFalse(fresh.exists())

    def test_witness_refuses_epoch_regression_even_at_higher_sequence(self):
        fork = self.fork_at_genesis("old-epoch")
        self.register(self.producer, "alpha")
        self.producer.submit(2, "rotate")
        current = self.observe(self.producer.status())
        for now, name in enumerate(("alpha", "beta", "gamma"), 1):
            self.register(fork, name, now)
        wrong = fork.status()["anchor"]
        self.assertGreater(wrong["seq"], current["anchor"]["seq"])
        self.assertLess(wrong["epoch"], current["anchor"]["epoch"])
        with self.assertRaises(ValueError):
            self.witness.observe(fork.authority.path, observed_anchor=canonical(wrong),
                                 known_state_sha256=state_hash(self.state))
        recovered = self.cache.with_name("fresh.sqlite")
        session = self.session()
        with self.assertRaises(ValueError):
            self.recover(recovered, session, self.confirm(session), authority=fork.authority.path)
        self.assertFalse(recovered.exists())

    def test_fresh_confirmation_recovers_missing_cache(self):
        current = self.finish_fixture()
        fresh = self.cache.with_name("fresh.sqlite")
        self.assertFalse(fresh.exists())
        session = self.session()
        recovered = self.recover(fresh, session, self.confirm(session))
        self.assertEqual(recovered.status(), current)
        self.assertEqual(cached_anchor(fresh), canonical(current["anchor"]))

    def test_corrupt_cache_preserved_until_recovering_into_fresh_path(self):
        current = self.finish_fixture()
        broken = self.cache.with_name("broken.sqlite")
        broken.write_bytes(b"deliberately unreadable synthetic cache")
        broken.chmod(0o600)
        session = self.session()
        with self.assertRaisesRegex(ValueError, "unreadable|new database"):
            self.recover(broken, session, self.confirm(session))
        self.assertEqual(broken.read_bytes(), b"deliberately unreadable synthetic cache")
        self.assert_current_intact(current)
        fresh = self.cache.with_name("fresh.sqlite")
        replacement = self.session()
        self.assertEqual(self.recover(fresh, replacement, self.confirm(replacement)).status(), current)

    def test_recovery_forward_across_epoch_preserves_verified_delivery(self):
        stale = self.clone(self.cache, "stale")
        verified = self.finish_fixture()
        self.producer.submit(6, "rotate")
        current = self.observe(self.producer.status())
        self.assertGreater(current["anchor"]["epoch"], verified["anchor"]["epoch"])
        session = self.session()
        restored = self.recover(stale, session, self.confirm(session))
        self.assertEqual(restored.status(), current)
        self.assertEqual(restored.status()["deliveries"], verified["deliveries"])

    def test_unavailable_witness_and_interruption_before_confirmation(self):
        current = self.finish_fixture()
        session = self.session()
        fresh = self.cache.with_name("fresh.sqlite")
        offline = self.witness_path.with_name("offline.sqlite")
        self.witness_path.rename(offline)
        with self.assertRaises(OSError):
            self.confirm(session)
        with self.assertRaisesRegex(ValueError, "Trust Witness confirmation"):
            self.recover(fresh, session, None)
        self.assertFalse(fresh.exists())
        offline.rename(self.witness_path)
        with patch.object(witness_protocol, "confirmation", side_effect=OSError("synthetic interruption")):
            with self.assertRaisesRegex(OSError, "synthetic interruption"):
                self.confirm(session)
        self.assertEqual(self.witness.current(state_hash(self.state)), self.state)
        self.assertEqual(self.recover(fresh, session, self.confirm(session)).status(), current)

    def test_expired_confirmation_is_rejected(self):
        self.finish_fixture()
        session = self.session()
        reply = self.confirm(session)
        fresh = self.cache.with_name("fresh.sqlite")
        expired_at = session.challenge["issued_at"] + witness_protocol.CHALLENGE_LIFETIME
        with patch.object(witness_protocol.time, "time", return_value=expired_at):
            with self.assertRaisesRegex(ValueError, "challenge expired"):
                self.recover(fresh, session, reply)
        self.assertFalse(fresh.exists())

    def test_pending_challenge_cannot_be_consumed_twice_across_cli_sessions(self):
        current = self.finish_fixture()
        directory = self.root / "recoverer"
        directory.mkdir(mode=0o700)
        pending = directory / "pending.json"
        options = {"public_key_sha256": self.fingerprint, "state_sha256": state_hash(self.state)}
        original = RecoverySession.create(WITNESS_ID, self.witness_public_key, pending=pending, **options)
        replay = RecoverySession.load(pending, WITNESS_ID, self.witness_public_key, **options)
        reply = self.confirm(original)
        first = self.cache.with_name("first.sqlite")
        self.assertEqual(self.recover(first, original, reply).status(), current)
        second = self.cache.with_name("second.sqlite")
        with self.assertRaisesRegex(ValueError, "already consumed"):
            self.recover(second, replay, reply)
        self.assertFalse(second.exists())

    def test_failed_witness_state_commit_preserves_previous_tip(self):
        self.register(self.producer, "alpha")
        current = self.producer.status()
        previous = state_hash(self.state)
        original = self.witness._append

        def stop_before_commit(*args):
            original(*args)
            raise OSError("synthetic interruption before witness commit")

        with patch.object(self.witness, "_append", side_effect=stop_before_commit):
            with self.assertRaisesRegex(OSError, "interruption before witness commit"):
                self.observe(current)
        self.assertEqual(self.witness.current(previous), self.initial_state)
        self.observe(current)
        self.assertNotEqual(state_hash(self.state), previous)
        with self.assertRaisesRegex(ValueError, "independently known SHA-256"):
            self.witness.current(previous)

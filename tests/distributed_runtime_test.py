"""Bounded regression tests for the synthetic runtime and its portable journal."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import distributed_protocol as protocol
from distributed_edge import MIN_RESERVE
from distributed_journal import Authority
from distributed_recovery_pin_test import fixture_confirmation
from distributed_runtime import Collector, Coordinator, discover_worker, Worker
from evidence_index import canonical, json_obj


FREE_STAGING = 200 << 30
WORKER_SCRIPT = """
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0, sys.argv[1])
from distributed_runtime import Worker
from evidence_index import canonical

grant = json.loads(Path(sys.argv[2]).read_bytes())
manifest = json.loads(Path(sys.argv[3]).read_bytes())
public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(sys.argv[4]))
with patch('shutil.disk_usage', return_value=SimpleNamespace(free=int(sys.argv[6]))):
    worker = Worker(grant, manifest, public_key, workspace=Path(sys.argv[5]))
    worker.advance(65_536)
    sys.stdout.buffer.write(canonical(worker.completed()))
"""


def task(name, weight=40, staging=16, capability="synthetic"):
    return {"id": name, "seed": 7, "steps": 64, "weight": weight, "capability": capability,
            "staging_bytes": staging}


def manifest(tasks, *, leases=10, attempts=3, window=4):
    return protocol.message("manifest", plan_sha256=protocol.plan_digest(tasks), tasks=tasks,
                            policy={"lease_seconds": leases, "max_attempts": attempts,
                                    "max_in_flight": window})


class DistributedRuntimeTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        cache = self.root / "cache"
        authority = self.root / "authority"
        self.worker_workspace = self.root / "worker"
        for directory in (cache, authority, self.worker_workspace):
            directory.mkdir(mode=0o700)
        self.path = cache / "coordinator.sqlite"
        self.authority = authority / "current.sqlite"
        self.key = Ed25519PrivateKey.generate()
        self.public_key = self.key.public_key()
        self.disk = self.enterContext(patch("shutil.disk_usage", return_value=SimpleNamespace(free=FREE_STAGING)))

    def coordinator(self, tasks, **policy):
        self.manifest = manifest(tasks, **policy)
        return Coordinator.create(self.path, self.manifest, authority=self.authority, private_key=self.key)

    def reopen(self, *, write=True):
        return Coordinator(self.path, authority=self.authority, public_key=self.public_key,
                           private_key=self.key if write else None)

    def attest(self, observed_anchor):
        return fixture_confirmation(self.root, self.public_key, self.authority, observed_anchor)

    def recover(self, raw, proof, *, path=None):
        session, confirmation = proof
        return Coordinator.recover(self.path if path is None else path, raw, authority=self.authority,
                                   public_key=self.public_key, witness=session, confirmation=confirmation,
                                   private_key=self.key)

    def candidate(self):
        return Coordinator.candidate_checkpoint(self.authority, self.public_key)

    def assignment(self, signed):
        return protocol.validate_assignment(signed, self.manifest, self.public_key)

    def worker(self, signed):
        return Worker(signed, self.manifest, self.public_key, workspace=self.worker_workspace)

    def execute(self, signed):
        worker = self.worker(signed)
        worker.advance(65_536)
        return worker.completed()

    def lease(self, signed):
        grant = self.assignment(signed)
        return {"task": grant["task"], "lease": grant["lease"]}

    def assert_replay(self, receipt, response, state):
        self.assertEqual(response["outcome"], "Replay")
        self.assertEqual(response["historical_seq"], receipt["seq"])
        self.assertEqual(response["current_state"], state)
        self.assertIs(response["deliverable"], False)

    def register(self, coordinator, name, *, slots=1, speed=1, staging=64, now=1):
        return coordinator.submit(now, "register", worker={
            "id": name, "capabilities": ["synthetic"], "slots": slots, "speed": speed,
            "staging_bytes": staging,
        })

    def start(self, coordinator, grant, now):
        return coordinator.submit(now, "start", **self.lease(grant))

    def test_weight_capacity_and_two_separate_worker_processes(self):
        coordinator = self.coordinator([task("heavy", 160, staging=40), task("light"),
                                        task("does-not-fit", 200, staging=128),
                                        task("unavailable", 300, capability="special")])
        self.register(coordinator, "slow", speed=1)
        self.register(coordinator, "fast", speed=3)
        grants = coordinator.submit(2, "dispatch")["outcome"]
        assignments = [self.assignment(grant) for grant in grants]
        self.assertEqual([(row["spec"]["id"], row["worker"]) for row in assignments],
                         [("heavy", "fast"), ("light", "slow")])
        self.assertEqual(coordinator.submit(2, "dispatch")["outcome"], [])
        for grant in grants:
            self.start(coordinator, grant, 2)
        plan_path = self.root / "manifest.json"
        plan_path.write_bytes(canonical(self.manifest))
        processes = []
        try:
            for grant, fields in zip(grants, assignments, strict=True):
                assignment = self.root / (fields["worker"] + ".json")
                assignment.write_bytes(canonical(grant))
                workspace = self.worker_workspace / fields["worker"]
                workspace.mkdir(mode=0o700)
                processes.append(subprocess.Popen(
                    [sys.executable, "-B", "-c", WORKER_SCRIPT, TOOLS, assignment, plan_path,
                     self.public_key.public_bytes_raw().hex(), workspace, str(FREE_STAGING)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ))
            self.assertEqual(len({worker.pid for worker in processes}), 2)
            results = []
            for worker in processes:
                output, error = worker.communicate(timeout=15)
                self.assertEqual(worker.returncode, 0, error.decode())
                result = json_obj(output)
                self.assertEqual(canonical(result), output)
                results.append(result)
                coordinator.submit(3, "complete", **result)
        finally:
            for worker in processes:
                if worker.poll() is None:
                    worker.kill()
                worker.wait(timeout=5)
                worker.stdout.close()
                worker.stderr.close()
        self.assertEqual(coordinator.status()["deliveries"], {})
        collector = Collector(coordinator)
        for result in results:
            collector.verify(4, result["task"], result["artifact"])
        self.assertEqual(len(coordinator.status()["deliveries"]), 2)

    def test_concurrent_dispatch_does_not_issue_duplicate_grants(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha", slots=2)
        with ThreadPoolExecutor(max_workers=2) as contenders:
            events = [contenders.submit(self.reopen().submit, 2, "dispatch") for _ in range(2)]
            self.assertEqual(sorted(len(event.result()["outcome"]) for event in events), [0, 1])

    def test_completed_work_applies_backpressure_until_verified(self):
        coordinator = self.coordinator([task("first", 60), task("second")], window=1)
        self.register(coordinator, "alpha", slots=2)
        first, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, first, 2)
        result = self.execute(first)
        receipt = coordinator.submit(3, "complete", **result)
        self.assertEqual(receipt["outcome"], "Completed")
        self.assert_replay(receipt, coordinator.submit(4, "complete", **result), "Completed")
        self.assertEqual(coordinator.submit(4, "dispatch")["outcome"], [])
        collector = Collector(coordinator)
        verified = collector.verify(5, result["task"], result["artifact"])
        self.assert_replay(verified, collector.verify(6, result["task"], result["artifact"]), "Verified")
        self.assertEqual(len(coordinator.status()["deliveries"]), 1)
        second, = coordinator.submit(6, "dispatch")["outcome"]
        self.assertEqual(self.assignment(second)["spec"]["id"], "second")

    def test_completed_work_holds_only_the_origin_workers_staging(self):
        coordinator = self.coordinator([task("first", 90), task("second", 60), task("third", 30)])
        self.register(coordinator, "alpha", staging=16)
        first, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, first, 2)
        result = self.execute(first)
        coordinator.submit(3, "complete", **result)
        waiting = coordinator.submit(3, "dispatch")
        self.assertEqual(waiting["outcome"], [])
        self.assertIs(waiting["changed"], False)
        self.register(coordinator, "beta", staging=16, now=4)
        second, = coordinator.submit(4, "dispatch")["outcome"]
        self.assertEqual(self.assignment(second)["worker"], "beta")
        Collector(coordinator).verify(5, result["task"], result["artifact"])
        third, = coordinator.submit(5, "dispatch")["outcome"]
        fields = self.assignment(third)
        self.assertEqual((fields["spec"]["id"], fields["worker"]), ("third", "alpha"))

    def test_expired_worker_is_fenced_and_checkpoint_resumes_elsewhere(self):
        coordinator = self.coordinator([task("recover")])
        self.register(coordinator, "alpha", speed=2)
        self.register(coordinator, "beta")
        initial, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, initial, 3)
        prefix = self.worker(initial).advance(13)
        first = coordinator.submit(4, "checkpoint", **self.lease(initial), **prefix, release=False)
        self.assertEqual(first["outcome"], "Checkpointed")
        replay = coordinator.submit(13, "checkpoint", **self.lease(initial), **prefix, release=False)
        self.assert_replay(first, replay, "Checkpointed")
        self.assertIs(replay["lease_active"], True)
        with self.assertRaisesRegex(ValueError, "fenced"):
            coordinator.submit(14, "checkpoint", **self.lease(initial), offset=0, value=0, release=False)
        replay = coordinator.submit(14, "checkpoint", **self.lease(initial), **prefix, release=False)
        self.assert_replay(first, replay, "Checkpointed")
        self.assertIs(replay["lease_active"], False)
        replacement, = self.reopen().submit(14, "dispatch")["outcome"]
        fields = self.assignment(replacement)
        self.assertEqual((fields["worker"], fields["attempt"], fields["resume"]), ("beta", 2, prefix))
        self.assertEqual(coordinator.submit(15, "complete", **self.execute(initial))["outcome"], "Stale")
        self.assertEqual(coordinator.status()["deliveries"], {})
        self.start(coordinator, replacement, 15)
        result = self.execute(replacement)
        coordinator.submit(16, "complete", **result)
        self.assertEqual(Collector(coordinator).verify(17, result["task"], result["artifact"])["outcome"],
                         "Verified")

    def test_paused_release_and_attempt_ceiling(self):
        coordinator = self.coordinator([task("recover")], attempts=2)
        self.register(coordinator, "alpha")
        initial, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, initial, 2)
        coordinator.submit(2, "pause", paused=True)
        prefix = self.worker(initial).advance(3)
        coordinator.submit(3, "checkpoint", **self.lease(initial), **prefix, release=True)
        self.assertEqual(coordinator.submit(3, "dispatch")["outcome"], [])
        coordinator.submit(4, "pause", paused=False)
        retry, = coordinator.submit(4, "dispatch")["outcome"]
        self.start(coordinator, retry, 4)
        failed = coordinator.submit(4, "fail", **self.lease(retry), retry=True, reason="interrupted")
        self.assertEqual(failed["outcome"], "Failed")
        self.assertEqual(coordinator.submit(5, "dispatch")["outcome"], [])

    def test_mismatch_quarantines_and_retains_both_result_identities(self):
        coordinator = self.coordinator([task("divergent")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        result = self.execute(grant)
        accepted = coordinator.submit(3, "complete", **result)
        verified = Collector(coordinator).verify(4, result["task"], result["artifact"])
        wrong = result["value"] + 1
        alternative = protocol.result_identity(result["task"], wrong)
        tampered_claim = {**result, "value": wrong}
        before = coordinator.checkpoint()
        with self.assertRaisesRegex(ValueError, "pin"):
            coordinator.submit(5, "complete", **tampered_claim)
        self.assertEqual(coordinator.checkpoint(), before)
        repeat = coordinator.submit(5, "complete", **{**tampered_claim, "artifact": alternative})
        self.assertEqual(repeat["outcome"], "Quarantined")
        status = coordinator.status()
        self.assertEqual(status["deliveries"], {})
        self.assertEqual(set(status["tasks"][result["task"]]["observed_sha256"]),
                         {result["artifact"]["sha256"], alternative["sha256"]})
        self.assertEqual(coordinator.submit(5, "rotate")["outcome"], "Rotated")
        before_replay = coordinator.checkpoint()
        self.assert_replay(accepted, coordinator.submit(6, "complete", **result), "Quarantined")
        self.assert_replay(verified, Collector(coordinator).verify(6, result["task"], result["artifact"]),
                           "Quarantined")
        self.assertEqual(coordinator.checkpoint(), before_replay)
        self.assertEqual(self.reopen(write=False).status()["deliveries"], {})

    def test_collector_rejects_consistent_hash_of_wrong_result(self):
        coordinator = self.coordinator([task("wrong")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        active_lease = self.lease(grant)
        artifact = protocol.result_identity(active_lease["task"], 1)
        coordinator.submit(3, "complete", **active_lease, value=1, artifact=artifact, sces=None)
        decision = Collector(coordinator).verify(4, active_lease["task"], artifact)
        self.assertEqual(decision["outcome"], "Quarantined")
        self.assertEqual(coordinator.status()["deliveries"], {})

    def test_portable_checkpoint_rebuilds_without_original_sqlite(self):
        coordinator = self.coordinator([task("recover")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        coordinator.submit(3, "checkpoint", **self.lease(grant), **self.worker(grant).advance(9), release=True)
        state = coordinator.status()
        confirm = self.attest(canonical(state["anchor"]))
        snapshot = coordinator.checkpoint()
        self.assertEqual(self.candidate(), snapshot)
        self.path.unlink()
        new_path = self.path.with_name("restored.sqlite")
        with self.assertRaises(ValueError):
            self.recover(snapshot[:-2] + b"xx", confirm(), path=new_path)
        tampered = json_obj(snapshot)
        tampered["active"][0]["outcome"] = "Forged"
        with self.assertRaisesRegex(ValueError, "candidate authority tip"):
            self.recover(canonical(tampered), confirm(), path=new_path)
        self.assertFalse(new_path.exists())
        restored = self.recover(snapshot, confirm(), path=new_path)
        self.assertEqual(restored.checkpoint(), snapshot)
        self.assertEqual(restored.status(), state)
        retry, = restored.submit(4, "dispatch")["outcome"]
        self.assertEqual(self.assignment(retry)["resume"]["offset"], 9)
        latest = self.attest(canonical(restored.status()["anchor"]))
        with self.assertRaisesRegex(ValueError, "anchor|authority"):
            self.recover(snapshot, latest())
        with self.assertRaisesRegex(ValueError, "anchor|authority"):
            self.recover(self.candidate(), confirm())
        self.assertFalse(self.path.exists())

    def test_interrupted_process_rolls_back_sqlite_transaction(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha")
        original = coordinator.checkpoint()
        interrupted = subprocess.run(
            [sys.executable, "-B", "-c",
             "import os,sqlite3,sys; db=sqlite3.connect(sys.argv[1]);"
             "db.execute('BEGIN IMMEDIATE'); db.execute('DELETE FROM journal'); os._exit(19)",
             str(self.path)], timeout=10, check=False,
        )
        self.assertEqual(interrupted.returncode, 19)
        self.assertEqual(self.reopen(write=False).checkpoint(), original)
        self.assertEqual(len(self.reopen().submit(2, "dispatch")["outcome"]), 1)

    def test_local_index_refuses_wrong_sequences_and_oversize_records(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha")
        confirm = self.attest(canonical(coordinator.status()["anchor"]))
        snapshot = coordinator.checkpoint()
        corruptions = (
            ("UPDATE journal SET seq=2", ()),
            ("UPDATE journal SET data=zeroblob(?)", (protocol.MAX_RECEIPT + 1,)),
            ("DELETE FROM journal", ()),
        )
        for statement, parameters in corruptions:
            with self.subTest(statement=statement):
                with closing(sqlite3.connect(self.path)) as database, database:
                    database.execute(statement, parameters)
                with self.assertRaises((ValueError, sqlite3.DatabaseError)):
                    self.reopen(write=False).status()
                self.assertEqual(self.candidate(), snapshot)
                self.assertEqual(self.recover(snapshot, confirm()).checkpoint(), snapshot)

    def test_latest_authority_detects_rollback_and_truncated_cache(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha")
        before, rollback_cache = coordinator.checkpoint(), self.path.read_bytes()
        rollback_authority = self.authority.read_bytes()
        coordinator.submit(2, "dispatch")
        expected = coordinator.status()
        confirm = self.attest(canonical(expected["anchor"]))
        latest = coordinator.checkpoint()
        latest_authority = self.authority.read_bytes()
        self.path.write_bytes(rollback_cache)

        # Both databases can be rolled back to a mutually consistent, signed older tip.
        # The newer retained witness must reject the otherwise valid old candidate.
        self.authority.write_bytes(rollback_authority)
        try:
            self.assertEqual(self.candidate(), before)
            rejected = self.path.with_name("rolled-back.sqlite")
            with self.assertRaisesRegex(ValueError, "regressed|anchor|witness"):
                self.recover(before, confirm(), path=rejected)
            self.assertFalse(rejected.exists())
            self.assertEqual(self.path.read_bytes(), rollback_cache)
        finally:
            self.authority.write_bytes(latest_authority)

        with self.assertRaisesRegex(ValueError, "cache.*external|recover"):
            self.reopen().submit(3, "tick")
        with self.assertRaisesRegex(ValueError, "candidate authority tip"):
            self.recover(before, confirm())
        recovered = self.recover(self.candidate(), confirm())
        self.assertEqual(recovered.checkpoint(), latest)
        self.assertEqual(recovered.status(), expected)

        truncated = rollback_cache[:72]
        self.path.write_bytes(truncated)
        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            self.reopen().submit(3, "tick")
        new_path = self.path.with_name("replacement.sqlite")
        with self.assertRaisesRegex(ValueError, "candidate authority tip"):
            self.recover(before, confirm(), path=new_path)
        self.assertFalse(new_path.exists())
        with self.assertRaisesRegex(ValueError, "new database|new cache"):
            self.recover(latest, confirm())
        restored = self.recover(latest, confirm(), path=new_path)
        self.assertEqual(restored.status(), expected)
        self.assertEqual(restored.checkpoint(), latest)
        self.assertEqual(self.path.read_bytes(), truncated)

    def test_authority_commit_survives_interrupted_cache_during_rotation(self):
        coordinator = self.coordinator([task("single")])
        registered = self.register(coordinator, "alpha")
        before = coordinator.checkpoint()
        expected = coordinator.status()
        with closing(sqlite3.connect(self.path)) as database, database:
            database.execute("""CREATE TRIGGER interrupt_rotation BEFORE INSERT ON journal
                                BEGIN SELECT RAISE(ABORT, 'fixture interruption after authority commit'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture interruption"):
            coordinator.submit(2, "rotate")
        # Simulate a witness that observed the intact authority commit before recovery.
        # In operation the recovery input cannot supply its own trusted anchor.
        external = Authority(self.authority, self.public_key)
        with external.session() as database:
            anchor = external.read_anchor(database)
        verified = protocol.verify(self.public_key, anchor)
        self.assertEqual(verified["authority_id"], expected["anchor"]["authority_id"])
        self.assertEqual(verified["epoch"], expected["anchor"]["epoch"] + 1)
        self.assertEqual(verified["seq"], registered["seq"] + 1)
        confirm = self.attest(canonical(anchor))
        latest = self.candidate()
        self.assertNotEqual(latest, before)
        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            self.reopen(write=False).checkpoint()
        with self.assertRaisesRegex(ValueError, "candidate authority tip"):
            self.recover(before, confirm())
        restored = self.recover(latest, confirm(), path=self.path.with_name("after-rotation.sqlite"))
        self.assertEqual(restored.checkpoint(), latest)
        self.assertEqual(restored.status(), {**expected, "anchor": anchor, "active_receipts": 1})
        self.assertIs(restored.submit(3, "rotate")["changed"], False)
        self.assertEqual(restored.checkpoint(), latest)
        granted = restored.submit(3, "dispatch")
        self.assertEqual(granted["seq"], anchor["seq"] + 1)
        self.assertEqual(self.assignment(granted["outcome"][0])["attempt"], 1)

    def test_rotated_authority_authenticates_the_retained_receipt_archive(self):
        coordinator = self.coordinator([task("single")])
        old = self.register(coordinator, "alpha")
        rotation = coordinator.submit(2, "rotate")
        snapshot = json_obj(coordinator.checkpoint())
        self.assertEqual(snapshot["active"], [rotation])
        self.assertEqual(protocol.verify(self.public_key, snapshot["anchor"])["seq"], rotation["seq"])
        other = Ed25519PrivateKey.generate().public_key()
        with self.assertRaisesRegex(ValueError, "signature"):
            Coordinator.candidate_checkpoint(self.authority, other)

        with closing(sqlite3.connect(self.authority)) as database, database:
            archived, = database.execute("SELECT data FROM journal WHERE seq=?", (old["seq"],)).fetchone()
            self.assertEqual(json_obj(archived), old)
            rewritten = canonical({**old, "outcome": "Rewritten"})
            database.execute("UPDATE journal SET data=? WHERE seq=?", (rewritten, old["seq"]))
        with self.assertRaisesRegex(ValueError, "authority receipt chain|high-water"):
            self.candidate()
        with self.assertRaisesRegex(ValueError, "authority receipt chain|high-water"):
            self.reopen(write=False).status()

    def test_cache_cannot_operate_without_the_external_authority(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha")
        confirm = self.attest(canonical(coordinator.status()["anchor"]))
        snapshot, cache = coordinator.checkpoint(), self.path.read_bytes()
        unavailable = self.authority.with_name("held-authority.sqlite")
        self.authority.rename(unavailable)
        try:
            for operation in (coordinator.status, coordinator.checkpoint,
                              lambda: coordinator.submit(2, "dispatch"), lambda: self.recover(snapshot, confirm())):
                with self.subTest(operation=operation):
                    with self.assertRaises(FileNotFoundError):
                        operation()
            self.assertEqual(self.path.read_bytes(), cache)
        finally:
            unavailable.rename(self.authority)
        self.assertEqual(coordinator.checkpoint(), snapshot)

    def test_empty_dispatch_and_polling_do_not_consume_journal_capacity(self):
        with patch.object(protocol, "MAX_EVENTS", 5):
            coordinator = self.coordinator([task("single")])
            before = coordinator.checkpoint()
            for now in range(1, 15):
                dispatch = coordinator.submit(now, "dispatch")
                tick = coordinator.submit(now, "tick")
                self.assertIs(dispatch["changed"], False)
                self.assertEqual(dispatch["outcome"], [])
                self.assertIs(tick["changed"], False)
            self.assertEqual(coordinator.checkpoint(), before)
            registered = self.register(coordinator, "alpha", now=15)
            available = coordinator.checkpoint()
            with patch.object(protocol, "MAX_EVENTS", 4):
                with self.assertRaisesRegex(ValueError, "budget|capacity|limit|reserve"):
                    coordinator.submit(16, "dispatch")
            self.assertEqual(coordinator.checkpoint(), available)
            granted = coordinator.submit(16, "dispatch")
            self.assertEqual(granted["seq"], registered["seq"] + 1)
            self.assertEqual(len(granted["outcome"]), 1)

    def test_near_full_journal_keeps_the_lease_drain_budget(self):
        with patch.object(protocol, "MAX_EVENTS", 6):
            coordinator = self.coordinator([task("single")])
            self.register(coordinator, "alpha")
            self.register(coordinator, "beta")
            grant, = coordinator.submit(2, "dispatch")["outcome"]
            assigned = coordinator.checkpoint()
            self.assertIs(coordinator.submit(2, "dispatch")["changed"], False)
            with self.assertRaisesRegex(ValueError, "budget|capacity|limit|reserve"):
                self.register(coordinator, "gamma", now=2)
            self.assertEqual(coordinator.checkpoint(), assigned)
            self.start(coordinator, grant, 3)
            active = coordinator.checkpoint()
            prefix = self.worker(grant).advance(3)
            with self.assertRaisesRegex(ValueError, "budget|capacity|limit|reserve"):
                coordinator.submit(3, "checkpoint", **self.lease(grant), **prefix, release=False)
            self.assertEqual(coordinator.checkpoint(), active)
            result = self.execute(grant)
            completed = coordinator.submit(4, "complete", **result)
            verified = Collector(coordinator).verify(5, result["task"], result["artifact"])
            self.assertEqual(verified["seq"], completed["seq"] + 1)
            self.assertEqual(coordinator.status()["deliveries"], {result["task"]: result["artifact"]})
            self.assertIs(coordinator.submit(6, "tick")["changed"], False)
            rotated = coordinator.submit(6, "rotate")
            self.assertEqual(rotated["seq"], verified["seq"] + 1)
            self.assertEqual(coordinator.status()["active_receipts"], 1)

    def test_near_full_journal_drains_two_tasks_in_one_assignment(self):
        with patch.object(protocol, "MAX_EVENTS", 8):
            coordinator = self.coordinator([task("first", 60), task("second")], window=2)
            self.register(coordinator, "alpha", slots=2)
            first, second = coordinator.submit(2, "dispatch")["outcome"]
            with self.assertRaisesRegex(ValueError, "budget|capacity|limit|reserve"):
                self.register(coordinator, "beta", now=2)
            for grant in (first, second):
                self.start(coordinator, grant, 3)
            results = [self.execute(grant) for grant in (first, second)]
            for now, result in enumerate(results, 4):
                coordinator.submit(now, "complete", **result)
            collector = Collector(coordinator)
            for now, result in enumerate(results, 6):
                self.assertEqual(collector.verify(now, result["task"], result["artifact"])["outcome"], "Verified")
            status = coordinator.status()
            self.assertEqual(status["active_receipts"], 8)
            self.assertEqual(status["deliveries"], {result["task"]: result["artifact"] for result in results})

    def test_worker_rechecks_space_before_each_batch(self):
        coordinator = self.coordinator([task("bounded", staging=16)])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        worker = self.worker(grant)
        first = worker.advance(1)
        self.disk.return_value = SimpleNamespace(free=MIN_RESERVE + 15)
        with self.assertRaisesRegex((ValueError, OSError), "staging|reserve|space"):
            worker.advance(1)
        self.assertEqual((worker.offset, worker.value), (first["offset"], first["value"]))
        self.disk.return_value = SimpleNamespace(free=MIN_RESERVE)
        with self.assertRaisesRegex((ValueError, OSError), "staging|reserve|space"):
            discover_worker("insufficient", self.worker_workspace)
        self.disk.return_value = SimpleNamespace(free=MIN_RESERVE + 16)
        self.assertEqual(discover_worker("sufficient", self.worker_workspace)["staging_bytes"], 16)
        self.assertEqual(worker.advance(1)["offset"], 2)

    def test_invalid_manifest_versions_pins_and_assignment(self):
        initial = manifest([task("single")])
        modified = deepcopy(initial)
        modified["tasks"][0]["seed"] += 1
        with self.assertRaisesRegex(ValueError, "plan SHA"):
            Coordinator.create(self.path, modified, authority=self.authority, private_key=self.key)
        with self.assertRaisesRegex(ValueError, "scope"):
            Coordinator.create(self.path, {**initial, "schema_version": True}, authority=self.authority,
                               private_key=self.key)
        coordinator = self.coordinator([task("single")])
        profile = discover_worker("alpha", self.worker_workspace, slots=2)
        coordinator.submit(1, "register", worker=profile)
        with self.assertRaisesRegex(ValueError, "clock"):
            coordinator.submit(0, "tick")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        with self.assertRaisesRegex(ValueError, "signature"):
            self.worker({**grant, "attempt": 2})
        other = Ed25519PrivateKey.generate().public_key()
        with self.assertRaisesRegex(ValueError, "signature"):
            Worker(grant, self.manifest, other, workspace=self.worker_workspace)
        other_manifest = manifest([task("single")], attempts=4)
        with self.assertRaisesRegex(ValueError, "manifest"):
            Worker(grant, other_manifest, self.public_key, workspace=self.worker_workspace)
        with self.assertRaisesRegex(ValueError, "prefix"):
            self.worker(protocol.sign(self.key, {**self.assignment(grant), "resume": {"offset": 1, "value": 0}}))
        coordinator.submit(12, "tick")
        with self.assertRaisesRegex(ValueError, "unused"):
            coordinator.submit(12, "complete", **self.execute(grant))


if __name__ == "__main__":
    unittest.main()

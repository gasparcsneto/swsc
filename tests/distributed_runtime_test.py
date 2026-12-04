"""Bounded regression tests for the synthetic runtime and its portable journal."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "benchmarks/distributed/runtime_cli.py"
sys.path.insert(0, str(ROOT / "tools"))
import distributed_protocol as protocol
from distributed_runtime import Collector, Coordinator, discover_worker, Worker
from evidence_index import canonical, json_obj, sha256


def task(name, weight=40, staging=16, capability="synthetic"):
    return {"id": name, "seed": 7, "steps": 64, "weight": weight, "capability": capability,
            "staging_bytes": staging}


def manifest(tasks, *, leases=10, attempts=3, window=4):
    return protocol.message("manifest", plan_sha256=protocol.plan_digest(tasks), tasks=tasks,
                            policy={"lease_seconds": leases, "max_attempts": attempts,
                                    "max_in_flight": window})


def execute(grant):
    worker = Worker(grant)
    worker.advance(65_536)
    return worker.completed()


def lease(grant):
    return {"task": grant["task"], "lease": grant["lease"]}


class DistributedRuntimeTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.path = self.root / "coordinator.sqlite"

    def coordinator(self, tasks, **policy):
        return Coordinator.create(self.path, manifest(tasks, **policy))

    def register(self, coordinator, name, *, slots=1, speed=1, staging=64, now=1):
        return coordinator.submit(now, "register", worker={
            "id": name, "capabilities": ["synthetic"], "slots": slots, "speed": speed,
            "staging_bytes": staging,
        })

    def start(self, coordinator, grant, now):
        coordinator.submit(now, "start", **lease(grant))

    def test_weight_capacity_and_two_separate_worker_processes(self):
        coordinator = self.coordinator([task("heavy", 160, staging=40), task("light"),
                                        task("does-not-fit", 200, staging=128),
                                        task("unavailable", 300, capability="special")])
        self.register(coordinator, "slow", speed=1)
        self.register(coordinator, "fast", speed=3)
        grants = coordinator.submit(2, "dispatch")["outcome"]
        self.assertEqual([(row["spec"]["id"], row["worker"]) for row in grants],
                         [("heavy", "fast"), ("light", "slow")])
        self.assertEqual(coordinator.submit(2, "dispatch")["outcome"], [])
        for grant in grants:
            self.start(coordinator, grant, 2)
        processes = []
        try:
            for grant in grants:
                assignment = self.root / (grant["worker"] + ".json")
                assignment.write_bytes(canonical(grant))
                processes.append(subprocess.Popen([sys.executable, "-B", CLI, "work", assignment],
                                                  stdout=subprocess.PIPE))
            self.assertEqual(len({worker.pid for worker in processes}), 2)
            results = []
            for worker in processes:
                output, _ = worker.communicate(timeout=15)
                self.assertEqual(worker.returncode, 0)
                request = protocol.decode(output, "request", ("command", "body"))
                self.assertEqual(request["command"], "complete")
                results.append(request["body"])
                coordinator.submit(3, "complete", **request["body"])
        finally:
            for worker in processes:
                if worker.poll() is None:
                    worker.kill()
                worker.wait(timeout=5)
                worker.stdout.close()
        self.assertEqual(coordinator.status()["deliveries"], {})
        collector = Collector(coordinator)
        for result in results:
            collector.verify(4, result["task"], result["artifact"])
        self.assertEqual(len(coordinator.status()["deliveries"]), 2)

    def test_concurrent_dispatch_does_not_issue_duplicate_grants(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha", slots=2)
        with ThreadPoolExecutor(max_workers=2) as contenders:
            events = [contenders.submit(Coordinator(self.path).submit, 2, "dispatch") for _ in range(2)]
            self.assertEqual(sorted(len(event.result()["outcome"]) for event in events), [0, 1])

    def test_completed_work_applies_backpressure_until_verified(self):
        coordinator = self.coordinator([task("first", 60), task("second")], window=1)
        self.register(coordinator, "alpha", slots=2)
        first, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, first, 2)
        result = execute(first)
        receipt = coordinator.submit(3, "complete", **result)
        self.assertEqual(receipt["outcome"], "Completed")
        self.assertEqual(coordinator.submit(4, "complete", **result), receipt)
        self.assertEqual(coordinator.submit(4, "dispatch")["outcome"], [])
        collector = Collector(coordinator)
        verified = collector.verify(5, result["task"], result["artifact"])
        self.assertEqual(collector.verify(6, result["task"], result["artifact"]), verified)
        self.assertEqual(len(coordinator.status()["deliveries"]), 1)
        second, = coordinator.submit(6, "dispatch")["outcome"]
        self.assertEqual(second["spec"]["id"], "second")

    def test_expired_worker_is_fenced_and_checkpoint_resumes_elsewhere(self):
        coordinator = self.coordinator([task("recover")])
        self.register(coordinator, "alpha", speed=2)
        self.register(coordinator, "beta")
        initial, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, initial, 3)
        prefix = Worker(initial).advance(13)
        first = coordinator.submit(4, "checkpoint", **lease(initial), **prefix, release=False)
        self.assertEqual(first["outcome"], "Checkpointed")
        self.assertEqual(coordinator.submit(13, "checkpoint", **lease(initial), **prefix, release=False),
                         first)
        with self.assertRaisesRegex(ValueError, "fenced"):
            coordinator.submit(14, "checkpoint", **lease(initial), offset=0, value=0, release=False)
        replacement, = Coordinator(self.path).submit(14, "dispatch")["outcome"]
        self.assertEqual((replacement["worker"], replacement["attempt"], replacement["resume"]),
                         ("beta", 2, prefix))
        self.assertEqual(coordinator.submit(15, "complete", **execute(initial))["outcome"], "Stale")
        self.assertEqual(coordinator.status()["deliveries"], {})
        self.start(coordinator, replacement, 15)
        result = execute(replacement)
        coordinator.submit(16, "complete", **result)
        self.assertEqual(Collector(coordinator).verify(17, result["task"], result["artifact"])["outcome"],
                         "Verified")

    def test_paused_release_and_attempt_ceiling(self):
        coordinator = self.coordinator([task("recover")], attempts=2)
        self.register(coordinator, "alpha")
        initial, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, initial, 2)
        coordinator.submit(2, "pause", paused=True)
        prefix = Worker(initial).advance(3)
        coordinator.submit(3, "checkpoint", **lease(initial), **prefix, release=True)
        self.assertEqual(coordinator.submit(3, "dispatch")["outcome"], [])
        coordinator.submit(4, "pause", paused=False)
        retry, = coordinator.submit(4, "dispatch")["outcome"]
        self.start(coordinator, retry, 4)
        failed = coordinator.submit(4, "fail", **lease(retry), retry=True, reason="interrupted")
        self.assertEqual(failed["outcome"], "Failed")
        self.assertEqual(coordinator.submit(5, "dispatch")["outcome"], [])

    def test_mismatch_quarantines_and_retains_both_result_identities(self):
        coordinator = self.coordinator([task("divergent")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        result = execute(grant)
        coordinator.submit(3, "complete", **result)
        Collector(coordinator).verify(4, result["task"], result["artifact"])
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

    def test_collector_rejects_consistent_hash_of_wrong_result(self):
        coordinator = self.coordinator([task("wrong")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        artifact = protocol.result_identity(grant["task"], 1)
        coordinator.submit(3, "complete", **lease(grant), value=1, artifact=artifact, sces=None)
        self.assertEqual(Collector(coordinator).verify(4, grant["task"], artifact)["outcome"], "Quarantined")
        self.assertEqual(coordinator.status()["deliveries"], {})

    def test_portable_checkpoint_rebuilds_without_original_sqlite(self):
        coordinator = self.coordinator([task("recover")])
        self.register(coordinator, "alpha")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        self.start(coordinator, grant, 2)
        coordinator.submit(3, "checkpoint", **lease(grant), **Worker(grant).advance(9), release=True)
        snapshot, state = coordinator.checkpoint(), coordinator.status()
        anchor = sha256(snapshot)
        self.path.unlink()
        new_path = self.root / "restored.sqlite"
        restored = Coordinator.recover(new_path, snapshot, anchor)
        self.assertEqual(restored.checkpoint(), snapshot)
        self.assertEqual(restored.status(), state)
        retry, = restored.submit(4, "dispatch")["outcome"]
        self.assertEqual(retry["resume"]["offset"], 9)
        with self.assertRaises(FileExistsError):
            Coordinator.recover(new_path, snapshot, anchor)
        with self.assertRaisesRegex(ValueError, "external"):
            Coordinator.recover(self.path, snapshot[:-2] + b"xx", anchor)
        changed = json_obj(snapshot)
        changed["journal"][1]["previous"] = "0" * 64
        changed = canonical(changed)
        with self.assertRaisesRegex(ValueError, "receipt chain"):
            Coordinator.recover(self.path, changed, sha256(changed))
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
        self.assertEqual(Coordinator(self.path).checkpoint(), original)
        self.assertEqual(len(Coordinator(self.path).submit(2, "dispatch")["outcome"]), 1)

    def test_local_index_refuses_wrong_sequences_and_oversize_records(self):
        coordinator = self.coordinator([task("single")])
        self.register(coordinator, "alpha")
        with sqlite3.connect(self.path) as database:
            database.execute("UPDATE journal SET seq=2")
        with self.assertRaisesRegex(ValueError, "invalid receipt"):
            coordinator.checkpoint()
        with sqlite3.connect(self.path) as database:
            database.execute("UPDATE journal SET seq=1, data=zeroblob(?)", (protocol.MAX_RECEIPT + 1,))
        with self.assertRaisesRegex(ValueError, "invalid receipt"):
            coordinator.status()

    def test_invalid_manifest_versions_pins_and_assignment(self):
        initial = manifest([task("single")])
        modified = deepcopy(initial)
        modified["tasks"][0]["seed"] += 1
        with self.assertRaisesRegex(ValueError, "plan SHA"):
            Coordinator.create(self.path, modified)
        with self.assertRaisesRegex(ValueError, "scope"):
            Coordinator.create(self.path, {**initial, "schema_version": True})
        coordinator = Coordinator.create(self.path, initial)
        profile = discover_worker("alpha", self.root, slots=2)
        coordinator.submit(1, "register", worker=profile)
        with self.assertRaisesRegex(ValueError, "clock"):
            coordinator.submit(0, "tick")
        grant, = coordinator.submit(2, "dispatch")["outcome"]
        with self.assertRaisesRegex(ValueError, "prefix"):
            Worker({**grant, "resume": {"offset": 1, "value": 0}})
        coordinator.submit(12, "tick")
        with self.assertRaisesRegex(ValueError, "unused"):
            coordinator.submit(12, "complete", **execute(grant))


if __name__ == "__main__":
    unittest.main()

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from dataclasses import asdict
from unittest.mock import patch

from orchestrator.catalog import ORIGIN, Task, git
from orchestrator.ledger import Ledger
from orchestrator.migration import approved_tasks, migrate_state, write_local
from orchestrator.shared import REF, Shared


OLD = "a" * 40
NEW = "b" * 40
DEBIAN = "debian-research-node"
MAC = "macos-fixture"


def task(ident, agent, prompt="Approved task\n"):
    return Task(ident, agent, (), True, True, True, 60, 4, (),
                hashlib.sha256(prompt.encode()).hexdigest(), prompt)


class MigrationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bare = self.root / "remote.git"
        git(self.root, "init", "-q", "--bare", str(self.bare))
        self.tasks = {DEBIAN: task(DEBIAN, "debian"), MAC: task(MAC, "macos")}
        self.one, self.a = self.node("one")
        self.two, self.b = self.node("two")
        self.original = Ledger(self.one, OLD, self.tasks, self.a)
        with self.original.session() as (db, parent):
            self.original.change(db, parent, "approve", MAC)
        _, attempt = self.original.claim("macos")
        self.original.finish(MAC, attempt, "failed", "e" * 64)
        with self.original.session() as (db, parent):
            self.original.change(db, parent, "retry", MAC)
        self.attempt = self.one / "runs" / attempt
        self.attempt.mkdir(parents=True)
        (self.attempt / "receipt.json").write_bytes(b'{"fixture":"previous attempt"}\n')
        (self.attempt / "log.txt").write_bytes(b"retained fixture\n")
        self.raw_config = (self.one / "config.json").read_bytes()

    def node(self, name):
        repo = self.root / f"repo-{name}"
        git(self.root, "init", "-q", str(repo))
        root = self.root / name
        root.mkdir(mode=0o700)
        (root / "config.json").write_text(json.dumps({"revision": OLD, "shared": True, "label": name}) + "\n")
        return root, Shared(repo, str(self.bare))

    def pause(self):
        with self.original.session() as (db, parent):
            self.original.change(db, parent, "pause")
        return self.a.read(OLD)

    def publish(self, tip):
        return migrate_state(self.one, self.a, OLD, NEW, tip, self.tasks, publish=True)

    def attach(self, tip, transition):
        return migrate_state(self.two, self.b, OLD, NEW, tip, self.tasks, transition=transition)

    def local_revision(self, root):
        return json.loads((root / "config.json").read_bytes())["revision"]

    def intent(self, tip):
        return json.loads((self.one / f"migration-{tip}.json").read_bytes())

    def test_preserves_history_artifacts_and_blocks_old_and_new_claims_at_cutover(self):
        tip, events = self.pause()
        source_config = (self.two / "config.json").read_bytes()
        # A cache initialized before cutover is preserved, including its history.
        with Ledger(self.two, OLD, self.tasks, self.b).session() as (db, _):
            self.assertEqual(Ledger.history(db), events)
        prospect = self.root / "prospective"
        prospect.mkdir()
        with self.assertRaisesRegex(ValueError, "different shared queue"):
            Ledger(prospect, NEW, self.tasks, self.b).claim("debian")
        receipt = self.publish(tip)
        transition = receipt["transition"]
        self.assertEqual(self.a.parents(transition), [tip])
        self.assertEqual(self.a.read(NEW), (transition, events))
        with self.assertRaisesRegex(ValueError, "different shared queue"):
            Ledger(self.two, OLD, self.tasks, self.b).claim("macos")
        with self.assertRaisesRegex(ValueError, "did not confirm"):
            # An old writer that captured the paused tip before publication loses the push.
            self.b.write(OLD, tip, events)
        self.assertEqual(self.attach(tip, transition)["transition"], transition)
        self.assertEqual(self.publish(tip), receipt)
        self.assertEqual(self.local_revision(self.one), NEW)
        self.assertEqual(self.local_revision(self.two), NEW)
        self.assertEqual((self.one / f"config.before-{OLD}.json").read_bytes(), self.raw_config)
        self.assertEqual((self.two / f"config.before-{OLD}.json").read_bytes(), source_config)
        self.assertEqual(json.loads((self.one / "config.json").read_bytes())["label"], "one")
        self.assertEqual((self.attempt / "receipt.json").read_bytes(), b'{"fixture":"previous attempt"}\n')
        self.assertEqual((self.attempt / "log.txt").read_bytes(), b"retained fixture\n")
        new_ledger = Ledger(self.one, NEW, self.tasks, self.a)
        self.assertIsNone(new_ledger.claim("debian"))
        with new_ledger.session() as (db, _):
            self.assertEqual(new_ledger.history(db), events)
            self.assertEqual(new_ledger.rows(db)[DEBIAN]["state"], "pending")

    def test_rejects_unpaused_running_and_unconfirmed_cleanup(self):
        with self.assertRaisesRegex(ValueError, "pause"):
            self.publish(self.a.tip())
        with self.original.session() as (db, parent):
            self.original.change(db, parent, "approve", MAC)
        _, attempt = self.original.claim("macos")
        tip, _ = self.pause()
        with self.assertRaisesRegex(ValueError, "active or unconfirmed"):
            self.publish(tip)
        self.original.hold(MAC, attempt)
        with self.assertRaisesRegex(ValueError, "active or unconfirmed"):
            self.publish(self.a.tip())
        self.assertEqual(self.local_revision(self.one), OLD)
        self.assertFalse(list(self.one.glob("migration-*.json")))

    def test_reuses_persisted_candidate_after_failure_before_and_after_push(self):
        tip, events = self.pause()
        with patch.object(self.a, "publish", side_effect=OSError("before push")):
            with self.assertRaisesRegex(OSError, "before push"):
                self.publish(tip)
        candidate = self.intent(tip)["transition"]
        self.assertEqual(self.a.tip(), tip)
        self.assertEqual(self.local_revision(self.one), OLD)
        git(self.a.repo, "prune", "--expire=now")
        self.assertEqual(self.a.parents(candidate), [tip])

        real_publish = self.a.publish

        def finish_then_interrupt(*args, **kwargs):
            real_publish(*args, **kwargs)
            raise OSError("lost push response")

        with patch.object(self.a, "publish", side_effect=finish_then_interrupt):
            with self.assertRaisesRegex(OSError, "lost push response"):
                self.publish(tip)
        self.assertEqual(self.a.tip(), candidate)
        self.assertEqual(self.local_revision(self.one), OLD)
        with patch.object(self.a, "publish") as push:
            self.assertEqual(self.publish(tip)["transition"], candidate)
            push.assert_not_called()
        self.assertEqual(self.a.read(NEW), (candidate, events))

    def test_resumes_after_cache_updated_but_config_replace_fails(self):
        tip, events = self.pause()

        def fail_config(path, contents, **kwargs):
            if path.name == "config.json":
                raise OSError("config publication interrupted")
            write_local(path, contents, **kwargs)

        with patch("orchestrator.migration.write_local", side_effect=fail_config):
            with self.assertRaisesRegex(OSError, "config publication interrupted"):
                self.publish(tip)
        self.assertEqual(self.local_revision(self.one), OLD)
        with sqlite3.connect(self.one / "queue.sqlite") as db:
            self.assertEqual(Ledger.meta(db, "revision"), NEW)
            self.assertEqual(Ledger.history(db), events)
        with self.assertRaisesRegex(ValueError, "revision differs"):
            self.original.claim("debian")
        self.assertEqual(self.publish(tip)["transition"], self.a.tip())
        self.assertEqual(self.local_revision(self.one), NEW)

    def test_refuses_an_observed_transition_rolled_back_before_local_activation(self):
        tip, _ = self.pause()

        def fail_config(path, contents, **kwargs):
            if path.name == "config.json":
                raise OSError("activation interrupted")
            write_local(path, contents, **kwargs)

        # This node has no cache, so the intent is its durable proof of confirmation.
        (self.one / "queue.sqlite").unlink()
        with patch("orchestrator.migration.write_local", side_effect=fail_config):
            with self.assertRaises(OSError):
                self.publish(tip)
        candidate = self.a.tip()
        self.assertIs(self.intent(tip)["confirmed"], True)
        git(self.bare, "update-ref", REF, tip, candidate)
        with self.assertRaisesRegex(ValueError, "regressed"):
            self.publish(tip)
        self.assertEqual(self.a.tip(), tip)
        self.assertEqual(self.local_revision(self.one), OLD)

    def test_rejects_changed_or_rewound_remote_tip_at_publication(self):
        tip, _ = self.pause()
        real_publish = self.a.publish

        def competing_update(*args, **kwargs):
            other = Ledger(self.two, OLD, self.tasks, self.b)
            with other.session() as (db, parent):
                other.change(db, parent, "resume")
            real_publish(*args, **kwargs)

        with patch.object(self.a, "publish", side_effect=competing_update):
            with self.assertRaisesRegex(ValueError, "did not confirm"):
                self.publish(tip)
        self.assertEqual(self.local_revision(self.one), OLD)
        self.assertNotEqual(self.a.tip(), self.intent(tip)["transition"])
        with self.assertRaisesRegex(ValueError, "diverged"):
            self.publish(tip)

        # Simulate an out-of-band rewind in a disposable bare repository.
        new_tip, _ = self.pause()

        def rewind(*args, **kwargs):
            git(self.bare, "update-ref", REF, tip, new_tip)
            real_publish(*args, **kwargs)

        with patch.object(self.a, "publish", side_effect=rewind):
            with self.assertRaisesRegex(ValueError, "did not confirm"):
                self.publish(new_tip)
        self.assertEqual(self.a.tip(), tip)
        self.assertEqual(self.local_revision(self.one), OLD)

    def test_rejects_local_divergence_and_unpinned_attachment(self):
        tip, events = self.pause()
        with sqlite3.connect(self.one / "queue.sqlite") as db:
            db.execute("UPDATE events SET payload=? WHERE seq=1", (json.dumps(events[-1]),))
        with self.assertRaisesRegex(ValueError, "local queue history differs"):
            self.publish(tip)
        self.assertEqual(self.a.tip(), tip)
        with self.assertRaisesRegex(ValueError, "not current"):
            self.attach(tip, "c" * 40)
        self.assertFalse(list(self.two.glob("migration-*.json")))

    def test_attachment_requires_the_original_queue_tree_shape(self):
        tip, events = self.pause()
        valid = self.a.prepare(NEW, tip, events)
        blob = git(self.a.repo, "rev-parse", f"{valid}:queue.json").stdout.strip()
        tree = git(self.a.repo, "mktree", data=(b"100644 blob " + blob + b"\tqueue.json\n"
                                               b"100644 blob " + blob + b"\tunexpected.txt\n")).stdout
        candidate = git(self.a.repo, "-c", "user.name=SWSC test",
                        "-c", "user.email=test@example.invalid", "commit-tree",
                        tree.decode().strip(), "-p", tip, "-m", "unexpected tree").stdout.decode().strip()
        self.a.publish(candidate, expected_parent=tip)
        with self.assertRaisesRegex(ValueError, "unexpected paths"):
            self.attach(tip, candidate)
        self.assertEqual(self.local_revision(self.two), OLD)


class CatalogMigrationTest(unittest.TestCase):
    def test_accepts_same_catalog_and_rejects_changed_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            git(repo, "config", "user.name", "SWSC test")
            git(repo, "config", "user.email", "test@example.invalid")
            git(repo, "remote", "add", "origin", ORIGIN)
            (repo / "orchestrator/tasks").mkdir(parents=True)
            (repo / "orchestrator/ledger.py").write_text("# unchanged replay engine\n")

            def commit(prompt):
                spec = asdict(task(DEBIAN, "debian", prompt))
                (repo / f"orchestrator/tasks/{DEBIAN}.md").write_text(spec.pop("prompt"))
                (repo / "orchestrator/tasks.json").write_text(json.dumps({"version": 1, "tasks": [spec]}))
                git(repo, "add", ".")
                git(repo, "commit", "-qm", "approved fixture", "--allow-empty")
                revision = git(repo, "rev-parse", "HEAD").stdout.decode().strip()
                git(repo, "update-ref", "refs/remotes/origin/main", revision)
                return revision

            source = commit("Original instruction\n")
            destination = commit("Original instruction\n")
            with patch("orchestrator.migration.load_scientific_evidence",
                       return_value={"status": "available"}):
                self.assertEqual(list(approved_tasks(repo, source, destination)), [DEBIAN])
                changed = commit("Changed instruction\n")
                with self.assertRaisesRegex(ValueError, "catalog or instructions differ"):
                    approved_tasks(repo, source, changed)


if __name__ == "__main__":
    unittest.main()

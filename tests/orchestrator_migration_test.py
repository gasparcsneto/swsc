import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from unittest.mock import patch

from orchestrator.catalog import ORIGIN, Task, git
from orchestrator.ledger import Ledger, SCHEMA
from orchestrator.migration import CONFIG_MAX_BYTES, approved_tasks, migrate_state, stage_candidate, write_local
from orchestrator.shared import REF, Shared


OLD = "a" * 40
NEW = "b" * 40
DEBIAN = "debian-research-node"
MAC = "macos-fixture"
ROOT = Path(__file__).resolve().parents[1]


def task(ident, agent, prompt="Approved task\n"):
    return Task(ident, agent, (), True, True, True, 60, 4, (),
                hashlib.sha256(prompt.encode()).hexdigest(), prompt)


def fixture_tasks():
    return {DEBIAN: task(DEBIAN, "debian"), MAC: task(MAC, "macos")}


def fixture_cli():
    from orchestrator.__main__ import main

    remote, fault = sys.argv[2:4]
    sys.argv = [sys.argv[0], *sys.argv[4:]]
    publish = Shared.publish

    def interrupt_at(point):
        if fault == point:
            os._exit(75)

    def publish_with_interrupt(shared, *args, **kwargs):
        interrupt_at("before-push")
        publish(shared, *args, **kwargs)
        interrupt_at("after-push")

    def stage_with_interrupt(*args):
        candidate = stage_candidate(*args)
        interrupt_at("candidate")
        return candidate

    def write_with_interrupt(path, contents, **kwargs):
        if path.name == "config.json":
            interrupt_at("before-config")
        write_local(path, contents, **kwargs)
        if path.name == "config.json":
            interrupt_at("config-replace")
        elif path.name.startswith("config.before-"):
            interrupt_at("backup")
        elif path.name.endswith(".reconciled.json") and not json.loads(contents)["confirmed"]:
            interrupt_at("reconciled")
        elif path.name.startswith("migration-"):
            interrupt_at("confirmed" if json.loads(contents)["confirmed"] else "intent")

    with patch("orchestrator.__main__.load", return_value=fixture_tasks()), \
            patch("orchestrator.migration.approved_tasks", return_value=fixture_tasks()), \
            patch("orchestrator.__main__.Shared", side_effect=lambda repo: Shared(repo, remote)), \
            patch("orchestrator.migration.Shared", side_effect=lambda repo: Shared(repo, remote)), \
            patch.object(Shared, "publish", publish_with_interrupt), \
            patch("orchestrator.migration.stage_candidate", stage_with_interrupt), \
            patch("orchestrator.migration.write_local", write_with_interrupt):
        main()


class MigrationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bare = self.root / "remote.git"
        git(self.root, "init", "-q", "--bare", str(self.bare))
        self.tasks = fixture_tasks()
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

    def cli(self, node, remote, *args, fault="", second=0):
        date = f"@{1730000000 + second} +0000"
        return subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--fixture-cli",
                               str(self.bare), fault, "--state", str(node), *args],
                              cwd=remote.repo, capture_output=True, text=True, timeout=30,
                              env={**os.environ, "PYTHONPATH": str(ROOT), "GIT_AUTHOR_DATE": date,
                                   "GIT_COMMITTER_DATE": date})

    def cli_migrate(self, node, remote, tip, *role, **options):
        return self.cli(node, remote, "migrate", "--from", OLD, "--to", NEW, "--queue-tip", tip,
                        *role, **options)

    def cli_output(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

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

    def test_cli_recovers_empty_caches_left_by_the_old_status_on_both_nodes(self):
        tip, events = self.pause()
        third, c = self.node("three")
        interrupted = self.cli_migrate(self.two, self.b, tip, "--publish", fault="after-push")
        self.assertEqual(interrupted.returncode, 75, interrupted.stderr)
        candidate = self.a.tip()
        nodes = ((self.two, self.b, ("--publish",)), (third, c, ("--transition", candidate)))
        for node, remote, role in nodes:
            with self.subTest(node=node.name):
                status = self.cli(node, remote, "status")
                self.assertEqual(status.returncode, 1)
                self.assertIn("different shared queue", status.stderr)
                cache = node / "queue.sqlite"
                pristine = cache.read_bytes()
                with sqlite3.connect(cache) as db:
                    for table in ("meta", "agents", "tasks", "events"):
                        self.assertEqual(db.execute(f"SELECT * FROM {table}").fetchall(), [])
                self.assertEqual(self.cli_output(self.cli_migrate(node, remote, tip, *role))["transition"],
                                 candidate)
                self.assertEqual(cache.read_bytes(), pristine)
                status = self.cli_output(self.cli(node, remote, "status"))
                self.assertTrue(status["paused"])
                self.assertEqual(status["tasks"][0]["state"], "pending")
                self.assertEqual(self.cli_output(self.cli(node, remote, "history")), events)

    def test_cli_refuses_nonempty_or_modified_uninitialized_cache(self):
        tip, _ = self.pause()
        candidate = self.publish(tip)["transition"]
        for sql in ("INSERT INTO agents VALUES ('debian')",
                    "INSERT INTO meta VALUES ('paused','1')",
                    "INSERT INTO tasks(id,attempt) VALUES ('debian-research-node','divergent')",
                    "INSERT INTO events VALUES (1,'[]')", "CREATE TABLE unexpected (id INTEGER)",
                    "DROP TABLE events"):
            with self.subTest(sql=sql):
                cache = self.two / "queue.sqlite"
                cache.unlink(missing_ok=True)
                with sqlite3.connect(cache) as db:
                    db.executescript(SCHEMA)
                    db.execute(sql)
                raw = cache.read_bytes()
                result = self.cli_migrate(self.two, self.b, tip, "--transition", candidate)
                self.assertEqual(result.returncode, 1)
                self.assertIn("queue cache", result.stderr)
                self.assertEqual(self.local_revision(self.two), OLD)
                self.assertEqual(cache.read_bytes(), raw)
                self.assertFalse(list(self.two.glob("migration-*.json")))

    def test_cli_reconciles_distinct_sibling_publishers_after_interrupted_attachment(self):
        tip, events = self.pause()
        staged = self.cli_migrate(self.one, self.a, tip, "--publish", fault="before-push", second=1)
        self.assertEqual(staged.returncode, 75, staged.stderr)
        intent = self.one / f"migration-{tip}.json"
        losing = intent.read_bytes()
        winner = self.cli_output(self.cli_migrate(self.two, self.b, tip, "--publish", second=2))
        self.assertNotEqual(winner["transition"], json.loads(losing)["transition"])
        with self.assertRaisesRegex(ValueError, "did not confirm"):
            self.a.publish(json.loads(losing)["transition"], expected_parent=tip)
        failed = self.cli_migrate(self.one, self.a, tip, "--publish")
        self.assertEqual(failed.returncode, 1)
        self.assertIn("shared queue diverged", failed.stderr)
        role = ("--transition", winner["transition"])
        interrupted = self.cli_migrate(self.one, self.a, tip, *role, fault="reconciled")
        self.assertEqual(interrupted.returncode, 75, interrupted.stderr)
        adoption = self.one / f"migration-{tip}.reconciled.json"
        self.assertEqual(json.loads(adoption.read_bytes())["superseded_sha256"],
                         hashlib.sha256(losing).hexdigest())
        self.assertEqual(intent.read_bytes(), losing)
        self.assertEqual(self.local_revision(self.one), OLD)
        self.assertEqual(self.cli_output(self.cli_migrate(self.one, self.a, tip, *role)), winner)
        self.assertEqual(self.cli_output(self.cli_migrate(self.one, self.a, tip, *role)), winner)
        self.assertEqual(self.a.read(NEW), (winner["transition"], events))
        self.assertEqual(intent.read_bytes(), losing)
        self.assertEqual(json.loads(adoption.read_bytes())["role"], "attach")
        self.assertEqual(self.cli_output(self.cli(self.one, self.a, "status"))["tasks"][0]["state"],
                         "pending")
        prospect, c = self.node("prospect")
        self.assertIn("different shared queue", self.cli(prospect, c, "status").stderr)

    def test_cli_rejects_a_winner_with_different_events_revision_or_parent(self):
        tip, events = self.pause()
        stopped = self.cli_migrate(self.one, self.a, tip, "--publish", fault="before-push")
        self.assertEqual(stopped.returncode, 75, stopped.stderr)
        primary = (self.one / f"migration-{tip}.json").read_bytes()
        for revision, parent, history in ((NEW, tip, events[:-1]), (OLD, tip, events),
                                          (NEW, self.a.parents(tip)[0], events)):
            candidate = self.a.prepare(revision, parent, history)
            # Set up a divergent remote in a disposable bare repository.
            git(self.bare, "fetch", "--no-tags", str(self.a.repo), candidate)
            git(self.bare, "update-ref", REF, candidate)
            result = self.cli_migrate(self.one, self.a, tip, "--transition", candidate)
            self.assertEqual(result.returncode, 1)
            self.assertIn("transition changes queue history", result.stderr)
            self.assertEqual((self.one / f"migration-{tip}.json").read_bytes(), primary)
            self.assertFalse((self.one / f"migration-{tip}.reconciled.json").exists())
            self.assertEqual(self.local_revision(self.one), OLD)

    def test_cli_rejects_divergent_projection_with_valid_event_prefix(self):
        tip, _ = self.pause()
        cache = self.one / "queue.sqlite"
        with sqlite3.connect(cache) as db:
            db.execute("UPDATE tasks SET attempt=? WHERE id=?", ("f" * 32, DEBIAN))
        result = self.cli_migrate(self.one, self.a, tip, "--publish")
        self.assertEqual(result.returncode, 1)
        self.assertIn("local queue projection differs", result.stderr)
        self.assertEqual(self.a.tip(), tip)
        self.assertFalse(list(self.one.glob("migration-*.json")))

    def test_cli_checks_utf8_size_before_any_persistent_change(self):
        tip, _ = self.pause()
        config = self.two / "config.json"
        original = {"revision": OLD, "shared": True, "label": "", "extra": False}
        overhead = len(json.dumps(original, ensure_ascii=False, separators=(",", ":")).encode())
        remaining = CONFIG_MAX_BYTES - overhead
        original["label"] = "é" * (remaining // 2) + "x" * (remaining % 2)
        raw = json.dumps(original, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertEqual(len(raw), CONFIG_MAX_BYTES)
        config.write_bytes(raw)
        refs = git(self.b.repo, "for-each-ref").stdout
        result = self.cli_migrate(self.two, self.b, tip, "--publish")
        self.assertEqual(result.returncode, 1)
        self.assertIn("destination configuration exceeds 4096 bytes", result.stderr)
        self.assertEqual(self.a.tip(), tip)
        self.assertEqual(git(self.b.repo, "for-each-ref").stdout, refs)
        self.assertEqual(list(self.two.iterdir()), [config])
        self.assertEqual(config.read_bytes(), raw)

        original["label"] = "é" * 700
        raw = json.dumps(original, ensure_ascii=False).encode()
        config.write_bytes(raw)
        self.cli_output(self.cli_migrate(self.two, self.b, tip, "--publish"))
        self.assertEqual((self.two / f"config.before-{OLD}.json").read_bytes(), raw)
        self.assertEqual(json.loads(config.read_bytes()), {**original, "revision": NEW})
        self.assertLessEqual(len(config.read_bytes()), CONFIG_MAX_BYTES)
        self.assertTrue(self.cli_output(self.cli(self.two, self.b, "status"))["paused"])

    def test_cli_reopens_files_after_each_persistent_publication_boundary(self):
        tip, events = self.pause()
        for point in ("candidate", "backup", "intent", "before-push", "after-push", "confirmed",
                      "before-config", "config-replace"):
            with self.subTest(point=point):
                result = self.cli_migrate(self.one, self.a, tip, "--publish", fault=point)
                self.assertEqual(result.returncode, 75, result.stderr)
        result = self.cli_output(self.cli_migrate(self.one, self.a, tip, "--publish"))
        self.assertEqual(self.a.read(NEW), (result["transition"], events))
        self.assertEqual(self.cli_output(self.cli(self.one, self.a, "history")), events)
        self.assertEqual((self.one / f"config.before-{OLD}.json").read_bytes(), self.raw_config)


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
    if sys.argv[1:2] == ["--fixture-cli"]:
        fixture_cli()
    else:
        unittest.main()

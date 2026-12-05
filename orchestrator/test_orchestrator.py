"""Use simulated workers and a temporary Git repository. No Codex account or network."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .catalog import Task, git, parse
from .ledger import Ledger
from .runner import Codex, run_local, terminate
from .shared import Shared


DIGEST = hashlib.sha256(b"report").hexdigest()
REV = "a" * 40


def spec(ident, agent, **kw):
    return replace(Task(ident, agent, (), False, False, True, 20, 1, (), DIGEST, "public fixture"), **kw)


class Worker:
    def __init__(self, result):
        self.result = result

    def preflight(self, *_):
        return None

    def execute(self, cli, repo, rev, task, path, cancelled):
        del cli, repo, rev, task, cancelled
        (path / "kept.txt").write_text("preserve me")
        if self.result == "interrupt":
            raise KeyboardInterrupt
        return self.result, b"report"


class QueueTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tasks = {"debian": spec("debian", "debian", approval=True, review=True),
                      "macos": spec("macos", "macos"), "cloud": spec("cloud", "cloud", depends=("debian",))}
        self.queue = Ledger(self.root, REV, self.tasks)

    def mutate(self, action, ident="", attempt="", value=""):
        with self.queue.session() as (db, parent):
            self.queue.change(db, parent, action, ident, attempt, value)

    def row(self, ident):
        with self.queue.session() as (db, _):
            return self.queue.rows(db)[ident]

    def approved(self):
        self.mutate("approve", "debian")

    def test_distribution_approval_dependencies_and_review(self):
        self.assertIsNone(self.queue.claim("debian"))
        self.assertIsNone(self.queue.claim("cloud"))
        self.approved()
        with self.assertRaisesRegex(ValueError, "assigned"):
            self.queue.claim("macos", "debian")
        entry = run_local(self.queue, "debian", None, self.root, Worker("ok"))
        self.assertEqual(self.row("debian")["state"], "review")
        self.assertIsNone(self.queue.claim("cloud"))
        with self.assertRaisesRegex(ValueError, "review"):
            self.mutate("review", "debian", entry["attempt"], f"debian:accept:{DIGEST}")
        self.mutate("review", "debian", entry["attempt"], f"macos:accept:{DIGEST}")
        self.assertIsNotNone(self.queue.claim("cloud"))

    def test_duplicate_and_one_heavy_claim(self):
        self.approved()
        _, attempt = self.queue.claim("debian")
        self.assertIsNone(self.queue.claim("debian"))
        self.assertIsNone(self.queue.claim("macos"))
        self.queue.finish("debian", attempt, "ok", DIGEST)
        self.queue.finish("debian", attempt, "ok", DIGEST)
        with self.queue.session() as (db, _):
            self.assertEqual([row[0] for row in self.queue.history(db)].count("finish"), 1)
        self.assertIsNotNone(self.queue.claim("macos"))

    def test_interruption_and_retry_preserve_outputs(self):
        self.approved()
        entry = run_local(self.queue, "debian", None, self.root, Worker("interrupt"))
        self.assertEqual(self.row("debian")["reason"], "interrupted")
        self.mutate("retry", "debian")
        self.assertIsNone(self.queue.claim("debian"))
        self.approved()
        new = run_local(self.queue, "debian", None, self.root, Worker("failed"))
        self.assertEqual(self.row("debian")["state"], "failed")
        self.assertNotEqual(new["attempt"], entry["attempt"])
        for item in (entry, new):
            self.assertEqual((self.root / "runs" / item["attempt"] / "kept.txt").read_text(), "preserve me")

    def test_pause_resume_cancel(self):
        self.mutate("pause")
        self.assertIsNone(self.queue.claim("macos"))
        self.mutate("resume")
        _, attempt = self.queue.claim("macos")
        self.mutate("cancel", "macos")
        self.assertTrue(self.row("macos")["cancelling"])
        self.queue.finish("macos", attempt, "ok", DIGEST)
        self.assertEqual(self.row("macos")["reason"], "cancelled")
        with self.assertRaises(ValueError):
            self.mutate("retry", "macos")

    def test_offline_reconciliation_and_stale_attempt(self):
        spec_, attempt = self.queue.claim("macos")
        reopened = Ledger(self.root, REV, self.tasks)
        self.assertIsNone(reopened.claim("macos"))
        with self.assertRaises(ValueError):
            reopened.finish(spec_.id, "0" * 32, "ok", DIGEST)
        reopened.finish(spec_.id, attempt, "interrupted", DIGEST)
        self.mutate("retry", "macos")
        self.assertIsNotNone(reopened.claim("macos"))

    def test_capacity_refused_before_subprocess(self):
        too_large = replace(self.tasks["macos"], reserve_gib=1_000_000)
        outcome, evidence = Codex().execute("/absent", self.root, REV, too_large, self.root, lambda: False)
        self.assertEqual((outcome, evidence), ("capacity", b""))

    def test_cancel_during_finish_reports_effective_state(self):
        queue = self.queue

        class LateCancel(Worker):
            def execute(self, cli, repo, rev, task, path, cancelled):
                outcome = super().execute(cli, repo, rev, task, path, cancelled)
                with queue.session() as (db, parent):
                    queue.change(db, parent, "cancel", task.id)
                return outcome

        entry = run_local(queue, "macos", None, self.root, LateCancel("ok"))
        self.assertEqual(entry["outcome"], "ok")
        self.assertEqual(entry["effective_reason"], "cancelled")
        self.assertEqual(entry["effective_state"], "blocked")

    def test_cleanup_signals_group_even_when_leader_exited(self):
        class Exited:
            pid = 50000

            def poll(self):
                return 0

            def wait(self, timeout):
                return 0

        with patch("orchestrator.runner.group_exists", side_effect=[True, False]), \
             patch("orchestrator.runner.os.killpg") as signal_group, \
             patch("orchestrator.runner.time.sleep"):
            terminate(Exited())
        self.assertEqual(signal_group.call_count, 2)

    def test_simulated_cli_runs_only_in_disposable_checkout(self):
        repo = self.root / "repo"
        git(self.root, "init", str(repo))
        (repo / "baseline.txt").write_text("frozen")
        git(repo, "add", "baseline.txt")
        git(repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "commit", "-m", "Initialize simulation")
        head = git(repo, "rev-parse", "HEAD").stdout.decode().strip()
        private = git(repo, "hash-object", "-w", "--stdin", data=b"unrelated local object").stdout.decode().strip()
        stub = self.root / "fake-codex"
        stub.write_text(f"#!{sys.executable}\n" + """import os, pathlib, sys
assert 'OPENAI_API_KEY' not in os.environ
assert sys.argv[-1] == '-' and 'public fixture' in sys.stdin.read()
assert pathlib.Path('baseline.txt').read_text() == 'frozen'
final = pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1])
final.write_text('{"outcome":"ok"}')
(final.parent / 'report.md').write_text('sanitized fixture')
print('{"type":"turn.completed"}')
""")
        stub.chmod(0o700)
        target = self.root / "attempt"
        target.mkdir()
        with patch("orchestrator.runner.shutil.disk_usage", return_value=SimpleNamespace(
                total=20 << 30, used=1 << 30, free=19 << 30)):
            outcome, payload = Codex().execute(str(stub), repo, head, self.tasks["macos"],
                                               target, lambda: False)
        self.assertEqual((outcome, payload), ("ok", b"sanitized fixture"))
        self.assertEqual(git(repo, "status", "--porcelain").stdout, b"")
        self.assertNotEqual(git(target / "checkout", "cat-file", "-e", private, check=False).returncode, 0)


class InputsTest(unittest.TestCase):
    def test_task_prompt_and_schema_must_match(self):
        prompt = b"this is the approved instruction"
        task = {**vars(spec("first", "debian")), "prompt_sha256": hashlib.sha256(prompt).hexdigest()}
        del task["prompt"]
        manifest = {"version": 1, "tasks": [task]}
        encoded = lambda: json.dumps(manifest).encode()
        self.assertIn("first", parse(encoded(), lambda _: prompt))
        with self.assertRaisesRegex(ValueError, "hash"):
            parse(encoded(), lambda _: b"unapproved issue body")
        task["depends"] = ["first"]
        with self.assertRaisesRegex(ValueError, "cycle"):
            parse(encoded(), lambda _: prompt)
        task["command"] = "unapproved"
        with self.assertRaisesRegex(ValueError, "unknown"):
            parse(encoded(), lambda _: prompt)

    def test_shared_fast_forward_rejects_racing_claim_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "remote.git"
            git(root, "init", "--bare", str(remote))
            git(root, "init", str(root / "repo"))
            shared = Shared(root / "repo", str(remote))
            parent, events = shared.read(REV)
            self.assertEqual((parent, events), (None, []))
            tasks = {"deb": spec("deb", "debian"), "mac": spec("mac", "macos")}
            first = root / "first"
            second = root / "second"
            first.mkdir()
            second.mkdir()
            a, b = Ledger(first, REV, tasks, shared), Ledger(second, REV, tasks, shared)
            with self.assertRaisesRegex(ValueError, "did not confirm"):
                with b.session() as (db, stale):
                    self.assertIsNotNone(a.claim("debian"))
                    b.change(db, stale, "claim", "mac", "c" * 32)
            self.assertIsNone(b.claim("macos"))
            with b.session() as (db, _):
                history = b.history(db)
                self.assertEqual([entry[:2] for entry in history], [["claim", "deb"]])
            with sqlite3.connect(second / "queue.sqlite") as corrupted:
                corrupted.execute("UPDATE tasks SET state='pending' WHERE id='deb'")
            self.assertIsNone(b.claim("macos"))
            parent, _ = shared.read(REV)
            author = git(root / "repo", "show", "-s", "--format=%ae %ce", parent).stdout.decode().strip()
            self.assertEqual(author.split(), ["swsc-orchestrator@users.noreply.github.com"] * 2)

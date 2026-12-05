"""Use simulated workers and a temporary Git repository. No Codex account or network."""

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .catalog import Task, git, parse
from .ledger import Ledger
from .runner import Codex, run_local
from .shared import Shared
from .supervision import CleanupUnconfirmed, Supervisor, process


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

    def test_cleanup_uncertainty_retains_slot_and_preserves_evidence(self):
        class Uncertain(Worker):
            def execute(self, cli, repo, rev, task, path, cancelled):
                (path / "partial.txt").write_text("retained")
                raise CleanupUnconfirmed("inventory unavailable")

        with self.assertRaises(CleanupUnconfirmed):
            run_local(self.queue, "macos", None, self.root, Uncertain("ok"))
        row = self.row("macos")
        self.assertEqual((row["state"], row["reason"]), ("blocked", "cleanup_unconfirmed"))
        self.approved()
        self.assertIsNone(self.queue.claim("debian"))
        attempt = row["attempt"]
        self.assertEqual((self.root / "runs" / attempt / "partial.txt").read_text(), "retained")
        self.assertTrue((self.root / "runs" / attempt / "cleanup-unconfirmed.json").is_file())
        with self.assertRaises(ValueError):
            self.mutate("retry", "macos")
        with self.assertRaises(ValueError):
            self.queue.finish("macos", attempt, "ok", DIGEST)
        self.mutate("reconcile", "macos", attempt)
        self.assertIsNotNone(self.queue.claim("debian"))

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


class ProcessTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / "repo"
        git(self.root, "init", str(self.repo))
        (self.repo / "baseline").write_text("fixture")
        git(self.repo, "add", "baseline")
        git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "commit", "-m", "Initialize")
        self.head = git(self.repo, "rev-parse", "HEAD").stdout.decode().strip()
        self.stub = self.root / "synthetic-worker"
        self.stub.write_text(f"#!{sys.executable}\n" + """import os, pathlib, signal, subprocess, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
work = pathlib.Path(os.environ["SWSC_WORK_PARENT"])
producer = r'''
import os, pathlib, signal, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
work = pathlib.Path(os.environ["SWSC_WORK_PARENT"])
(work / "ready").write_text(str(os.getpid()))
time.sleep(90)
'''
subprocess.Popen([sys.executable, "-c", producer], start_new_session=True)
(work / "leader").write_text(str(os.getpid()))
time.sleep(90)
""")
        self.stub.chmod(0o700)

    def attempt(self, name):
        path = self.root / name
        path.mkdir()
        return path

    def is_live(self, pid):
        entry = process(pid)
        return entry is not None and not entry.zombie

    def cleanup_fixture(self, path):
        for name in ("ready", "leader"):
            file = path / "work" / name
            if file.exists() and file.read_text().isdigit():
                pid = int(file.read_text())
                if self.is_live(pid):
                    os.kill(pid, signal.SIGKILL)

    def test_original_pgid_disappears_while_detached_fixture_is_live(self):
        path = self.attempt("legacy")
        work = path / "work"
        work.mkdir()
        env = {**os.environ, "SWSC_WORK_PARENT": str(work)}
        leader = subprocess.Popen([str(self.stub)], env=env, start_new_session=True)
        try:
            ready = work / "ready"
            deadline = time.monotonic() + 5
            while not ready.exists() or not ready.read_text().isdigit():
                self.assertLess(time.monotonic(), deadline, "synthetic producer did not start")
                time.sleep(0.01)
            producer = int(ready.read_text())
            self.assertNotEqual(os.getsid(producer), leader.pid)
            os.killpg(leader.pid, signal.SIGKILL)
            leader.wait(timeout=5)
            with self.assertRaises(ProcessLookupError):
                os.killpg(leader.pid, 0)
            self.assertTrue(self.is_live(producer))
        finally:
            self.cleanup_fixture(path)
            if leader.poll() is None:
                leader.kill()
                leader.wait(timeout=5)

    def test_cancel_timeout_and_external_kill_clear_new_session_producer(self):
        for case in ("cancelled", "timeout", "leader-killed"):
            with self.subTest(case=case):
                path = self.attempt(case)
                self.addCleanup(self.cleanup_fixture, path)
                ready = path / "work" / "ready"
                ticks = 0

                def interrupt():
                    nonlocal ticks
                    if not ready.exists() or not ready.read_text().isdigit():
                        return None
                    ticks += 1
                    if ticks == 2:
                        if case == "cancelled":
                            return "cancelled"
                        if case == "leader-killed":
                            pid = int((path / "work" / "leader").read_text())
                            self.assertNotEqual(os.getsid(pid), os.getsid(int(ready.read_text())))
                            os.kill(pid, signal.SIGKILL)
                    return None

                timeout = 2 if case == "timeout" else 15
                outcome, _ = Codex().execute(str(self.stub), self.repo, self.head,
                                             spec("fixture", "macos", timeout_seconds=timeout), path, interrupt)
                self.assertEqual(outcome, "failed" if case == "leader-killed" else case)
                self.assertTrue(ready.is_file())
                self.assertFalse(self.is_live(int(ready.read_text())))
                self.assertTrue((path / "events.jsonl").is_file())

    def test_sigterm_to_foreground_supervisor_clears_producer_before_finishing(self):
        task = spec("fixture", "macos", timeout_seconds=15)
        ledger = Ledger(self.root, self.head, {task.id: task})
        outer = self

        class TermProbe(Codex):
            def preflight(self, *_):
                return str(outer.stub)

            def execute(self, cli, repo, rev, task, path, interrupted):
                outer.addCleanup(outer.cleanup_fixture, path)
                ready = path / "work" / "ready"
                sent = False

                def send_term():
                    nonlocal sent
                    if not sent and ready.exists() and ready.read_text().isdigit():
                        sent = True
                        os.kill(os.getpid(), signal.SIGTERM)
                    return interrupted()

                return super().execute(cli, repo, rev, task, path, send_term)

        result = run_local(ledger, "macos", None, self.repo, TermProbe())
        self.assertEqual(result["effective_reason"], "interrupted")
        ready = self.root / "runs" / result["attempt"] / "work" / "ready"
        self.assertFalse(self.is_live(int(ready.read_text())))

    def test_unknown_process_blocks_cleanup_and_recovery_until_stopped(self):
        path = self.attempt("incomplete")
        supervisor = Supervisor(path)
        unknown = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"],
                                   start_new_session=True)
        leader = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        try:
            leader.wait(timeout=5)
            with self.assertRaises(CleanupUnconfirmed):
                supervisor.stop(leader, timeout=0.2)
            self.assertIsNone(unknown.poll(), "unknown process must never be signalled")
            with self.assertRaises(CleanupUnconfirmed):
                Supervisor.verify_recovery(path)
        finally:
            unknown.kill()
            unknown.wait(timeout=5)
        Supervisor.verify_recovery(path)

    def test_sigkill_of_supervisor_retains_claim_until_recovery(self):
        driver = r"""
from pathlib import Path
import sys
from orchestrator.catalog import Task
from orchestrator.ledger import Ledger
from orchestrator.runner import Codex, run_local

root, repo, cli = map(Path, sys.argv[1:4])
rev = sys.argv[4]
task = Task("fixture", "macos", (), False, False, True, 15, 1, (), "0" * 64, "fixture")
other = Task("other", "debian", (), False, False, True, 15, 1, (), "0" * 64, "fixture")
ledger = Ledger(root, rev, {task.id: task, other.id: other})
class Stub(Codex):
    def preflight(self, *_):
        return str(cli)
run_local(ledger, "macos", None, repo, Stub())
"""
        leader = subprocess.Popen([sys.executable, "-B", "-c", driver, str(self.root),
                                   str(self.repo), str(self.stub), self.head])
        path = None
        try:
            deadline = time.monotonic() + 7
            while time.monotonic() < deadline and leader.poll() is None:
                ready = next((self.root / "runs").glob("*/work/ready"), None)
                if ready is not None and ready.read_text().isdigit():
                    path = ready.parent.parent
                    break
                time.sleep(0.02)
            self.assertIsNotNone(path, "synthetic producer was not launched")
            leader.kill()
            self.assertEqual(leader.wait(timeout=5), -signal.SIGKILL)
            tasks = {name: spec(name, agent) for name, agent in (("fixture", "macos"), ("other", "debian"))}
            ledger = Ledger(self.root, self.head, tasks)
            self.assertIsNone(ledger.claim("debian"))
            self.assertFalse((path / "receipt.json").exists())
            with self.assertRaises(CleanupUnconfirmed):
                Supervisor.verify_recovery(path)
            self.cleanup_fixture(path)
            until = time.monotonic() + 5
            while any(self.is_live(int((path / "work" / name).read_text())) for name in ("leader", "ready")):
                self.assertLess(time.monotonic(), until, "synthetic workers did not stop")
                time.sleep(0.05)
            Supervisor.verify_recovery(path)
            with ledger.session() as (db, parent):
                ledger.change(db, parent, "reconcile", "fixture", path.name)
            self.assertIsNotNone(ledger.claim("debian"))
        finally:
            if leader.poll() is None:
                leader.kill()
                leader.wait(timeout=5)
            for attempt in (self.root / "runs").glob("*"):
                self.cleanup_fixture(attempt)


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

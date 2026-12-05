"""SQLite task state and a replayable, public operational history."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import re
import sqlite3
import uuid

from .catalog import AGENTS, DIGEST, require


ATTEMPT = re.compile(r"[0-9a-f]{32}")
OUTCOMES = ("ok", "failed", "blocked", "cancelled", "interrupted", "timeout", "capacity")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agents (id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'pending',
  approved INTEGER NOT NULL DEFAULT 0, attempt TEXT UNIQUE,
  reason TEXT, digest TEXT, cancelling INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL);
"""


class Ledger:
    def __init__(self, root, revision, tasks, remote=None):
        self.root, self.revision, self.tasks, self.remote = root, revision, tasks, remote

    @contextmanager
    def session(self):
        with (self.root / "queue.lock").open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            db = sqlite3.connect(self.root / "queue.sqlite")
            db.row_factory = sqlite3.Row
            try:
                db.executescript(SCHEMA)
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT OR IGNORE INTO meta VALUES ('revision', ?)", (self.revision,))
                db.execute("INSERT OR IGNORE INTO meta VALUES ('mode', ?)",
                           ("shared" if self.remote else "local",))
                require(self.meta(db, "revision") == self.revision, "queue revision differs")
                require(self.meta(db, "mode") == ("shared" if self.remote else "local"),
                        "queue mode differs")
                db.executemany("INSERT OR IGNORE INTO agents VALUES (?)", ((name,) for name in AGENTS))
                parent = None
                if self.remote:
                    parent, history = self.remote.read(self.revision)
                    local = self.history(db)
                    require(local == history[:len(local)], "Git history is older or diverges from SQLite")
                    db.execute("DELETE FROM tasks")
                    db.execute("DELETE FROM events")
                    db.execute("DELETE FROM meta WHERE key='paused'")
                db.executemany("INSERT OR IGNORE INTO tasks(id) VALUES (?)", ((key,) for key in self.tasks))
                if self.remote:
                    for event in history:
                        self.apply(db, event)
                yield db, parent
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

    @staticmethod
    def meta(db, key, default=None):
        row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def history(db):
        return [json.loads(row[0]) for row in db.execute("SELECT payload FROM events ORDER BY seq")]

    @staticmethod
    def rows(db):
        return {row["id"]: dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY id")}

    def readiness(self, db, task, rows):
        row = rows[task.id]
        if row["state"] != "pending":
            return row["state"]
        if self.meta(db, "paused") == "1":
            return "paused"
        if task.approval and not row["approved"]:
            return "approval"
        if any(rows[dep]["state"] != "completed" for dep in task.depends):
            return "dependencies"
        for ident, other in rows.items():
            spec = self.tasks[ident]
            holding = other["state"] == "running" or other["reason"] == "cleanup_unconfirmed"
            if holding and (spec.agent == task.agent or (spec.heavy and task.heavy)):
                return "capacity"
        return "ready"

    def change(self, db, parent, action, ident="", attempt="", value=""):
        event = [action, ident, attempt, value, datetime.now(timezone.utc).isoformat(timespec="seconds")]
        self.apply(db, event)
        if self.remote:
            self.remote.write(self.revision, parent, self.history(db))

    def apply(self, db, event):
        require(isinstance(event, list) and len(event) == 5 and all(isinstance(s, str) for s in event),
                "invalid event")
        action, ident, attempt, value, stamp = event
        require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", stamp),
                "invalid timestamp")
        if action in ("pause", "resume"):
            require(not (ident or attempt or value), "invalid global event")
            db.execute("INSERT OR REPLACE INTO meta VALUES ('paused', ?)", ("1" if action == "pause" else "0",))
        else:
            task = self.tasks.get(ident)
            require(task is not None, "unknown task")
            rows = self.rows(db)
            row = rows[ident]
            state = row["state"]
            if action == "approve":
                require(state == "pending" and task.approval and not row["approved"] and not (attempt or value),
                        "task cannot be approved")
                db.execute("UPDATE tasks SET approved=1 WHERE id=?", (ident,))
            elif action == "claim":
                require(self.readiness(db, task, rows) == "ready" and ATTEMPT.fullmatch(attempt)
                        and not value, "task is not ready")
                require(all(old[2] != attempt for old in self.history(db) if old[0] == "claim"),
                        "attempt already used")
                db.execute("UPDATE tasks SET state='running', attempt=?, cancelling=0 WHERE id=?",
                           (attempt, ident))
            elif action == "finish":
                outcome, sep, digest = value.partition(":")
                require(state == "running" and attempt == row["attempt"] and outcome in OUTCOMES
                        and sep and DIGEST.fullmatch(digest), "invalid outcome or attempt")
                if row["cancelling"]:
                    outcome = "cancelled"
                result = {"ok": "review" if task.review else "completed", "failed": "failed"}.get(
                    outcome, "blocked")
                db.execute("UPDATE tasks SET state=?, reason=?, digest=?, cancelling=0 WHERE id=?",
                           (result, outcome, digest, ident))
            elif action == "hold":
                require(state == "running" and attempt == row["attempt"] and not value,
                        "only a running attempt can retain its claim")
                db.execute("UPDATE tasks SET state='blocked', reason='cleanup_unconfirmed' WHERE id=?", (ident,))
            elif action == "reconcile":
                require((state == "running" or row["reason"] == "cleanup_unconfirmed")
                        and attempt == row["attempt"] and not value, "attempt cannot be reconciled")
                reason = "cancelled" if row["cancelling"] else "interrupted"
                db.execute("UPDATE tasks SET state='blocked', reason=?, cancelling=0 WHERE id=?", (reason, ident))
            elif action == "cancel":
                require(state in ("pending", "running", "review") and not (attempt or value),
                        "task cannot be cancelled")
                if state == "running":
                    db.execute("UPDATE tasks SET cancelling=1 WHERE id=?", (ident,))
                else:
                    db.execute("UPDATE tasks SET state='blocked', reason='cancelled' WHERE id=?", (ident,))
            elif action == "retry":
                require(state in ("blocked", "failed") and row["reason"] not in ("cancelled", "cleanup_unconfirmed")
                        and not (attempt or value), "task cannot be retried")
                db.execute("UPDATE tasks SET state='pending', attempt=NULL, reason=NULL, digest=NULL,"
                           " approved=0 WHERE id=?", (ident,))
            elif action == "review":
                reviewer, verdict, evidence = value.split(":")
                require(state == "review" and row["attempt"] == attempt and reviewer in AGENTS
                        and reviewer != task.agent and verdict in ("accept", "reject")
                        and DIGEST.fullmatch(evidence), "invalid review")
                result = "completed" if verdict == "accept" else "blocked"
                db.execute("UPDATE tasks SET state=?, reason=? WHERE id=?", (result, verdict, ident))
            else:
                raise ValueError("unknown transition")
        db.execute("INSERT INTO events(payload) VALUES (?)", (json.dumps(event),))

    def claim(self, agent, ident=None):
        with self.session() as (db, parent):
            rows = self.rows(db)
            if ident:
                require(ident in self.tasks and self.tasks[ident].agent == agent, "wrong assigned agent")
            for task in self.tasks.values():
                if task.agent == agent and (not ident or task.id == ident):
                    if self.readiness(db, task, rows) == "ready":
                        attempt = uuid.uuid4().hex
                        self.change(db, parent, "claim", task.id, attempt)
                        return task, attempt
        return None

    def finish(self, ident, attempt, outcome, digest):
        with self.session() as (db, parent):
            value = f"{outcome}:{digest}"
            if ["finish", ident, attempt, value] not in [event[:4] for event in self.history(db)]:
                self.change(db, parent, "finish", ident, attempt, value)
            return self.rows(db)[ident]

    def hold(self, ident, attempt):
        with self.session() as (db, parent):
            self.change(db, parent, "hold", ident, attempt)

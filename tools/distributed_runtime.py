"""Local coordinator, synthetic worker and collector for the SWSC runtime pilot."""

from __future__ import annotations

from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path
import os
import secrets
import sqlite3
import tempfile

import distributed_protocol as protocol
from distributed_edge import MIN_RESERVE, check_materialization, discover_worker
from distributed_journal import Authority, MAX_ANCHOR_BYTES
from distributed_protocol import require
import evidence_index as index

ACTIVE = ("Assigned", "Running", "Checkpointed")
REPLAYABLE = ("start", "checkpoint", "complete", "verify", "fail")
TERMINAL_RECEIPT_BYTES = 2048
COMMANDS = {
    "register": ("worker",),
    "retire": ("worker",),
    "dispatch": ("tokens",),
    "start": ("task", "lease"),
    "checkpoint": ("task", "lease", "offset", "value", "release"),
    "complete": ("task", "lease", "value", "artifact", "sces"),
    "verify": ("task", "artifact"),
    "fail": ("task", "lease", "retry", "reason"),
    "tick": (),
    "pause": ("paused",),
    "rotate": (),
}


class Worker:
    """Compute a bounded synthetic workload from an assignment and saved prefix."""

    def __init__(self, grant, manifest, public_key, *, workspace, reserve=MIN_RESERVE, authority_id=None):
        self.grant = protocol.validate_assignment(grant, manifest, public_key, authority_id)
        self.workspace = workspace
        self.reserve = reserve
        self.offset, self.value = self.grant["resume"]["offset"], self.grant["resume"]["value"]

    def advance(self, steps):
        require(protocol.positive(steps, 65_536), "invalid step budget")
        task = self.grant["spec"]
        check_materialization(self.workspace, task["staging_bytes"], reserve=self.reserve)
        end = min(self.offset + steps, task["steps"])
        self.value += sum(task["seed"] + step for step in range(self.offset, end))
        self.offset = end
        return {"offset": end, "value": self.value}

    def completed(self, sces=None):
        require(self.offset == self.grant["spec"]["steps"], "worker has not finished")
        artifact = protocol.result_identity(self.grant["task"], self.value)
        return {"task": self.grant["task"], "lease": self.grant["lease"], "value": self.value,
                "artifact": artifact, "sces": sces}


class Schedule:
    """Projection of one bounded, serialized coordinator journal."""

    def __init__(self, manifest, authority_id):
        protocol.validate_manifest(manifest)
        self.manifest = manifest
        self.manifest_sha256 = index.sha256(index.canonical(manifest))
        self.authority_id = authority_id
        self.workers = {}
        self.offline = set()
        self.tasks = {
            protocol.task_identity(manifest["plan_sha256"], task): {
                "spec": task, "state": "Pending", "active": None, "attempts": {},
                "resume": {"offset": 0, "value": 0}, "candidate": None, "observations": {},
                "completed_worker": None,
            }
            for task in manifest["tasks"]
        }
        self.policy = manifest["policy"]
        self.now = 0
        self.paused = False

    def expire(self):
        changed = False
        for task in self.tasks.values():
            lease = task["active"]
            if lease is not None and self.now >= task["attempts"][lease]["expires"]:
                self.offline.add(task["attempts"][lease]["worker"])
                self.retry(task)
                changed = True
        return changed

    def retry(self, task, allowed=True):
        task["active"] = None
        if not allowed or len(task["attempts"]) >= self.policy["max_attempts"]:
            task["state"] = "Failed"
        else:
            task["state"] = "Checkpointed" if task["resume"]["offset"] else "Pending"

    def register(self, worker):
        protocol.validate_worker(worker)
        ident = worker["id"]
        old = self.workers.get(ident)
        changed = old != worker or ident in self.offline
        require(old is not None or len(self.workers) < protocol.MAX_WORKERS, "worker limit reached")
        if old is not None and old != worker:
            require(all(self.work_owner(t) != ident for t in self.tasks.values()),
                    "worker has unsettled work")
        self.workers[ident] = worker
        self.offline.discard(ident)
        return changed

    @staticmethod
    def work_owner(task):
        if task["state"] == "Completed":
            return task["completed_worker"]
        lease = task["active"]
        return task["attempts"][lease]["worker"] if lease is not None else None

    def dispatch(self, tokens):
        require(isinstance(tokens, list) and len(tokens) == self.policy["max_in_flight"]
                and all(index.is_hex(token) for token in tokens), "invalid lease tokens")
        used = {lease for task in self.tasks.values() for lease in task["attempts"]}
        require(len(set(tokens)) == len(tokens) and not used.intersection(tokens), "lease token reused")
        if self.paused:
            return []
        # Completed work holds a slot in the global window until independently reviewed.
        outstanding = sum(t["active"] is not None or t["state"] == "Completed"
                          for t in self.tasks.values())
        budgets = {ident: [0, 0, 0] for ident in self.workers}
        for task in self.tasks.values():
            owner = self.work_owner(task)
            if owner is not None:
                load = budgets[owner]
                load[1] += task["spec"]["staging_bytes"]
                if task["active"] is not None:
                    load[0] += 1
                    load[2] += self.remaining_weight(task)
        waiting = [(ident, task) for ident, task in self.tasks.items()
                   if task["active"] is None and task["state"] in ("Pending", "Checkpointed")]
        waiting.sort(key=lambda row: (-self.remaining_weight(row[1]), row[0]))
        grants = []
        for ident, task in waiting:
            if outstanding == self.policy["max_in_flight"]:
                break
            spec, weight = task["spec"], self.remaining_weight(task)
            choices = []
            for name, worker in self.workers.items():
                slots, staging, assigned_weight = budgets[name]
                if (name not in self.offline and spec["capability"] in worker["capabilities"]
                        and slots < worker["slots"]
                        and staging + spec["staging_bytes"] <= worker["staging_bytes"]):
                    choices.append((Fraction(assigned_weight + weight, worker["speed"]), name))
            if not choices:
                continue
            _, worker = min(choices)
            token = tokens[len(grants)]
            expires = self.now + self.policy["lease_seconds"]
            task["attempts"][token] = {"worker": worker, "expires": expires, "started": False}
            task["state"], task["active"] = "Assigned", token
            load = budgets[worker]
            load[0] += 1
            load[1] += spec["staging_bytes"]
            load[2] += weight
            outstanding += 1
            grants.append(protocol.message("assignment", plan_sha256=self.manifest["plan_sha256"],
                                           manifest_sha256=self.manifest_sha256,
                                           authority_id=self.authority_id,
                                           task=ident, worker=worker, lease=token, expires=expires,
                                           attempt=len(task["attempts"]), spec=spec, resume=task["resume"]))
        return grants

    @staticmethod
    def remaining_weight(task):
        spec = task["spec"]
        steps = spec["steps"]
        return max(1, (spec["weight"] * (steps - task["resume"]["offset"]) + steps - 1) // steps)

    def apply(self, now, kind, body):
        require(index.is_uint(now, (1 << 63) - 3600) and now >= self.now, "coordinator clock regressed")
        require(isinstance(kind, str) and kind in COMMANDS, "unknown runtime command")
        index.keys(body, COMMANDS[kind], kind)
        self.now = now
        expired = self.expire()
        if kind == "dispatch":
            grants = self.dispatch(body["tokens"])
            return grants, expired or bool(grants)
        if kind == "register":
            changed = self.register(body["worker"])
            return "Registered", changed or expired
        if kind == "retire":
            worker = body["worker"]
            require(protocol.label(worker) and worker in self.workers, "unknown worker")
            changed = worker not in self.offline
            self.offline.add(worker)
            return "Retired", changed or expired
        if kind == "pause":
            require(type(body["paused"]) is bool, "invalid pause flag")
            changed = self.paused != body["paused"]
            self.paused = body["paused"]
            return ("Paused" if self.paused else "Resumed"), changed or expired
        if kind == "tick":
            return "Tick", expired
        if kind == "rotate":
            return "Rotated", True
        ident = body["task"]
        require(index.is_hex(ident) and ident in self.tasks, "unknown task identity")
        task = self.tasks[ident]
        if kind == "verify":
            changed = task["state"] == "Completed"
            return self.verify(task, body["artifact"]), changed or expired
        lease = body["lease"]
        require(index.is_hex(lease) and lease in task["attempts"], "unknown lease")
        if kind == "complete" and task["active"] != lease:
            require(task["attempts"][lease]["started"], "unused lease cannot report a result")
            outcome, changed = self.complete(ident, task, body, active=False)
            return outcome, changed or expired
        require(task["active"] == lease and task["state"] in ACTIVE, "lease expired or fenced")
        if kind == "start":
            require(task["state"] == "Assigned", "task is already started")
            task["attempts"][lease]["started"] = True
            task["state"] = "Running"
        elif kind == "fail":
            require(type(body["retry"]) is bool and body["reason"] in
                    ("interrupted", "worker-error", "resource-limit"), "invalid failure receipt")
            self.retry(task, allowed=body["retry"])
        else:
            require(task["state"] in ("Running", "Checkpointed"), "task must start before reporting progress")
            if kind == "complete":
                outcome, _ = self.complete(ident, task, body, active=True)
                return outcome, True
            self.checkpoint(task, lease, body)
        return task["state"], True

    def checkpoint(self, task, lease, body):
        offset, value, release = body["offset"], body["value"], body["release"]
        spec = task["spec"]
        require(type(release) is bool and index.is_uint(offset, spec["steps"] + 1)
                and offset >= task["resume"]["offset"] and index.is_uint(value)
                and value == protocol.expected_progress(spec, offset), "invalid checkpoint prefix")
        progressed = offset > task["resume"]["offset"]
        require(progressed or release, "heartbeat requires progress")
        task["resume"] = {"offset": offset, "value": value}
        task["state"] = "Checkpointed"
        if release:
            self.retry(task)
        else:
            task["attempts"][lease]["expires"] = self.now + self.policy["lease_seconds"]

    def complete(self, ident, task, body, *, active):
        artifact = body["artifact"]
        require(index.is_uint(body["value"]) and index.is_uint(artifact.get("bytes") if
                isinstance(artifact, dict) else None)
                and artifact == protocol.result_identity(ident, body["value"]), "invalid result pin")
        protocol.validate_reference(body["sces"])
        digest = artifact["sha256"]
        candidate = {"artifact": artifact, "value": body["value"], "sces": body["sces"]}
        changed = digest not in task["observations"]
        task["observations"].setdefault(digest, candidate)
        if len(task["observations"]) > 1:
            task["active"], task["state"] = None, "Quarantined"
        elif active:
            task["completed_worker"] = task["attempts"][body["lease"]]["worker"]
            task["active"], task["state"], task["candidate"] = None, "Completed", candidate
        return (task["state"] if active or task["state"] == "Quarantined" else "Stale"), changed or active

    def terminal_budget(self):
        # Assigned needs start, completion and verification. A running
        # lease can finish in two receipts, and a candidate needs one.
        return sum(3 if task["state"] == "Assigned" else
                   2 if task["active"] is not None else int(task["state"] == "Completed")
                   for task in self.tasks.values())

    @staticmethod
    def verify(task, artifact):
        candidate = task["candidate"]
        require(task["state"] in ("Completed", "Verified")
                and index.canonical(candidate["artifact"]) == index.canonical(artifact),
                "no matching completed candidate")
        if candidate["value"] != protocol.expected_progress(task["spec"], task["spec"]["steps"]):
            task["state"] = "Quarantined"
        else:
            task["state"] = "Verified"
        return task["state"]

    def status(self):
        return {
            "paused": self.paused,
            "workers": {name: name not in self.offline for name in self.workers},
            "tasks": {
                name: {"state": task["state"], "attempts": len(task["attempts"]),
                       "resume": task["resume"], "observed_sha256": sorted(task["observations"])}
                for name, task in self.tasks.items()
            },
            "deliveries": {name: task["candidate"]["artifact"] for name, task in self.tasks.items()
                           if task["state"] == "Verified"},
        }


class Coordinator:
    """Project a separately held, authenticated journal into a local SQLite cache."""

    def __init__(self, database, *, authority, public_key, private_key=None):
        path = Path(database)
        self.path = index.index_path(path.parent.resolve(strict=True) / path.name)
        self.authority = Authority(authority, public_key)
        self.public_key = public_key
        self.private_key = private_key
        require(self.path.parent != self.authority.path.parent,
                "runtime cache and external authority must be separate")
        if self.path.exists() and self.authority.path.exists():
            require(not self.path.samefile(self.authority.path),
                    "runtime cache cannot alias the external authority")

    @classmethod
    def create(cls, database, manifest, *, authority, private_key):
        protocol.validate_manifest(manifest)
        coordinator = cls(database, authority=authority, public_key=private_key.public_key(),
                          private_key=private_key)
        require(not os.path.lexists(coordinator.path), "runtime cache already exists")
        Authority.create(authority, manifest, private_key)
        with coordinator.authority.session() as db:
            manifest, journal, anchor = coordinator.authority.read(db)
            coordinator._install_cache(manifest, journal, anchor)
        return coordinator

    def _install_cache(self, manifest, active, anchor):
        with tempfile.TemporaryDirectory(prefix=".swsc-runtime-", dir=self.path.parent) as directory:
            staging = Path(directory) / "runtime.sqlite"
            fd = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with index.connection(staging) as db, index.transaction(db, write=True):
                db.execute("CREATE TABLE manifest (data BLOB NOT NULL)")
                db.execute("CREATE TABLE anchor (data BLOB NOT NULL)")
                db.execute("CREATE TABLE journal (seq INTEGER PRIMARY KEY, data BLOB NOT NULL)")
                db.execute("INSERT INTO manifest VALUES (?)", (index.canonical(manifest),))
                db.execute("INSERT INTO anchor VALUES (?)", (index.canonical(anchor),))
                self._update_cache(db, active, anchor)
            os.link(staging, self.path, follow_symlinks=False)
            index.sync_parent(self.path)

    @staticmethod
    def _update_cache(db, active, anchor):
        db.execute("UPDATE anchor SET data=?", (index.canonical(anchor),))
        db.execute("DELETE FROM journal")
        db.executemany("INSERT INTO journal VALUES (?, ?)",
                       enumerate(active, anchor["seq"] - len(active) + 1))

    @staticmethod
    def active_entries(journal, epoch):
        active = []
        for raw in reversed(journal):
            event = index.json_obj(raw)
            if event["epoch"] != epoch:
                break
            active.append(raw)
        return active[::-1]

    @staticmethod
    def confirm_cache(db, manifest, active, anchor):
        diagnostic = "runtime cache differs from the latest external anchor; recover before use"
        for table, value in (("manifest", manifest), ("anchor", anchor)):
            # The table names are fixed here. Check length before materializing a BLOB.
            raw = index.canonical(value)
            meta = db.execute(f"SELECT typeof(data), length(data) FROM {table} LIMIT 2").fetchall()
            require(meta == [("blob", len(raw))], diagnostic)
            require(db.execute(f"SELECT data FROM {table}").fetchone()[0] == raw, diagnostic)
        rows = db.execute("SELECT seq, typeof(data), length(data) FROM journal ORDER BY seq LIMIT ?",
                          (protocol.MAX_EVENTS + 1,)).fetchall()
        first = anchor["seq"] - len(active) + 1
        require(rows == [(seq, "blob", len(raw)) for seq, raw in enumerate(active, first)], diagnostic)
        require([raw for (raw,) in db.execute("SELECT data FROM journal ORDER BY seq")] == active, diagnostic)

    @classmethod
    def recover(cls, database, raw, *, authority, public_key, known_anchor, private_key=None):
        require(isinstance(raw, bytes) and len(raw) <= protocol.MAX_SNAPSHOT,
                "runtime checkpoint exceeds byte limit")
        protocol.decode(raw, "runtime-checkpoint", ("manifest", "anchor", "active"))
        coordinator = cls(database, authority=authority, public_key=public_key, private_key=private_key)
        require(known_anchor is not None, "independently retained latest anchor is required for recovery")
        trusted = coordinator.authority.verify_anchor(known_anchor)
        if os.path.lexists(coordinator.path):
            # Keep the cache write lock across the authority comparison and repair.
            with ExitStack() as stack:
                try:
                    cache = stack.enter_context(index.connection(coordinator.path))
                    stack.enter_context(index.transaction(cache, write=True))
                    cache.execute("SELECT name FROM sqlite_schema LIMIT 1").fetchone()
                except sqlite3.DatabaseError as error:
                    raise ValueError("runtime cache is unreadable; recover into a new database") from error
                coordinator._restore_checkpoint(raw, trusted, cache)
        else:
            coordinator._restore_checkpoint(raw, trusted)
        return coordinator

    def _local_recovery_anchor(self, cache, manifest):
        diagnostic = "runtime cache anchor is unreadable; recover into a new database"
        try:
            metadata = cache.execute("SELECT typeof(data), length(data) FROM anchor LIMIT 2").fetchall()
            require(len(metadata) == 1 and metadata[0][0] == "blob"
                    and 0 < metadata[0][1] <= MAX_ANCHOR_BYTES, diagnostic)
            known = self.authority.verify_anchor(cache.execute("SELECT data FROM anchor").fetchone()[0])
        except (sqlite3.DatabaseError, ValueError) as error:
            raise ValueError(diagnostic) from error
        encoded = index.canonical(manifest)
        metadata = cache.execute("SELECT typeof(data), length(data) FROM manifest LIMIT 2").fetchall()
        require(metadata == [("blob", len(encoded))]
                and cache.execute("SELECT data FROM manifest").fetchone()[0] == encoded,
                "runtime cache manifest differs; recover into a new database")
        return known

    def _restore_checkpoint(self, raw, trusted, cache=None):
        with self.authority.session(write=True) as db:
            manifest, journal, anchor = self.authority.read(db)
            self.authority.confirm_recovery_tip(db, trusted, anchor)
            if cache is not None:
                self.authority.require_extension(db, self._local_recovery_anchor(cache, manifest), anchor)
            active = self.active_entries(journal, anchor["epoch"])
            require(raw == self.checkpoint_bytes(manifest, active, anchor),
                    "checkpoint is not the latest external anchor")
            self.replay(manifest, journal, anchor)
            if cache is None:
                self._install_cache(manifest, active, anchor)
            else:
                self._update_cache(cache, active, anchor)

    @staticmethod
    def checkpoint_bytes(manifest, active, anchor):
        raw = index.canonical(protocol.message("runtime-checkpoint", manifest=manifest, anchor=anchor,
                                                active=[index.json_obj(event) for event in active]))
        require(len(raw) <= protocol.MAX_SNAPSHOT, "runtime checkpoint exceeds byte limit")
        return raw

    @classmethod
    def authority_checkpoint(cls, authority, public_key, *, known_anchor):
        """Export a checkpoint only for an independently established authority tip."""
        external = Authority(authority, public_key)
        require(known_anchor is not None, "independently retained latest anchor is required for recovery")
        trusted = external.verify_anchor(known_anchor)
        # Opening writable lets SQLite roll back a hot journal before exporting
        # the last committed authority tip. No receipt is generated here.
        with external.session(write=True) as db:
            manifest, journal, anchor = external.read(db)
            external.confirm_recovery_tip(db, trusted, anchor)
            return cls.checkpoint_bytes(manifest, cls.active_entries(journal, anchor["epoch"]), anchor)

    def replay(self, manifest, journal, anchor):
        schedule = Schedule(manifest, anchor["authority_id"])
        replays = {}
        for raw in journal:
            event = index.json_obj(raw)
            command, body = event["command"], event["body"]
            outcome, changed = schedule.apply(event["time"], command, body)
            recorded = event["outcome"]
            if command == "dispatch":
                require(isinstance(recorded, list), "invalid dispatch receipt")
                recorded = [protocol.verify(self.public_key, grant) for grant in recorded]
            require(changed and index.canonical(outcome) == index.canonical(recorded),
                    "runtime replay differs from the authenticated receipt")
            if command in REPLAYABLE:
                key = (command, index.canonical(body))
                require(key not in replays, "duplicate runtime receipt")
                replays[key] = event["seq"]
        return schedule, replays

    @staticmethod
    def no_change(outcome):
        return protocol.message("observation", changed=False, outcome=outcome)

    def plan_receipt(self, now, command, body, schedule, replays, anchor, active):
        require(index.is_uint(now, (1 << 63) - 3600) and now >= schedule.now, "coordinator clock regressed")
        if command == "dispatch":
            index.keys(body, (), "dispatch request")
            body = {"tokens": [secrets.token_hex(32) for _ in range(schedule.policy["max_in_flight"])]}
        body_bytes = index.canonical(body)
        require(len(body_bytes) <= protocol.MAX_RECEIPT, "runtime command budget exceeded")
        historical = replays.get((command, body_bytes))
        if historical is not None:
            task = schedule.tasks[body["task"]]
            lease = body.get("lease")
            active_lease = (lease is not None and task["active"] == lease
                            and now < task["attempts"][lease]["expires"])
            return protocol.message("replay", outcome="Replay", historical_seq=historical,
                                    current_state=task["state"], lease_active=active_lease,
                                    deliverable=False), False

        rotate = command == "rotate"
        if rotate and (not active or (len(active) == 1 and index.json_obj(active[0])["command"] == "rotate")):
            index.keys(body, (), "rotate request")
            return self.no_change("Unchanged"), False
        outcome, changed = schedule.apply(now, command, body)
        if not changed:
            return self.no_change(outcome), False
        require(self.private_key is not None, "a trusted coordinator signing key is required")
        if command == "dispatch":
            outcome = [protocol.sign(self.private_key, grant) for grant in outcome]
        receipt = protocol.message("receipt", seq=anchor["seq"] + 1, epoch=anchor["epoch"] + int(rotate),
                                   previous=anchor["tip_sha256"], time=now, command=command,
                                   body=body, outcome=outcome)
        encoded = index.canonical(receipt)
        require(len(encoded) <= protocol.MAX_RECEIPT, "runtime receipt budget exceeded")
        window = [] if rotate else active
        reserve = schedule.terminal_budget()
        require(len(window) + 1 + reserve <= protocol.MAX_EVENTS
                and sum(map(len, window)) + len(encoded) + reserve * TERMINAL_RECEIPT_BYTES
                <= protocol.MAX_SNAPSHOT - protocol.MAX_RECEIPT,
                "journal capacity reserved for active work; rotate before continuing")
        return receipt, True

    def submit(self, now, command, /, **body):
        """Commit at the authority before advancing the local cache or releasing a grant."""
        require(isinstance(command, str) and command in COMMANDS, "unknown runtime command")
        with index.connection(self.path) as cache, index.transaction(cache, write=True):
            with self.authority.session(write=True) as db:
                manifest, journal, anchor = self.authority.read(db)
                active = self.active_entries(journal, anchor["epoch"])
                self.confirm_cache(cache, manifest, active, anchor)
                schedule, replays = self.replay(manifest, journal, anchor)
                outcome, changed = self.plan_receipt(now, command, body, schedule, replays, anchor, active)
                if not changed:
                    return outcome
                advanced = self.authority.append(db, outcome, anchor, self.private_key)
            # If this transaction is interrupted, the authoritative position has
            # already advanced. The next open refuses the stale cache until recovery.
            if advanced["epoch"] != anchor["epoch"]:
                cache.execute("DELETE FROM journal")
            cache.execute("INSERT INTO journal VALUES (?, ?)", (advanced["seq"], index.canonical(outcome)))
            cache.execute("UPDATE anchor SET data=?", (index.canonical(advanced),))
            return outcome

    def projection(self):
        with index.connection(self.path, read_only=True) as cache, index.transaction(cache, write=False):
            with self.authority.session() as db:
                manifest, journal, anchor = self.authority.read(db)
                active = self.active_entries(journal, anchor["epoch"])
                self.confirm_cache(cache, manifest, active, anchor)
                schedule, _ = self.replay(manifest, journal, anchor)
                return manifest, active, anchor, schedule

    def checkpoint(self):
        manifest, active, anchor, _ = self.projection()
        return self.checkpoint_bytes(manifest, active, anchor)

    def status(self):
        _, active, anchor, schedule = self.projection()
        return {**schedule.status(), "anchor": anchor, "active_receipts": len(active)}


class Collector:
    """Recompute the synthetic result independently before making it eligible."""

    def __init__(self, coordinator):
        self.coordinator = coordinator

    def verify(self, now, task, artifact):
        return self.coordinator.submit(now, "verify", task=task, artifact=artifact)

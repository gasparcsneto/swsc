"""Local coordinator, synthetic worker and collector for the SWSC runtime pilot."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import os
import secrets
import shutil
import tempfile

import distributed_protocol as protocol
from distributed_protocol import require
import evidence_index as index

ACTIVE = ("Assigned", "Running", "Checkpointed")
REPLAYABLE = ("start", "checkpoint", "complete", "verify", "fail")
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
}


def discover_worker(worker_id, workspace, *, slots=1, speed=1, reserve=0):
    """Report local free staging capacity after the reserve, with an explicit slot limit."""
    require(index.is_uint(reserve) and protocol.positive(slots, 8), "invalid local capacity limits")
    profile = {
        "id": worker_id, "capabilities": ["synthetic"],
        "slots": min(slots, os.cpu_count() or 1),
        "speed": speed,
        "staging_bytes": min(protocol.MAX_STAGING_BYTES, shutil.disk_usage(workspace).free - reserve),
    }
    protocol.validate_worker(profile)
    return profile


class Worker:
    """Compute a bounded synthetic workload from an assignment and saved prefix."""

    def __init__(self, grant):
        protocol.validate_assignment(grant)
        self.grant = grant
        self.offset, self.value = grant["resume"]["offset"], grant["resume"]["value"]

    def advance(self, steps):
        require(protocol.positive(steps, 65_536), "invalid step budget")
        task = self.grant["spec"]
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

    def __init__(self, manifest):
        protocol.validate_manifest(manifest)
        self.manifest = manifest
        self.workers = {}
        self.offline = set()
        self.tasks = {
            protocol.task_identity(manifest["plan_sha256"], task): {
                "spec": task, "state": "Pending", "active": None, "attempts": {},
                "resume": {"offset": 0, "value": 0}, "candidate": None, "observations": {},
            }
            for task in manifest["tasks"]
        }
        self.policy = manifest["policy"]
        self.now = 0
        self.paused = False

    def expire(self):
        for task in self.tasks.values():
            lease = task["active"]
            if lease is not None and self.now >= task["attempts"][lease]["expires"]:
                self.offline.add(task["attempts"][lease]["worker"])
                self.retry(task)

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
        require(old is not None or len(self.workers) < protocol.MAX_WORKERS, "worker limit reached")
        if old is not None and old != worker:
            require(all(t["active"] is None or t["attempts"][t["active"]]["worker"] != ident
                        for t in self.tasks.values()), "worker has active leases")
        self.workers[ident] = worker
        self.offline.discard(ident)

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
            if task["active"] is not None:
                worker = task["attempts"][task["active"]]["worker"]
                load = budgets[worker]
                load[0] += 1
                load[1] += task["spec"]["staging_bytes"]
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
        self.expire()
        if kind == "dispatch":
            return self.dispatch(body["tokens"])
        if kind == "register":
            self.register(body["worker"])
            return "Registered"
        if kind == "retire":
            worker = body["worker"]
            require(protocol.label(worker) and worker in self.workers, "unknown worker")
            self.offline.add(worker)
            return "Retired"
        if kind == "pause":
            require(type(body["paused"]) is bool, "invalid pause flag")
            self.paused = body["paused"]
            return "Paused" if self.paused else "Resumed"
        if kind == "tick":
            return "Tick"
        ident = body["task"]
        require(index.is_hex(ident) and ident in self.tasks, "unknown task identity")
        task = self.tasks[ident]
        if kind == "verify":
            return self.verify(task, body["artifact"])
        lease = body["lease"]
        require(index.is_hex(lease) and lease in task["attempts"], "unknown lease")
        if kind == "complete" and task["active"] != lease:
            require(task["attempts"][lease]["started"], "unused lease cannot report a result")
            return self.complete(ident, task, body, active=False)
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
                return self.complete(ident, task, body, active=True)
            self.checkpoint(task, lease, body)
        return task["state"]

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
        task["observations"].setdefault(digest, candidate)
        if len(task["observations"]) > 1:
            task["active"], task["state"] = None, "Quarantined"
        elif active:
            task["active"], task["state"], task["candidate"] = None, "Completed", candidate
        return task["state"] if active or task["state"] == "Quarantined" else "Stale"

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
    """One coordinator authority, with SQLite as a local cache of a portable journal."""

    def __init__(self, database):
        path = Path(database)
        self.path = index.index_path(path.parent.resolve(strict=True) / path.name)

    @classmethod
    def create(cls, database, manifest):
        protocol.validate_manifest(manifest)
        return cls._install(database, manifest, ())

    @classmethod
    def _install(cls, database, manifest, journal):
        coordinator = cls(database)
        with tempfile.TemporaryDirectory(prefix=".swsc-runtime-", dir=coordinator.path.parent) as directory:
            staging = Path(directory) / "runtime.sqlite"
            fd = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with index.connection(staging) as db, index.transaction(db, write=True):
                db.execute("CREATE TABLE manifest (data BLOB NOT NULL)")
                db.execute("CREATE TABLE journal (seq INTEGER PRIMARY KEY, data BLOB NOT NULL)")
                db.execute("INSERT INTO manifest VALUES (?)", (index.canonical(manifest),))
                db.executemany("INSERT INTO journal VALUES (?, ?)", enumerate(journal, 1))
            os.link(staging, coordinator.path, follow_symlinks=False)
            index.sync_parent(coordinator.path)
        return coordinator

    @classmethod
    def recover(cls, database, raw, expected_sha256):
        require(isinstance(raw, bytes) and len(raw) <= protocol.MAX_SNAPSHOT
                and index.is_hex(expected_sha256) and index.sha256(raw) == expected_sha256,
                "external runtime checkpoint SHA-256 mismatch")
        snapshot = protocol.decode(raw, "runtime-checkpoint", ("manifest", "journal"))
        journal = snapshot["journal"]
        require(isinstance(journal, list) and len(journal) <= protocol.MAX_EVENTS, "journal limit exceeded")
        entries = [index.canonical(event) for event in journal]
        cls.replay(snapshot["manifest"], entries)
        return cls._install(database, snapshot["manifest"], entries)

    @staticmethod
    def replay(manifest, entries):
        schedule = Schedule(manifest)
        require(sum(map(len, entries)) <= protocol.MAX_SNAPSHOT - protocol.MAX_RECEIPT,
                "runtime journal exceeds size limit")
        anchor = index.sha256(index.canonical(manifest))
        replays = {}
        for seq, raw in enumerate(entries, 1):
            require(isinstance(raw, bytes) and len(raw) <= protocol.MAX_RECEIPT, "invalid receipt size")
            event = protocol.decode(raw, "receipt", ("seq", "previous", "time", "command", "body", "outcome"))
            require(type(event["seq"]) is int and event["seq"] == seq and event["previous"] == anchor,
                    "broken runtime receipt chain")
            outcome = schedule.apply(event["time"], event["command"], event["body"])
            require(index.canonical(outcome) == index.canonical(event["outcome"]), "runtime replay differs")
            anchor = index.sha256(raw)
            if event["command"] in REPLAYABLE:
                key = (event["command"], index.canonical(event["body"]))
                require(key not in replays, "duplicate runtime receipt")
                replays[key] = event
        return schedule, anchor, replays

    @staticmethod
    def read(db):
        manifest_meta = db.execute("SELECT typeof(data), length(data) FROM manifest LIMIT 2").fetchall()
        require(len(manifest_meta) == 1 and manifest_meta[0][0] == "blob"
                and 0 < manifest_meta[0][1] <= protocol.MAX_RECEIPT, "invalid manifest in runtime index")
        journal_meta = db.execute("SELECT seq, typeof(data), length(data) FROM journal ORDER BY seq LIMIT ?",
                                  (protocol.MAX_EVENTS + 1,)).fetchall()
        require(len(journal_meta) <= protocol.MAX_EVENTS, "journal limit exceeded")
        for expected, (sequence, data_type, size) in enumerate(journal_meta, 1):
            require(sequence == expected and data_type == "blob" and 0 < size <= protocol.MAX_RECEIPT,
                    "invalid receipt in runtime index")
        require(sum(size for _, _, size in journal_meta) <= protocol.MAX_SNAPSHOT - protocol.MAX_RECEIPT,
                "runtime journal exceeds size limit")
        manifest = index.json_obj(db.execute("SELECT data FROM manifest").fetchone()[0])
        entries = [row[0] for row in db.execute("SELECT data FROM journal ORDER BY seq")]
        return manifest, entries

    def submit(self, now, command, /, **body):
        """Apply an input atomically and return its chained receipt."""
        require(isinstance(command, str) and command in COMMANDS, "unknown runtime command")
        with index.connection(self.path) as db, index.transaction(db, write=True):
            manifest, entries = self.read(db)
            schedule, previous, replays = self.replay(manifest, entries)
            if command == "dispatch":
                index.keys(body, (), "dispatch request")
                body = {"tokens": [secrets.token_hex(32) for _ in range(schedule.policy["max_in_flight"])]}
            body_bytes = index.canonical(body)
            require(len(body_bytes) <= protocol.MAX_RECEIPT, "runtime command budget exceeded")
            key = (command, body_bytes)
            if key in replays:
                return replays[key]
            require(len(entries) < protocol.MAX_EVENTS, "journal limit reached")
            outcome = schedule.apply(now, command, body)
            receipt = protocol.message("receipt", seq=len(entries) + 1, previous=previous, time=now,
                                       command=command, body=body, outcome=outcome)
            raw = index.canonical(receipt)
            require(len(raw) <= protocol.MAX_RECEIPT
                    and sum(map(len, entries)) + len(raw) <= protocol.MAX_SNAPSHOT - protocol.MAX_RECEIPT,
                    "runtime receipt budget exceeded")
            db.execute("INSERT INTO journal VALUES (?, ?)", (receipt["seq"], raw))
            return receipt

    def checkpoint(self):
        with index.connection(self.path, read_only=True) as db, index.transaction(db, write=False):
            manifest, entries = self.read(db)
            self.replay(manifest, entries)
            raw = index.canonical(protocol.message("runtime-checkpoint", manifest=manifest,
                                                    journal=[index.json_obj(event) for event in entries]))
            require(len(raw) <= protocol.MAX_SNAPSHOT, "runtime checkpoint budget exceeded")
            return raw

    def status(self):
        with index.connection(self.path, read_only=True) as db, index.transaction(db, write=False):
            manifest, entries = self.read(db)
            schedule, _, _ = self.replay(manifest, entries)
            return schedule.status()


class Collector:
    """Recompute the synthetic result independently before making it eligible."""

    def __init__(self, coordinator):
        self.coordinator = coordinator

    def verify(self, now, task, artifact):
        return self.coordinator.submit(now, "verify", task=task, artifact=artifact)

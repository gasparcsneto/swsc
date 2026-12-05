"""Move an existing shared queue between equivalent, approved catalog revisions."""

from contextlib import closing, nullcontext
import fcntl
import hashlib
import json
import os
import sqlite3
import tempfile

from .catalog import SHA, git, load, load_catalog, require
from .evidence import load_scientific_evidence
from .ledger import Ledger, SCHEMA
from .runner import bounded_file
from .shared import Shared


def approved_tasks(repo, source, target):
    require(source != target and SHA.fullmatch(source) and SHA.fullmatch(target),
            "use two distinct full revision SHAs")
    tasks = load(repo, target)
    require(git(repo, "--no-replace-objects", "merge-base", "--is-ancestor",
                source, target, check=False).returncode == 0, "source is not an ancestor of target")
    old_tasks = load_catalog(repo, source)
    require(list(old_tasks.items()) == list(tasks.items()), "catalog or instructions differ")
    old_ledger = git(repo, "--no-replace-objects", "show", f"{source}:orchestrator/ledger.py").stdout
    new_ledger = git(repo, "--no-replace-objects", "show", f"{target}:orchestrator/ledger.py").stdout
    require(old_ledger == new_ledger, "queue replay implementation differs")
    require(load_scientific_evidence(repo, target, tasks)["status"] == "available",
            "reviewed scientific evidence is unavailable in target")
    return tasks


def check_quiescent(root, source, events, tasks):
    ledger = Ledger(root, source, tasks)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO tasks(id) VALUES (?)", ((ident,) for ident in tasks))
        for event in events:
            ledger.apply(db, event)
        require(ledger.meta(db, "paused") == "1", "pause the source queue before migration")
        require(all(row["state"] != "running" and row["reason"] != "cleanup_unconfirmed"
                    for row in ledger.rows(db).values()), "active or unconfirmed attempt; reconcile first")


def write_local(path, contents, *, archive=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".migration-", delete=False) as file:
        name = file.name
        try:
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            if archive:
                os.link(name, path)
            else:
                os.replace(name, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(name):
                os.unlink(name)


def validate_cache(db, local_revision, source, target, events):
    if db is None:
        return
    current = Ledger.meta(db, "revision")
    require(Ledger.meta(db, "mode") == "shared" and current in (source, target)
            and (local_revision == source or current == target), "local queue cache differs")
    local = Ledger.history(db)
    require(local == events[:len(local)], "local queue history differs from shared prefix")


def stage_candidate(remote, tip, target, events):
    ref = f"refs/swsc/orchestrator-migrations/{tip}/{target}"
    existing = git(remote.repo, "--no-replace-objects", "rev-parse", "--verify",
                   "--quiet", ref, check=False)
    if existing.returncode == 0:
        return existing.stdout.decode().strip()
    require(existing.returncode == 1, "could not read local migration candidate")
    candidate = remote.prepare(target, tip, events)
    git(remote.repo, "update-ref", ref, candidate, "0" * 40)
    return candidate


def migrate_state(root, remote, source, target, tip, tasks, *, publish=False, transition=None):
    require(all(SHA.fullmatch(sha) for sha in (source, target, tip)) and source != target
            and ((publish and transition is None) or (not publish and transition
                 and SHA.fullmatch(transition))), "pin source, target, queue tip and migration role")
    record_path = root / f"migration-{tip}.json"
    config_path = root / "config.json"
    backup = root / f"config.before-{source}.json"
    cache = root / "queue.sqlite"
    with (root / "queue.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raw = bounded_file(config_path, 4096)
        local = json.loads(raw)
        require(isinstance(local, dict) and local.get("shared") is True
                and local.get("revision") in (source, target), "use an existing shared configuration")
        previous = raw if local["revision"] == source else bounded_file(backup, 4096)
        require(json.loads(previous) == {**local, "revision": source}, "original configuration differs")
        if backup.exists() or backup.is_symlink():
            require(bounded_file(backup, 4096) == previous, "configuration archive differs")

        snapshot = remote.read_at(tip, queue_only=True)
        require(snapshot["revision"] == source, "queue tip does not belong to source revision")
        events = snapshot["events"]
        check_quiescent(root, source, events, tasks)
        current = remote.tip()
        require(current is not None, "shared queue branch is missing")

        require(not cache.is_symlink() and (not cache.exists() or cache.is_file()),
                "invalid local queue cache")
        connection = (closing(sqlite3.connect(f"{cache.as_uri()}?mode=rw", uri=True))
                      if cache.exists() else nullcontext(None))
        with connection as db:
            validate_cache(db, local["revision"], source, target, events)
            intent = {"source": source, "target": target, "source_tip": tip,
                      "role": "publish" if publish else "attach",
                      "original_config_sha256": hashlib.sha256(previous).hexdigest()}
            if record_path.exists() or record_path.is_symlink():
                stored = json.loads(bounded_file(record_path, 4096))
                require(isinstance(stored, dict), "invalid migration intent")
                candidate = stored.get("transition")
                confirmed = stored.get("confirmed")
                require(isinstance(candidate, str) and SHA.fullmatch(candidate)
                        and type(confirmed) is bool
                        and stored == {**intent, "transition": candidate, "confirmed": confirmed}
                        and (transition is None or transition == candidate), "migration intent differs")
            else:
                require(local["revision"] == source
                        and (db is None or Ledger.meta(db, "revision") == source),
                        "migration intent is missing")
                if publish:
                    require(current == tip, "source queue moved; do not publish")
                    candidate = stage_candidate(remote, tip, target, events)
                else:
                    candidate = transition
                    require(current == candidate, "published transition is not current")
                stored = None
                confirmed = False

            require(current in (tip, candidate), "shared queue diverged from migration intent")
            require(publish or current == candidate, "published transition is not current")
            require(remote.read_at(candidate, queue_only=True) == {**snapshot, "revision": target}
                    and remote.parents(candidate) == [tip], "transition changes queue history")
            if current == tip:
                require(not confirmed and local["revision"] == source
                        and (db is None or Ledger.meta(db, "revision") == source),
                        "shared queue regressed after local activation")

            if not backup.exists():
                write_local(backup, previous, archive=True)
            intent = {**intent, "transition": candidate}
            if stored is None:
                write_local(record_path, json.dumps({**intent, "confirmed": False}).encode(), archive=True)
            if current == tip:
                remote.publish(candidate, expected_parent=tip)
            require(remote.tip() == candidate, "shared queue moved; local activation stopped")
            if not confirmed:
                write_local(record_path, json.dumps({**intent, "confirmed": True}).encode())

            if db is not None and Ledger.meta(db, "revision") == source:
                with db:
                    db.execute("UPDATE meta SET value=? WHERE key='revision'", (target,))
            if local["revision"] == source:
                write_local(config_path, json.dumps({**local, "revision": target}).encode())

    return {"revision": target, "transition": candidate, "paused": True,
            "preserved_events": len(events)}


def migrate(repo, root, source, target, tip, *, publish, transition):
    tasks = approved_tasks(repo, source, target)
    return migrate_state(root, Shared(repo), source, target, tip, tasks,
                         publish=publish, transition=transition)

"""Move an existing shared queue between equivalent, approved catalog revisions."""

from contextlib import closing, nullcontext
import fcntl
import hashlib
import json
import os
import sqlite3
import tempfile

from .catalog import AGENTS, SHA, git, load, load_catalog, require
from .evidence import load_scientific_evidence
from .ledger import Ledger, SCHEMA
from .runner import bounded_file
from .shared import Shared


CONFIG_MAX_BYTES = 4096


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


def replay(db, ledger, events):
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO tasks(id) VALUES (?)", ((ident,) for ident in ledger.tasks))
    for event in events:
        ledger.apply(db, event)


def check_quiescent(ledger, events):
    with closing(sqlite3.connect(":memory:")) as db:
        replay(db, ledger, events)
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


def cache_schema(db):
    return [tuple(row) for row in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name")]


def validate_cache(db, local_revision, target, events, ledger):
    if db is None:
        return None
    source = ledger.revision
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(SCHEMA)
        require(cache_schema(db) == cache_schema(expected)
                and db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "invalid queue cache schema")
        meta = dict(db.execute("SELECT key,value FROM meta"))
        agents = {row[0] for row in db.execute("SELECT id FROM agents")}
        history = Ledger.history(db)
        db.row_factory = sqlite3.Row
        rows = Ledger.rows(db)
        # A failed old status can commit SCHEMA but roll back every row.
        if not meta and not agents and not rows and not history:
            return None
        current = meta.get("revision")
        require(meta.get("mode") == "shared" and current in (source, target)
                and (local_revision == source or current == target), "local queue cache differs")
        require(history == events[:len(history)], "local queue history differs from shared prefix")
        require([row[0] for row in db.execute("SELECT seq FROM events ORDER BY seq")]
                == list(range(1, len(history) + 1)), "local queue event sequence differs")
        replay(expected, ledger, history)
        expected_meta = {"revision": current, "mode": "shared", **dict(expected.execute(
            "SELECT key,value FROM meta"))}
        require(meta == expected_meta and agents == set(AGENTS) and rows == Ledger.rows(expected),
                "local queue projection differs from shared prefix")
        return current


def destination_config(raw, source, target):
    local = json.loads(raw)
    require(isinstance(local, dict) and local.get("shared") is True
            and local.get("revision") in (source, target), "use an existing shared configuration")
    encoded = json.dumps({**local, "revision": target}, ensure_ascii=False).encode("utf-8")
    require(len(encoded) <= CONFIG_MAX_BYTES, "destination configuration exceeds 4096 bytes")
    return local, encoded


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


def validate_transition(remote, candidate, tip, target, snapshot):
    require(remote.read_at(candidate, queue_only=True) == {**snapshot, "revision": target}
            and remote.parents(candidate) == [tip], "transition changes queue history")


def resume_intent(path, original, intent, publish, transition, current, unactivated):
    raw = bounded_file(path, 4096)
    stored = json.loads(raw)
    require(isinstance(stored, dict), "invalid migration intent")
    candidate, confirmed, role = (stored.get(key) for key in ("transition", "confirmed", "role"))
    previous = stored.get("superseded_sha256")
    ancestry = {} if previous is None else {"superseded_sha256": previous}
    require(isinstance(candidate, str) and SHA.fullmatch(candidate)
            and type(confirmed) is bool and role in ("publish", "attach")
            and stored == {**intent, **ancestry, "role": role, "transition": candidate,
                           "confirmed": confirmed}, "migration intent differs")
    if path != original:
        require(role == "attach" and hashlib.sha256(bounded_file(original, 4096)).hexdigest() == previous,
                "original publication intent differs")
    else:
        require(not ancestry, "unexpected reconciled migration intent")

    if role == ("publish" if publish else "attach") and (transition is None or transition == candidate):
        return candidate, confirmed, ancestry, None

    require(not publish and role == "publish" and not confirmed and candidate != transition
            and current == transition and unactivated,
            "migration intent differs")
    return transition, False, {"superseded_sha256": hashlib.sha256(raw).hexdigest()}, candidate


def migrate_state(root, remote, source, target, tip, tasks, *, publish=False, transition=None):
    require(all(SHA.fullmatch(sha) for sha in (source, target, tip)) and source != target
            and ((publish and transition is None) or (not publish and transition
                 and SHA.fullmatch(transition))), "pin source, target, queue tip and migration role")
    original = root / f"migration-{tip}.json"
    reconciliation = root / f"migration-{tip}.reconciled.json"
    config_path = root / "config.json"
    backup = root / f"config.before-{source}.json"
    cache = root / "queue.sqlite"
    # Validate before even creating a lock file and repeat under that lock.
    destination_config(bounded_file(config_path, CONFIG_MAX_BYTES), source, target)
    with (root / "queue.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raw = bounded_file(config_path, CONFIG_MAX_BYTES)
        local, encoded = destination_config(raw, source, target)
        previous = raw if local["revision"] == source else bounded_file(backup, CONFIG_MAX_BYTES)
        require(json.loads(previous) == {**local, "revision": source}, "original configuration differs")
        if backup.exists() or backup.is_symlink():
            require(bounded_file(backup, CONFIG_MAX_BYTES) == previous, "configuration archive differs")

        snapshot = remote.read_at(tip, queue_only=True)
        require(snapshot["revision"] == source, "queue tip does not belong to source revision")
        events = snapshot["events"]
        ledger = Ledger(root, source, tasks)
        check_quiescent(ledger, events)
        current = remote.tip()
        require(current is not None, "shared queue branch is missing")

        require(not cache.is_symlink() and (not cache.exists() or cache.is_file()),
                "invalid local queue cache")
        connection = (closing(sqlite3.connect(f"{cache.as_uri()}?mode=rw", uri=True))
                      if cache.exists() else nullcontext(None))
        with connection as db:
            cache_revision = validate_cache(db, local["revision"], target, events, ledger)
            unactivated = local["revision"] == source and cache_revision in (None, source)
            intent = {"source": source, "target": target, "source_tip": tip,
                      "original_config_sha256": hashlib.sha256(previous).hexdigest()}
            record_path = (reconciliation if reconciliation.exists() or reconciliation.is_symlink()
                           else original)
            has_intent = record_path.exists() or record_path.is_symlink()
            lost = None
            ancestry = {}
            if has_intent:
                candidate, confirmed, ancestry, lost = resume_intent(
                    record_path, original, intent, publish, transition, current, unactivated)
            else:
                require(unactivated, "migration intent is missing")
                if publish:
                    require(current == tip, "source queue moved; do not publish")
                    candidate = stage_candidate(remote, tip, target, events)
                else:
                    candidate = transition
                    require(current == candidate, "published transition is not current")
                confirmed = False

            require(current in (tip, candidate), "shared queue diverged from migration intent")
            require(publish or current == candidate, "published transition is not current")
            validate_transition(remote, candidate, tip, target, snapshot)
            if lost:
                validate_transition(remote, lost, tip, target, snapshot)
            if current == tip:
                require(not confirmed and unactivated, "shared queue regressed after local activation")

            if not backup.exists():
                write_local(backup, previous, archive=True)
            intent = {**intent, **ancestry, "role": "publish" if publish else "attach",
                      "transition": candidate}
            if lost:
                record_path = reconciliation
            if lost or not has_intent:
                write_local(record_path, json.dumps({**intent, "confirmed": False}).encode(), archive=True)
            if current == tip:
                remote.publish(candidate, expected_parent=tip)
            require(remote.tip() == candidate, "shared queue moved; local activation stopped")
            if not confirmed:
                write_local(record_path, json.dumps({**intent, "confirmed": True}).encode())

            if cache_revision == source:
                with db:
                    db.execute("UPDATE meta SET value=? WHERE key='revision'", (target,))
            if local["revision"] == source:
                write_local(config_path, encoded)

    return {"revision": target, "transition": candidate, "paused": True,
            "preserved_events": len(events)}


def migrate(repo, root, source, target, tip, *, publish, transition):
    destination_config(bounded_file(root / "config.json", CONFIG_MAX_BYTES), source, target)
    tasks = approved_tasks(repo, source, target)
    return migrate_state(root, Shared(repo), source, target, tip, tasks,
                         publish=publish, transition=transition)

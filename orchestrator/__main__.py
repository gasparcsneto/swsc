"""Run with python3 -m orchestrator."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys

from .catalog import AGENTS, ORIGIN, load, require
from .evidence import load_scientific_evidence
from .ledger import ATTEMPT, Ledger
from .migration import CONFIG_MAX_BYTES, migrate
from .runner import Codex, bounded_file, run_local
from .shared import Shared
from .supervision import Supervisor, attempt_guard


def output(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def make_parser():
    parser = argparse.ArgumentParser(prog="orchestrator")
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/swsc-orchestrator")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--revision", required=True)
    init.add_argument("--shared", action="store_true", help="coordinate public state via the GitHub queue branch")
    commands.add_parser("status")
    commands.add_parser("history")
    commands.add_parser("pause")
    commands.add_parser("resume")
    for name in ("approve", "cancel", "retry"):
        commands.add_parser(name).add_argument("id")
    run = commands.add_parser("run")
    run.add_argument("--agent", required=True, choices=AGENTS)
    run.add_argument("--confirm-included", action="store_true")
    run.add_argument("id", nargs="?")
    review = commands.add_parser("review")
    review.add_argument("id")
    review.add_argument("--reviewer", choices=AGENTS, required=True)
    review.add_argument("--verdict", choices=("accept", "reject"), required=True)
    review.add_argument("--evidence-sha256", required=True)
    record = commands.add_parser("record", help="import a saved local receipt or manual Cloud report")
    record.add_argument("file", type=Path)
    record.add_argument("--cloud-task")
    record.add_argument("--attempt")
    recover = commands.add_parser("recover", help="release an abandoned claim after reconciling the runner")
    recover.add_argument("id")
    recover.add_argument("--attempt", required=True)
    recover.add_argument("--confirmed-stopped", action="store_true", required=True)
    migration = commands.add_parser("migrate", help="move a paused shared queue to an equivalent revision")
    migration.add_argument("--from", dest="source", required=True)
    migration.add_argument("--to", dest="target", required=True)
    migration.add_argument("--queue-tip", required=True)
    role = migration.add_mutually_exclusive_group(required=True)
    role.add_argument("--publish", action="store_true", help="publish the fast-forward migration")
    role.add_argument("--transition", help="attach locally to this exact published migration commit")
    return parser


def execute(args, repo):
    root = args.state.expanduser()
    require(not root.is_symlink(), "state directory must be private and local")
    root = root.resolve()
    require(not root.is_relative_to(repo), "state must be outside the checkout")
    config = root / "config.json"
    if args.command == "init":
        tasks = load(repo, args.revision)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(stat.S_IMODE(root.stat().st_mode) == 0o700 and root.stat().st_uid == os.geteuid(),
                "state directory must be owned by the operator with mode 0700")
        with config.open("x", encoding="utf-8") as stream:
            json.dump({"revision": args.revision, "shared": args.shared}, stream)
        output({"revision": args.revision, "agents": AGENTS, "tasks": list(tasks), "shared": args.shared})
        return

    require(stat.S_IMODE(root.stat().st_mode) == 0o700 and root.stat().st_uid == os.geteuid(),
            "state directory must be owned by the operator with mode 0700")
    if args.command == "migrate":
        output(migrate(repo, root, args.source, args.target, args.queue_tip,
                       publish=args.publish, transition=args.transition))
        return
    local = json.loads(bounded_file(config, CONFIG_MAX_BYTES))
    revision = local["revision"]
    tasks = load(repo, revision)
    ledger = Ledger(root, revision, tasks, Shared(repo) if local["shared"] else None)
    cmd = args.command
    if cmd == "run":
        if args.agent != "cloud":
            require(args.confirm_included, "confirm allowance and billing controls with --confirm-included")
            output(run_local(ledger, args.agent, args.id, repo, Codex()) or {"status": "no_ready_task"})
            return
        claim = ledger.claim("cloud", args.id)
        if claim is None:
            output({"status": "no_ready_task"})
        else:
            task, attempt = claim
            url = f"{ORIGIN.removesuffix('.git')}/blob/{revision}/orchestrator/tasks/{task.id}.md"
            output({"status": "manual_cloud", "id": task.id, "attempt": attempt, "prompt_url": url,
                    "handoff": f"Use somente a instrução {url}, SHA-256 {task.prompt_sha256}. "
                               f"Tarefa {task.id}, tentativa {attempt}. Entregue somente relatório público sanitizado."})
        return

    if cmd == "record":
        if args.cloud_task:
            require(args.cloud_task in tasks and tasks[args.cloud_task].agent == "cloud" and args.attempt,
                    "manual report must match a Cloud task and attempt")
            raw = bounded_file(args.file, 1 << 20)
            require(raw.strip(), "empty manual report")
            report = root / "runs" / args.attempt
            require(ATTEMPT.fullmatch(args.attempt), "invalid attempt")
            with ledger.session() as (db, _):
                row = ledger.rows(db)[args.cloud_task]
                require(row["attempt"] == args.attempt and row["state"] == "running", "Cloud claim differs")
            report.mkdir(mode=0o700, parents=True, exist_ok=True)
            target = report / "report.md"
            try:
                with target.open("xb") as stream:
                    stream.write(raw)
            except FileExistsError:
                require(bounded_file(target, 1 << 20) == raw, "different report already preserved")
            ledger.finish(args.cloud_task, args.attempt, "ok", hashlib.sha256(raw).hexdigest())
        else:
            entry = json.loads(bounded_file(args.file, 4096))
            require(set(entry) == {"id", "attempt", "outcome", "sha256"}, "invalid receipt")
            require(ATTEMPT.fullmatch(entry["attempt"]), "invalid attempt")
            expected = root / "runs" / entry["attempt"] / "receipt.json"
            require(args.file.resolve() == expected, "use the local receipt saved by run")
            ledger.finish(entry["id"], entry["attempt"], entry["outcome"], entry["sha256"])
        return

    if cmd == "recover":
        require(args.id in tasks and ATTEMPT.fullmatch(args.attempt), "invalid recovery target")
        if tasks[args.id].agent != "cloud":
            path = root / "runs" / args.attempt
            with attempt_guard(path):
                Supervisor.verify_recovery(path)
                with ledger.session() as (db, parent):
                    ledger.change(db, parent, "reconcile", args.id, args.attempt)
        else:
            with ledger.session() as (db, parent):
                ledger.change(db, parent, "reconcile", args.id, args.attempt)
        return

    if cmd == "status":
        with ledger.session() as (db, _):
            rows = ledger.rows(db)
            status = {"revision": revision, "agents": AGENTS, "paused": ledger.meta(db, "paused") == "1",
                      "tasks": [{**row, "agent": tasks[key].agent, "depends": tasks[key].depends,
                                 "readiness": ledger.readiness(db, tasks[key], rows)}
                                for key, row in rows.items()]}
        status["scientific_evidence"] = load_scientific_evidence(repo, revision, tasks)
        output(status)
        return

    with ledger.session() as (db, parent):
        if cmd == "history":
            output(ledger.history(db))
        elif cmd in ("pause", "resume"):
            ledger.change(db, parent, cmd)
        elif cmd in ("approve", "retry", "cancel"):
            ledger.change(db, parent, cmd, args.id)
        elif cmd == "review":
            rows = ledger.rows(db)
            require(args.id in rows, "unknown task")
            ledger.change(db, parent, cmd, args.id, rows[args.id]["attempt"] or "",
                          f"{args.reviewer}:{args.verdict}:{args.evidence_sha256}")


def main():
    parser = make_parser()
    args = parser.parse_args()
    os.umask(0o077)
    try:
        execute(args, Path.cwd().resolve())
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"orchestrator: {error}\n")


if __name__ == "__main__":
    main()

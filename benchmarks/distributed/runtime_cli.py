#!/usr/bin/env python3
"""Exchange bounded SWSC synthetic-runtime messages as local JSON files."""

import argparse
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import distributed_protocol as protocol
from distributed_runtime import Coordinator, discover_worker, Worker
from evidence_index import canonical, read_limited, sha256


def read(path, limit):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 1)
        protocol.require(len(data) <= limit, "input exceeds protocol limit")
        return data
    path = Path(path)
    return read_limited(path.parent.resolve(strict=True), path.name, limit)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for action in ("init", "apply", "status", "snapshot", "recover"):
        command = commands.add_parser(action)
        command.add_argument("database")
        if action in ("init", "apply", "recover"):
            command.add_argument("input", help="JSON filename, or - for stdin")
        if action == "recover":
            command.add_argument("anchor_sha256")
    discover = commands.add_parser("discover")
    discover.add_argument("worker")
    discover.add_argument("workspace")
    discover.add_argument("--slots", type=int, default=1)
    discover.add_argument("--speed", type=int, default=1)
    discover.add_argument("--reserve", type=int, default=0)
    work = commands.add_parser("work")
    work.add_argument("assignment")
    work.add_argument("--steps", type=int, default=65_536)
    work.add_argument("--start", action="store_true")

    args = cli.parse_args()
    if args.action == "discover":
        profile = discover_worker(args.worker, args.workspace, slots=args.slots,
                                  speed=args.speed, reserve=args.reserve)
        return protocol.message("request", command="register", body={"worker": profile})
    if args.action == "work":
        grant = protocol.decode(read(args.assignment, protocol.MAX_RECEIPT), "assignment",
                                ("plan_sha256", "task", "worker", "lease", "expires", "attempt", "spec", "resume"))
        worker = Worker(grant)
        lease = {"task": grant["task"], "lease": grant["lease"]}
        if args.start:
            return protocol.message("request", command="start", body=lease)
        progress = worker.advance(args.steps)
        if progress["offset"] == grant["spec"]["steps"]:
            return protocol.message("request", command="complete", body=worker.completed())
        # A file-mode worker has no process state after this invocation.
        return protocol.message("request", command="checkpoint", body={**lease, **progress, "release": True})
    if args.action == "init":
        manifest = protocol.decode(read(args.input, protocol.MAX_RECEIPT), "manifest",
                                   ("plan_sha256", "tasks", "policy"))
        coordinator = Coordinator.create(args.database, manifest)
    elif args.action == "recover":
        coordinator = Coordinator.recover(args.database, read(args.input, protocol.MAX_SNAPSHOT),
                                          args.anchor_sha256)
    else:
        coordinator = Coordinator(args.database)
    if args.action == "apply":
        request = protocol.decode(read(args.input, protocol.MAX_RECEIPT), "request", ("command", "body"))
        protocol.require(isinstance(request["body"], dict), "invalid request body")
        return coordinator.submit(int(time.time()), request["command"], **request["body"])
    if args.action == "snapshot":
        data = coordinator.checkpoint()
        print(sha256(data), file=sys.stderr)
        return data
    return coordinator.status()


if __name__ == "__main__":
    try:
        result = main()
        sys.stdout.buffer.write(result if isinstance(result, bytes) else canonical(result))
    except (OSError, ValueError, sqlite3.Error) as error:
        raise SystemExit(f"SWSC runtime: {error}") from None

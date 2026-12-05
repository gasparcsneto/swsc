#!/usr/bin/env python3
"""Exchange bounded SWSC synthetic-runtime messages as local JSON files."""

import argparse
import os
from pathlib import Path
import sqlite3
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import distributed_protocol as protocol
from distributed_edge import MIN_RESERVE, discover_worker
from distributed_journal import MAX_ANCHOR_BYTES
from distributed_runtime import Coordinator, Worker
from distributed_witness import MAX_MESSAGE, RecoverySession, key_digest, read_message
from distributed_witness_store import TrustWitness
from evidence_index import canonical, opened_file, read_limited, sha256


def read(path, limit):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 1)
        protocol.require(len(data) <= limit, "input exceeds protocol limit")
        return data
    path = Path(path)
    return read_limited(path.parent.resolve(strict=True), path.name, limit)


def private_signer(path, public_key):
    path = Path(path)
    with opened_file(path.parent.resolve(strict=True), path.name) as stream:
        details = os.fstat(stream.fileno())
        protocol.require(details.st_uid == os.geteuid() and details.st_mode & 0o077 == 0
                         and details.st_size <= 4096, "expected a private owner-only signing key")
        data = stream.read(4097)
    protocol.require(len(data) <= 4096, "signing key exceeds byte limit")
    key = serialization.load_pem_private_key(data, password=None)
    protocol.require(isinstance(key, Ed25519PrivateKey)
                     and key.public_key().public_bytes_raw() == public_key.public_bytes_raw(),
                     "signing key differs from the trusted coordinator")
    return key


def trusted_key(path):
    key = serialization.load_pem_public_key(read(path, 4096))
    protocol.require(isinstance(key, Ed25519PublicKey), "expected a trusted Ed25519 public key")
    return key


def manifest_from(path):
    return protocol.decode(read(path, protocol.MAX_RECEIPT), "manifest", ("plan_sha256", "tasks", "policy"))


def authority_arguments(command, *, write=False):
    command.add_argument("--authority", required=True, help="SQLite authority outside the cache directory")
    command.add_argument("--public-key", required=True, help="pinned coordinator public key PEM")
    if write:
        command.add_argument("--private-key", required=True, help="private coordinator key PEM, mode 0600")


def witness_arguments(command):
    command.add_argument("--witness-public-key", required=True)
    command.add_argument("--witness-key-sha256", required=True, help="independently pinned raw public key digest")
    command.add_argument("--witness-id", required=True)


def state_pin_argument(command):
    command.add_argument("--witness-state-sha256", required=True, help="independently retained current state pin")


def witness_public_key(args):
    key = trusted_key(args.witness_public_key)
    protocol.require(key_digest(key) == args.witness_key_sha256, "witness key does not match the independent pin")
    return key


def recoverer_session(args):
    # A directory check is for accidental file mix-ups. It conveys no trust.
    location = Path(args.pending).resolve(strict=True)
    source_paths = (args.authority, args.database, args.input, args.confirmation)
    for source in source_paths:
        if source == "-":
            continue
        path = Path(source).resolve()
        protocol.require(not location.is_relative_to(path.parent),
                         "keep the pending challenge outside recovery input and cache directories")
        protocol.require(not path.exists() or not location.samefile(path),
                         "pending challenge cannot alias a recovery input")
    return RecoverySession.load(args.pending, args.witness_id, witness_public_key(args),
                                public_key_sha256=args.witness_key_sha256, state_sha256=args.witness_state_sha256)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for action in ("init", "apply", "status", "snapshot", "recover", "rotate"):
        command = commands.add_parser(action)
        command.add_argument("database")
        if action in ("init", "apply", "recover"):
            command.add_argument("input", help="JSON filename, or - for stdin")
        authority_arguments(command, write=action in ("init", "apply", "rotate"))
        if action == "recover":
            witness_arguments(command)
            state_pin_argument(command)
            command.add_argument("--pending", required=True, help="local pending challenge created by challenge")
            command.add_argument("--confirmation", required=True, help="signed response from the independent witness")
    candidate = commands.add_parser("candidate-snapshot", help="export untrusted recovery candidate bytes")
    authority_arguments(candidate)
    challenge = commands.add_parser("challenge", help="mint a fresh challenge in the recoverer's private workspace")
    challenge.add_argument("pending", help="new local pending challenge file")
    witness_arguments(challenge)
    state_pin_argument(challenge)
    for action in ("witness-init", "witness-observe", "witness-confirm"):
        command = commands.add_parser(action)
        command.add_argument("witness_database")
        command.add_argument("--public-key", required=True, help="pinned producer public key")
        command.add_argument("--witness-private-key", required=True)
        witness_arguments(command)
        if action != "witness-confirm":
            command.add_argument("--authority", required=True)
            command.add_argument("--observed-anchor", required=True, help="independently observed current producer tip")
        else:
            command.add_argument("challenge")
        if action != "witness-init":
            state_pin_argument(command)
    discover = commands.add_parser("discover")
    discover.add_argument("worker")
    discover.add_argument("workspace")
    discover.add_argument("--slots", type=int, default=1)
    discover.add_argument("--speed", type=int, default=1)
    discover.add_argument("--reserve", type=int, default=MIN_RESERVE)
    work = commands.add_parser("work")
    work.add_argument("assignment")
    work.add_argument("--manifest", required=True, help="trusted local manifest")
    work.add_argument("--public-key", required=True, help="pinned coordinator public key PEM")
    work.add_argument("--authority-id", required=True, help="authority ID pinned through a trusted channel")
    work.add_argument("--workspace", required=True)
    work.add_argument("--reserve", type=int, default=MIN_RESERVE)
    work.add_argument("--steps", type=int, default=65_536)
    work.add_argument("--start", action="store_true")

    args = cli.parse_args()
    if args.action == "discover":
        profile = discover_worker(args.worker, args.workspace, slots=args.slots,
                                  speed=args.speed, reserve=args.reserve)
        return protocol.message("request", command="register", body={"worker": profile})
    if args.action == "challenge":
        return RecoverySession.create(args.witness_id, witness_public_key(args),
                                      public_key_sha256=args.witness_key_sha256,
                                      state_sha256=args.witness_state_sha256, pending=args.pending).challenge
    public_key = trusted_key(args.public_key)
    if args.action.startswith("witness-"):
        signer = private_signer(args.witness_private_key, witness_public_key(args))
        options = (args.witness_database, args.witness_id, signer, public_key)
        if args.action == "witness-init":
            _, witnessed = TrustWitness.create(*options, args.authority,
                                               observed_anchor=read(args.observed_anchor, MAX_ANCHOR_BYTES))
            return witnessed
        store = TrustWitness(*options)
        if args.action == "witness-observe":
            return store.observe(args.authority, observed_anchor=read(args.observed_anchor, MAX_ANCHOR_BYTES),
                                 known_state_sha256=args.witness_state_sha256)
        return store.confirm(read_message(read(args.challenge, MAX_MESSAGE)),
                             known_state_sha256=args.witness_state_sha256)
    if args.action == "work":
        grant = protocol.decode(read(args.assignment, protocol.MAX_RECEIPT), "assignment",
                                ("plan_sha256", "manifest_sha256", "authority_id", "task", "worker",
                                 "lease", "expires", "attempt", "spec", "resume", "signature"))
        worker = Worker(grant, manifest_from(args.manifest), public_key, workspace=args.workspace,
                        reserve=args.reserve, authority_id=args.authority_id)
        protocol.require(int(time.time()) < worker.grant["expires"], "assignment lease expired")
        lease = {"task": grant["task"], "lease": grant["lease"]}
        if args.start:
            return protocol.message("request", command="start", body=lease)
        progress = worker.advance(args.steps)
        if progress["offset"] == grant["spec"]["steps"]:
            return protocol.message("request", command="complete", body=worker.completed())
        return protocol.message("request", command="checkpoint", body={**lease, **progress, "release": True})
    if args.action == "candidate-snapshot":
        return Coordinator.candidate_checkpoint(args.authority, public_key)

    key_path = getattr(args, "private_key", None)
    key = private_signer(key_path, public_key) if key_path else None
    if args.action == "init":
        coordinator = Coordinator.create(args.database, manifest_from(args.input), authority=args.authority,
                                         private_key=key)
    elif args.action == "recover":
        coordinator = Coordinator.recover(args.database, read(args.input, protocol.MAX_SNAPSHOT),
                                          authority=args.authority, public_key=public_key,
                                          witness=recoverer_session(args),
                                          confirmation=read_message(read(args.confirmation, MAX_MESSAGE)))
    else:
        coordinator = Coordinator(args.database, authority=args.authority, public_key=public_key, private_key=key)
    if args.action == "apply":
        request = protocol.decode(read(args.input, protocol.MAX_RECEIPT), "request", ("command", "body"))
        protocol.require(isinstance(request["body"], dict), "invalid request body")
        return coordinator.submit(int(time.time()), request["command"], **request["body"])
    if args.action == "rotate":
        return coordinator.submit(int(time.time()), "rotate")
    if args.action == "snapshot":
        return coordinator.checkpoint()
    return coordinator.status()


if __name__ == "__main__":
    try:
        result = main()
        if isinstance(result, bytes):
            print(sha256(result), file=sys.stderr)
        sys.stdout.buffer.write(result if isinstance(result, bytes) else canonical(result))
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        raise SystemExit(f"SWSC runtime: {error}") from None

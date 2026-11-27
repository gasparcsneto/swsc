#!/usr/bin/env python3
"""Transfer SCES reservations to a dedicated, owner-only My Drive folder."""
import argparse
import configparser
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

RESERVE = 1_000_000_000_000
MAX_ENVELOPE = 10 << 20
FOLDER = "application/vnd.google-apps.folder"
METADATA = "id,name,parents,ownedByMe,shared,trashed,mimeType,size"
ID = re.compile(r"[A-Za-z0-9_-]+")
DIGEST = re.compile(r"[a-f0-9]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def private(path, *, directory=False):
    info = path.lstat()
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    require(expected_type(info.st_mode) and path.resolve(strict=True) == path
            and info.st_uid == os.geteuid()
            and not info.st_mode & 0o077, "state must be private and owned")
    return path


def checked_id(value):
    require(isinstance(value, str) and ID.fullmatch(value), "invalid Drive identity")
    return value


def drive_bytes(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        value = int(value)
    require(type(value) is int and 0 <= value <= (1 << 63) - 1,
            "invalid Drive byte count")
    return value


def check_file(path, size, digest):
    require(path.stat().st_size == size, "envelope size differs from reservation")
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                "envelope hash differs from reservation")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Drive:
    def __init__(self, root):
        self.config = private(root / "rclone.conf")
        self.policy = json.loads(private(root / "destination.json").read_text())
        self.folder = checked_id(self.policy["folder_id"])
        self.owner = checked_id(self.policy["owner_permission_id"])
        config = self.read_config()
        require(config["root_folder_id"] == self.folder, "Rclone root pin differs")
        self.rclone("about", "swsc:", "--json")  # Refresh OAuth through Rclone.
        self.token = json.loads(self.read_config()["token"])["access_token"]

    def read_config(self):
        config = configparser.ConfigParser(interpolation=None)
        config.read_string(self.config.read_text())
        require(config.sections() == ["swsc"] and not config.defaults(),
                "expected a dedicated swsc remote")
        remote = config["swsc"]
        require(set(remote) <= {"type", "scope", "token", "root_folder_id",
                                "client_id", "client_secret", "team_drive"}
                and not remote.get("team_drive")
                and remote.get("type") == "drive" and remote.get("scope") == "drive.file",
                "unexpected Drive configuration")
        return remote

    def rclone(self, *args):
        env = {key: value for key, value in os.environ.items()
               if key in {"PATH", "HOME", "LANG", "LC_ALL"}}
        subprocess.run(
            ["rclone", "--config", str(self.config), "--retries", "1",
             "--low-level-retries", "1", *args],
            check=True, capture_output=True, env=env, timeout=300,
        )

    def open(self, endpoint, **params):
        url = "https://www.googleapis.com/drive/v3/" + endpoint
        request = urllib.request.Request(
            url + "?" + urllib.parse.urlencode(params),
            headers={"Authorization": "Bearer " + self.token},
        )
        return urllib.request.build_opener(NoRedirect()).open(request, timeout=30)

    def get(self, endpoint, **params):
        with self.open(endpoint, **params) as response:
            data = response.read((1 << 20) + 1)
            require(len(data) <= 1 << 20, "Drive response exceeds metadata bound")
            return json.loads(data)

    def verify_private(self, item, physical_id, parent, *, folder=False):
        require(item["id"] == physical_id and item["parents"] == [parent]
                and item["ownedByMe"] is True and item["shared"] is False
                and item["trashed"] is False
                and (item["mimeType"] == FOLDER if folder
                     else item["mimeType"] == "application/octet-stream"),
                "Drive identity, parent, type or privacy differs")
        acl = self.get(f"files/{physical_id}/permissions", pageSize=2,
                       fields="nextPageToken,permissions(id,type,role)")
        require(not acl.get("nextPageToken") and acl["permissions"] == [
            {"id": self.owner, "type": "user", "role": "owner"}],
            "Drive ACL is not owner-only")

    def admission(self):
        about = self.get("about", fields="user(permissionId),storageQuota(limit,usage)")
        require(about["user"]["permissionId"] == self.owner, "Drive account differs")
        home = checked_id(self.get("files/root", fields="id")["id"])
        self.verify_private(self.get(f"files/{self.folder}", fields=METADATA),
                            self.folder, home, folder=True)
        quota = about["storageQuota"]
        free = drive_bytes(quota["limit"]) - drive_bytes(quota["usage"])
        require(free >= 0, "invalid Drive quota")
        return free

    def verify_empty(self):
        result = self.get("files", q=f"'{self.folder}' in parents and trashed = false",
                          spaces="drive", corpora="user", pageSize=1,
                          fields="nextPageToken,incompleteSearch,files(id)")
        require(not result.get("incompleteSearch") and not result.get("nextPageToken")
                and result["files"] == [], "qualification folder must be empty")

    def lookup(self, name):
        # Both inputs are validated before interpolation. Drive filters server-side.
        result = self.get("files", q=f"'{self.folder}' in parents and name = '{name}' and trashed = false",
                          spaces="drive", corpora="user", pageSize=2,
                          fields=f"nextPageToken,incompleteSearch,files({METADATA})")
        entries = result["files"]
        require(not result.get("incompleteSearch") and not result.get("nextPageToken")
                and len(entries) <= 1, "incomplete or ambiguous Drive lookup")
        return entries[0] if entries else None

    def readback(self, physical_id, output, size):
        with self.open(f"files/{physical_id}", alt="media") as response:
            with output.open("xb") as stream:
                remaining = size
                while remaining:
                    data = response.read(min(remaining, 256 << 10))
                    require(data, "truncated readback")
                    stream.write(data)
                    remaining -= len(data)
                require(not response.read(1), "oversized readback")
                stream.flush()
                os.fsync(stream.fileno())

    def upload(self, source, name, size):
        self.rclone("copyto", str(source), f"swsc:{name}",
                    "--no-traverse", "--ignore-existing",
                    "--transfers", "1", "--checkers", "1", "--max-transfer",
                    f"{size}B", "--cutoff-mode", "HARD")


def ledger(root):
    path = root / "capacity.sqlite"
    if path.exists() or path.is_symlink():
        private(path)
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous = FULL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS anchor(
            singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
            folder TEXT NOT NULL, owner TEXT NOT NULL, free INTEGER NOT NULL,
            budget INTEGER NOT NULL, debited INTEGER NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS debits(
            name TEXT PRIMARY KEY, digest TEXT NOT NULL, bytes INTEGER NOT NULL,
            physical_id TEXT UNIQUE, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE UNIQUE INDEX IF NOT EXISTS single_pending_debit
            ON debits((1)) WHERE physical_id IS NULL;
    """)
    return db


def initialize(db, drive, budget):
    free = drive.admission()
    require(0 < budget <= free - RESERVE, "budget exceeds available capacity")
    drive.verify_empty()
    with db:
        db.execute("INSERT INTO anchor(singleton, folder, owner, free, budget, debited) "
                   "VALUES(1, ?, ?, ?, ?, 0)", (drive.folder, drive.owner, free, budget))


def publish(root, name, copy, receipt):
    directory = root / "readback"
    directory.mkdir(mode=0o700, exist_ok=True)
    private(directory, directory=True)
    output = directory / name
    os.chmod(copy, 0o600)
    try:
        os.link(copy, output)
    except FileExistsError:
        check_file(private(output), receipt["bytes"], receipt["sha256"])
    receipt_path = directory / f"{name}.json"
    path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as stream:
            path = Path(stream.name)
            json.dump(receipt, stream)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(path, receipt_path)
        except FileExistsError:
            require(private(receipt_path).read_bytes() == path.read_bytes(),
                    "existing readback receipt conflicts")
    finally:
        if path is not None:
            path.unlink()
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def transfer(root, db, drive):
    request = json.loads(private(root / "pending.json").read_text())
    name = request["name"]
    sces = private(root / "sces-state", directory=True)
    pending = json.loads(private(sces / "pending.json").read_text())
    size, digest = pending["ciphertext_bytes"], pending["ciphertext_sha256"]
    require(pending["kind"] in {"object", "final"} and pending["schema_version"] == 1
            and DIGEST.fullmatch(name) and DIGEST.fullmatch(digest),
            "invalid SCES reservation")
    require(type(size) is int and 0 < size <= MAX_ENVELOPE, "invalid SCES envelope size")
    require(shutil.disk_usage(root).free >= 2 * MAX_ENVELOPE, "insufficient readback space")
    source = private(private(root / "reserved", directory=True) / name)
    check_file(source, size, digest)
    state = db.execute("SELECT folder, owner, free, budget, debited FROM anchor").fetchone()
    require(state and state[:2] == (drive.folder, drive.owner), "capacity anchor differs")
    _, _, anchor_free, budget, debited = state
    live_free = drive.admission()
    previous = db.execute("SELECT digest, bytes, physical_id FROM debits WHERE name=?",
                          (name,)).fetchone()
    item = drive.lookup(name)
    new_debit = previous is None
    if new_debit:
        require(item is None, "unledgered Drive object")
        require(db.execute("SELECT 1 FROM debits WHERE physical_id IS NULL LIMIT 1").fetchone() is None,
                "reconcile outstanding debit before advancing")
        require(debited + size <= budget and anchor_free - debited >= RESERVE + size
                and live_free >= RESERVE + budget - debited, "insufficient admitted capacity")
        with db:
            db.execute("INSERT INTO debits(name, digest, bytes) VALUES(?, ?, ?)", (name, digest, size))
            db.execute("UPDATE anchor SET debited = debited + ?", (size,))
        previous = (digest, size, None)
    require(previous[:2] == (digest, size), "capacity debit differs from SCES reservation")
    if item is None:
        require(new_debit, "pending object absent; reconcile failed write before any resend")
        require(live_free >= RESERVE + size, "insufficient live capacity for pending send")
        drive.upload(source, name, size)
        item = drive.lookup(name)
    require(item and item["name"] == name and drive_bytes(item["size"]) == size,
            "remote envelope differs")
    physical_id = checked_id(item["id"])
    require(previous[2] in (None, physical_id), "physical ID changed")
    drive.verify_private(item, physical_id, drive.folder)
    with tempfile.TemporaryDirectory(prefix="readback-", dir=root) as directory:
        copy = Path(directory) / "sealed"
        drive.readback(physical_id, copy, size)
        check_file(copy, size, digest)
        exact = drive.get(f"files/{physical_id}", fields=METADATA)
        drive.verify_private(exact, physical_id, drive.folder)
        require(exact == item, "remote metadata changed during readback")
        with db:
            db.execute("UPDATE debits SET physical_id=? WHERE name=?", (physical_id, name))
        publish(root, name, copy, {"id": physical_id, "bytes": size, "sha256": digest})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("state", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--initialize-budget-bytes", type=int)
    actions.add_argument("--capacity-status", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    root = private(args.state.absolute(), directory=True)
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(root / "transfer.lock", flags, 0o600), "rb") as lock:
        private(root / "transfer.lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with ledger(root) as db:
            if args.capacity_status:
                free, budget, debited = db.execute(
                    "SELECT free, budget, debited FROM anchor"
                ).fetchone()
                unresolved = db.execute(
                    "SELECT COALESCE(SUM(bytes), 0) FROM debits WHERE physical_id IS NULL"
                ).fetchone()[0]
                print(json.dumps({"anchor_free_bytes": free, "operational_reserve_bytes": RESERVE,
                                  "window_budget_bytes": budget, "held_bytes": debited,
                                  "unresolved_bytes": unresolved}))
            elif args.initialize_budget_bytes is not None:
                initialize(db, Drive(root), args.initialize_budget_bytes)
            else:
                sces = private(root / "sces-state", directory=True)
                fd = os.open(sces / ".lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    transfer(root, db, Drive(root))
                finally:
                    os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"SCES transport paused ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)

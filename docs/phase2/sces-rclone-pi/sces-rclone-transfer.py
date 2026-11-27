#!/usr/bin/env python3
"""Transport one already reserved SCES envelope and stage its readback."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

RESERVE = 1_000_000_000_000
MAX_ENVELOPE = 10 << 20


def check_file(path, size, digest):
    if path.stat().st_size != size:
        raise ValueError("envelope size differs from reservation")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("envelope hash differs from reservation")


def transfer(root):
    if root.stat().st_mode & 0o077:
        raise ValueError("state directory must be private")
    cfg = root / "rclone.conf"
    if cfg.stat().st_mode & 0o077:
        raise ValueError("Rclone configuration must be private")
    request = json.loads((root / "pending.json").read_text())
    name, size, digest = (request[key] for key in ("name", "bytes", "sha256"))
    if not re.fullmatch(r"[a-f0-9]{64}", name) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("invalid SCES name or hash")
    if type(size) is not int or not 0 < size <= MAX_ENVELOPE:
        raise ValueError("invalid SCES envelope size")
    if shutil.disk_usage(root).free < 2 * MAX_ENVELOPE:
        raise ValueError("insufficient local readback space")
    source = root / "reserved" / name
    check_file(source, size, digest)
    env = {key: value for key, value in os.environ.items()
           if key in ("PATH", "HOME", "LANG", "LC_ALL")}
    remote = "swsc:objects"
    destination = f"{remote}/{name}"

    def rclone(*args):
        return subprocess.run(
            ["rclone", "--config", str(cfg), "--retries", "1",
             "--low-level-retries", "1", *args],
            check=True, capture_output=True, env=env, timeout=300,
        ).stdout

    def lookup():
        entries = json.loads(rclone("lsjson", "--files-only", remote))
        matches = [entry for entry in entries if entry["Name"] == name]
        if len(matches) > 1:
            raise ValueError("ambiguous Rclone destination")
        return matches[0] if matches else None

    entry = lookup()
    if entry is None:
        free = json.loads(rclone("about", "swsc:", "--json")).get("free")
        remaining = request["remaining_budget_bytes"]
        if type(free) is not int or type(remaining) is not int or remaining < size:
            raise ValueError("invalid or unavailable capacity budget")
        if free < RESERVE + remaining:
            raise ValueError("insufficient remote capacity")
        rclone("copyto", str(source), destination, "--ignore-existing",
               "--transfers", "1", "--checkers", "1", "--max-transfer",
               str(size), "--cutoff-mode", "HARD")
        entry = lookup()
    if not entry or entry["Size"] != size or not entry.get("ID"):
        raise ValueError("remote metadata does not match the reservation")
    with tempfile.TemporaryDirectory(prefix="readback-", dir=root) as directory:
        copy = Path(directory) / "sealed"
        rclone("copyto", destination, str(copy), "--max-transfer",
               str(size), "--cutoff-mode", "HARD")
        check_file(copy, size, digest)
        if lookup() != entry:
            raise ValueError("remote object changed during readback")
        output = root / "readback"
        output.mkdir(mode=0o700, exist_ok=True)
        with copy.open("rb") as stream:
            os.fsync(stream.fileno())
        published = output / name
        try:
            os.link(copy, published)
        except FileExistsError:
            check_file(published, size, digest)
        with tempfile.NamedTemporaryFile(
            mode="w", dir=output, delete=False
        ) as receipt:
            json.dump({"id": entry["ID"], "bytes": size, "sha256": digest}, receipt)
            receipt.flush()
            os.fsync(receipt.fileno())
            receipt_path = Path(receipt.name)
        os.replace(receipt_path, output / f"{name}.json")
        directory_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)


def main():
    os.umask(0o077)
    root = Path(sys.argv[1]).resolve()
    with (root / "transfer.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        transfer(root)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"SCES transport paused ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)

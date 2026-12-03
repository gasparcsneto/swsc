"""Test the SCES backup CLI on the device's terminal with synthetic data."""

import errno
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import pty
import select
import signal
import stat
import sys
import tempfile
import time

TOOL = Path(__file__).resolve().parents[2] / "tools" / "sces_key_backup.py"
FIXTURE_KEY = bytes(range(32))
FIXTURE_PASSWORD = b"SCES synthetic iSH test password"
CATALOG = hashlib.sha256(b"SCES synthetic iSH catalog").hexdigest()
TIMEOUT_SECONDS = 240


def terminal_command(args, prompts, key=None):
    if key is not None:
        pipe_read, pipe_write = os.pipe()
        try:
            os.write(pipe_write, key)
        finally:
            os.close(pipe_write)

    try:
        pid, terminal = pty.fork()
    except OSError:
        if key is not None:
            os.close(pipe_read)
        raise
    if pid == 0:
        try:
            if key is not None:
                os.dup2(pipe_read, 0)
                os.close(pipe_read)
            os.environ.pop("SWSC_SCES_BACKUP_PASSPHRASE", None)
            argv = [sys.executable, "-B", str(TOOL), *args, "--password-tty"]
            os.execv(sys.executable, argv)
        finally:
            os._exit(127)
    if key is not None:
        os.close(pipe_read)

    deadline = time.monotonic() + TIMEOUT_SECONDS
    captured = bytearray()
    exited = False

    def receive():
        available = deadline - time.monotonic()
        if available <= 0 or not select.select([terminal], [], [], available)[0]:
            raise TimeoutError
        try:
            chunk = os.read(terminal, 1024)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            chunk = b""
        captured.extend(chunk)
        if len(captured) > 4096:
            raise ValueError("unexpected terminal output")
        return bool(chunk)

    try:
        cursor = 0
        for prompt in prompts:
            while prompt not in captured[cursor:]:
                if not receive():
                    raise ValueError("missing private terminal prompt")
            cursor = len(captured)
            os.write(terminal, FIXTURE_PASSWORD + b"\n")
        eof = False
        while True:
            child, status = os.waitpid(pid, os.WNOHANG)
            if child:
                exited = True
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"{args[0]}: child did not exit")
            interval = min(0.05, remaining)
            if eof:
                time.sleep(interval)
            elif select.select([terminal], [], [], interval)[0]:
                eof = not receive()
        # Check remaining terminal output even when EOF notification is delayed.
        while not eof and select.select([terminal], [], [], 0)[0]:
            eof = not receive()
        if os.waitstatus_to_exitcode(status) != 0 or FIXTURE_PASSWORD in captured or FIXTURE_KEY in captured:
            raise ValueError("private terminal or backup verification failed")
    finally:
        os.close(terminal)
        if not exited:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)


def main():
    os.umask(0o077)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="sces-fixture-only-") as folder:
        scratch = Path(folder).resolve()
        envelope = scratch / "synthetic.sceskb"
        recovered = scratch / "synthetic-recovered.key"
        terminal_command(
            ["seal", "--source", "-", "--output", str(envelope), "--catalog-sha256", CATALOG],
            [b"Senha de", b"Confirme a"], key=FIXTURE_KEY,
        )
        ciphertext = envelope.read_bytes()
        if len(ciphertext) != 125:
            raise ValueError("unexpected backup format")
        terminal_command(
            ["open", "--source", str(envelope), "--output", str(recovered),
             "--catalog-sha256", CATALOG, "--ciphertext-sha256", hashlib.sha256(ciphertext).hexdigest()],
            [b"Senha de"],
        )
        if recovered.read_bytes() != FIXTURE_KEY or stat.S_IMODE(recovered.stat().st_mode) != 0o600:
            raise ValueError("recovered synthetic key differs")
    print(json.dumps({
        "test": "sces_iphone_synthetic_private_terminal",
        "status": "passed",
        "source_bytes": 32,
        "envelope_bytes": 125,
        "recovered_bytes": 32,
        "no_echo": True,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "cryptography": importlib.metadata.version("cryptography"),
        "elapsed_seconds": round(time.monotonic() - start, 3),
    }, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError):
        raise SystemExit("Teste sintético SCES falhou. Nenhum material real foi usado.") from None

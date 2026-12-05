"""Bounded local CLI adapter. Task output stays in an isolated private checkout."""

import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import stat
import subprocess
import sys
import time

from .catalog import git, require
from .supervision import CleanupUnconfirmed, Supervisor, attempt_guard


GIB = 1 << 30
LOG_LIMIT = 16 << 20
FILE_LIMIT = 512 << 20
DEFINITION = {"type": "object", "additionalProperties": False,
              "properties": {"outcome": {"type": "string", "enum": ["ok", "blocked"]}},
              "required": ["outcome"]}
LIMIT_EXEC = """import os, resource, sys
limit = int(sys.argv[1])
_, maximum = resource.getrlimit(resource.RLIMIT_FSIZE)
if maximum != resource.RLIM_INFINITY:
    limit = min(limit, maximum)
resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
gate = int(sys.argv[2])
released = os.read(gate, 1)
os.close(gate)
if released != b"1":
    sys.exit(1)
os.execvpe(sys.argv[3], sys.argv[3:], os.environ)
"""


def bounded_file(path, limit):
    status = path.lstat()
    require(stat.S_ISREG(status.st_mode) and status.st_size <= limit, "invalid result file")
    return path.read_bytes()


def receipt(path, document):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def auth_env():
    keep = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "CODEX_HOME",
            "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
            "SSL_CERT_FILE", "SSL_CERT_DIR", "SWSC_SEED_CACHE", "SWSC_RUST_TOOLCHAIN")
    return {key: os.environ[key] for key in keep if key in os.environ}


class Codex:
    def preflight(self, agent, root):
        require((agent == "macos" and sys.platform == "darwin")
                or (agent == "debian" and sys.platform == "linux"),
                "agent does not match the local operating system")
        require(os.geteuid() != 0, "run from an ordinary account")
        require(root.is_dir(), "missing private run root")
        cli = shutil.which("codex")
        require(cli, "Codex CLI is not available locally")
        login = subprocess.run([cli, "login", "status"], capture_output=True, env=auth_env(), timeout=15)
        message = (login.stdout + login.stderr).decode(errors="replace").lower()
        require(login.returncode == 0 and "logged in using chatgpt" in message,
                "an existing ChatGPT login is required; no API fallback")
        return cli

    def execute(self, cli, repo, revision, task, attempt, interrupted):
        floor = task.reserve_gib * GIB
        if shutil.disk_usage(attempt).free < floor + 2 * GIB:
            return "capacity", b""
        checkout = attempt / "checkout"
        scratch = attempt / "work"
        scratch.mkdir(mode=0o700)
        deadline = time.monotonic() + task.timeout_seconds
        git(repo, "init", "--template=", str(checkout), env=auth_env())
        for source in (revision, *task.source_revisions):
            git(checkout, "fetch", "--no-tags", "--no-recurse-submodules", "--depth=1",
                "--", str(repo), source, timeout=min(task.timeout_seconds, 90), env=auth_env())
        git(checkout, "checkout", "--detach", revision, env=auth_env())
        schema, final = attempt / "schema.json", scratch / "final.json"
        schema.write_text(json.dumps(DEFINITION))
        (attempt / "task.md").write_text(task.prompt + "\n\n"
            "A raiz de trabalho autorizada é ../work (SWSC_WORK_PARENT). Grave ali report.md. "
            "Mantenha arquivos versionados intactos. Retorne somente o objeto JSON com outcome. "
            "Use blocked quando faltar autorização, dependência ou evidência.\n")
        env = {**auth_env(), "SWSC_WORK_PARENT": str(scratch), "TMPDIR": str(scratch)}
        argv = [cli, "--ask-for-approval", "never", "exec", "--ignore-user-config", "--ephemeral",
                "--sandbox", "workspace-write", "-c", "sandbox_workspace_write.network_access=false",
                "-c", 'web_search="disabled"',
                "--add-dir", str(scratch), "--json", "--output-schema", str(schema),
                "--output-last-message", str(final), "-"]
        event_log, err_log = attempt / "events.jsonl", attempt / "stderr.txt"
        try:
            supervisor = Supervisor(attempt)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
            raise CleanupUnconfirmed("baseline process inventory is unavailable") from error
        gate, release = os.pipe()
        child = None
        try:
            with (attempt / "task.md").open("rb") as prompt, event_log.open("xb") as out, err_log.open("xb") as err:
                child = subprocess.Popen([sys.executable, "-c", LIMIT_EXEC, str(FILE_LIMIT), str(gate), *argv],
                                         cwd=checkout, env=env, stdin=prompt, stdout=out, stderr=err,
                                         pass_fds=(gate,), start_new_session=True)
                supervisor.identify(child.pid)
                request = interrupted()
                if request:
                    return request, b""
                os.write(release, b"1")
                while child.poll() is None:
                    supervisor.observe()
                    if time.monotonic() >= deadline:
                        return "timeout", b""
                    if shutil.disk_usage(attempt).free < floor:
                        return "capacity", b""
                    if max(event_log.stat().st_size, err_log.stat().st_size) > LOG_LIMIT:
                        return "capacity", b""
                    request = interrupted()
                    if request:
                        return request, b""
                    time.sleep(0.1)
        except KeyboardInterrupt as error:
            if child is None:
                raise CleanupUnconfirmed("interrupted worker launch") from error
            raise
        except CleanupUnconfirmed:
            raise
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
            raise CleanupUnconfirmed("worker launch or supervision was inconclusive") from error
        finally:
            os.close(release)
            os.close(gate)
            if child is not None:
                try:
                    supervisor.stop(child)
                except (KeyboardInterrupt, OSError) as error:
                    if isinstance(error, CleanupUnconfirmed):
                        raise
                    raise CleanupUnconfirmed("worker teardown was inconclusive") from error
        if child.returncode or not final.exists():
            return "failed", b""
        if git(checkout, "diff", "HEAD", "--quiet", "--", check=False).returncode:
            return "failed", b""
        raw = bounded_file(final, 65536)
        response = json.loads(raw)
        events = (json.loads(line) for line in bounded_file(event_log, LOG_LIMIT).splitlines())
        if not any(event.get("type") == "turn.completed" for event in events):
            return "failed", raw
        require(set(response) == {"outcome"} and response["outcome"] in ("ok", "blocked"),
                "agent did not return the required result")
        evidence = bounded_file(scratch / "report.md", 1 << 20) if response["outcome"] == "ok" else raw
        require(evidence.strip(), "empty agent evidence")
        return response["outcome"], evidence


def run_local(ledger, agent, ident, repo, adapter, *, interval=8):
    cli = adapter.preflight(agent, ledger.root)
    claimed = ledger.claim(agent, ident)
    if claimed is None:
        return None
    task, attempt = claimed
    path = ledger.root / "runs" / attempt
    path.mkdir(mode=0o700, parents=True)
    next_probe = 0.0
    stop_requested = False

    def request_stop(_sig, _frame):
        nonlocal stop_requested
        stop_requested = True

    def interrupted():
        nonlocal next_probe
        if stop_requested:
            return "interrupted"
        now = time.monotonic()
        if now < next_probe:
            return None
        next_probe = now + interval
        with ledger.session() as (db, _):
            row = ledger.rows(db)[task.id]
            if row["state"] != "running" or row["attempt"] != attempt or row["cancelling"]:
                return "cancelled"
        return None

    with attempt_guard(path):
        previous = signal.signal(signal.SIGTERM, request_stop)
        try:
            try:
                outcome, data = adapter.execute(cli, repo, ledger.revision, task, path, interrupted)
            except CleanupUnconfirmed as error:
                try:
                    receipt(path / "cleanup-unconfirmed.json", {"reason": str(error)})
                finally:
                    ledger.hold(task.id, attempt)
                raise
            except KeyboardInterrupt:
                outcome, data = "interrupted", b""
            except (ValueError, subprocess.CalledProcessError) as error:
                outcome, data = "failed", b""
                (path / "failure.txt").write_text(str(error), encoding="utf-8")
            if stop_requested and outcome == "ok":
                outcome = "interrupted"
            entry = {"id": task.id, "attempt": attempt, "outcome": outcome,
                     "sha256": hashlib.sha256(data).hexdigest()}
            receipt(path / "receipt.json", entry)
            effective = ledger.finish(task.id, attempt, outcome, entry["sha256"])
            return {**entry, "effective_state": effective["state"], "effective_reason": effective["reason"]}
        finally:
            signal.signal(signal.SIGTERM, previous)

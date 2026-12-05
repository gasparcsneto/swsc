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
os.execvpe(sys.argv[2], sys.argv[2:], os.environ)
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


def group_exists(pid):
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


def terminate(child):
    child.poll()
    if not group_exists(child.pid):
        return
    try:
        os.killpg(child.pid, signal.SIGTERM)
        time.sleep(0.5)
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    child.wait(timeout=5)
    deadline = time.monotonic() + 5
    while group_exists(child.pid):
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired("process-group cleanup", 5)
        time.sleep(0.05)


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
        with (attempt / "task.md").open("rb") as prompt, event_log.open("xb") as out, err_log.open("xb") as err:
            try:
                child = subprocess.Popen([sys.executable, "-c", LIMIT_EXEC, str(FILE_LIMIT), *argv],
                                         cwd=checkout, env=env, stdin=prompt, stdout=out, stderr=err,
                                         start_new_session=True)
            except KeyboardInterrupt as error:
                raise subprocess.TimeoutExpired("interrupted process launch", 0) from error
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        return "timeout", b""
                    if shutil.disk_usage(attempt).free < floor:
                        return "capacity", b""
                    if max(event_log.stat().st_size, err_log.stat().st_size) > LOG_LIMIT:
                        return "capacity", b""
                    if interrupted():
                        return "cancelled", b""
                    time.sleep(0.25)
            finally:
                try:
                    terminate(child)
                except (KeyboardInterrupt, OSError) as error:
                    # Keep the lease held if process cleanup cannot be confirmed.
                    raise subprocess.TimeoutExpired("process-group cleanup", 5) from error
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

    def interrupted():
        nonlocal next_probe
        now = time.monotonic()
        if now < next_probe:
            return False
        next_probe = now + interval
        with ledger.session() as (db, _):
            row = ledger.rows(db)[task.id]
            return row["attempt"] != attempt or bool(row["cancelling"])

    try:
        outcome, data = adapter.execute(cli, repo, ledger.revision, task, path, interrupted)
    except KeyboardInterrupt:
        outcome, data = "interrupted", b""
    except (ValueError, subprocess.CalledProcessError) as error:
        outcome, data = "failed", b""
        (path / "failure.txt").write_text(str(error), encoding="utf-8")
    entry = {"id": task.id, "attempt": attempt, "outcome": outcome,
             "sha256": hashlib.sha256(data).hexdigest()}
    receipt(path / "receipt.json", entry)
    effective = ledger.finish(task.id, attempt, outcome, entry["sha256"])
    return {**entry, "effective_state": effective["state"], "effective_reason": effective["reason"]}

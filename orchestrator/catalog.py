"""Load only public instructions from a locally approved integrated Git revision."""

from dataclasses import dataclass
import hashlib
import json
import re
import subprocess


ORIGIN = "https://github.com/gasparcsneto/swsc.git"
MAIN = "refs/remotes/origin/main"
AGENTS = ("cloud", "macos", "debian")
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
IDENT = re.compile(r"[a-z][a-z0-9-]{0,63}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(repo, *args, data=None, check=True, timeout=20, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True,
                          check=check, timeout=timeout, env=env)


@dataclass(frozen=True)
class Task:
    id: str
    agent: str
    depends: tuple
    approval: bool
    review: bool
    heavy: bool
    timeout_seconds: int
    reserve_gib: int
    source_revisions: tuple
    prompt_sha256: str
    prompt: str


def parse(raw, read_prompt):
    document = json.loads(raw)
    require(set(document) == {"version", "tasks"} and document["version"] == 1,
            "unsupported task manifest")
    tasks = {}
    for obj in document["tasks"]:
        require(set(obj) == set(Task.__dataclass_fields__) - {"prompt"}, "unknown task fields")
        ident = obj["id"]
        require(IDENT.fullmatch(ident) and ident not in tasks, "invalid or duplicate task ID")
        require(obj["agent"] in AGENTS, "invalid agent")
        require(all(type(obj[k]) is bool for k in ("approval", "review", "heavy")), "invalid flags")
        require(type(obj["timeout_seconds"]) is int and 1 <= obj["timeout_seconds"] <= 7200,
                "invalid timeout")
        require(type(obj["reserve_gib"]) is int and 1 <= obj["reserve_gib"] <= 1000, "invalid reserve")
        require(isinstance(obj["depends"], list) and len(set(obj["depends"])) == len(obj["depends"]),
                "invalid dependencies")
        sources = obj["source_revisions"]
        require(isinstance(sources, list) and len(sources) <= 4
                and all(SHA.fullmatch(source) for source in sources), "invalid source revisions")
        prompt = read_prompt(f"orchestrator/tasks/{ident}.md")
        require(0 < len(prompt) <= 65536 and hashlib.sha256(prompt).hexdigest() == obj["prompt_sha256"],
                "prompt hash differs from the manifest")
        tasks[ident] = Task(**{**obj, "depends": tuple(obj["depends"]),
                              "source_revisions": tuple(sources)}, prompt=prompt.decode())
    require(tasks, "empty task manifest")
    pending = set(tasks)
    while pending:
        ready = {ident for ident in pending if not set(tasks[ident].depends) & pending}
        require(ready, "dependency cycle")
        for ident in ready:
            require(set(tasks[ident].depends) <= tasks.keys(), "unknown dependency")
        pending -= ready
    return tasks


def load(repo, revision):
    require(SHA.fullmatch(revision), "use a full approved Git SHA")
    require(git(repo, "remote", "get-url", "origin").stdout.decode().strip() == ORIGIN,
            "origin must be the official SWSC HTTPS URL")
    require(git(repo, "remote", "get-url", "--push", "origin").stdout.decode().strip() == ORIGIN,
            "push origin must be the official SWSC HTTPS URL")
    require(git(repo, "--no-replace-objects", "merge-base", "--is-ancestor",
                revision, MAIN, check=False).returncode == 0,
            "revision is absent from the fetched official main")
    require(git(repo, "rev-parse", "HEAD").stdout.decode().strip() == revision
            and not git(repo, "--no-replace-objects", "status", "--porcelain").stdout,
            "use a clean checkout of the approved SHA")
    return load_catalog(repo, revision)


def load_catalog(repo, revision):
    """Validate the catalog and instructions from a commit already selected by the caller."""
    def read(path):
        return git(repo, "--no-replace-objects", "show", f"{revision}:{path}").stdout

    tasks = parse(read("orchestrator/tasks.json"), read)
    for source in {source for task in tasks.values() for source in task.source_revisions}:
        require(git(repo, "--no-replace-objects", "merge-base", "--is-ancestor",
                    source, revision, check=False).returncode == 0,
                "auxiliary source is not in the approved revision history")
    return tasks

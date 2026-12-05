"""Publish only fixed-schema queue events using a fast-forward Git claim."""

import json
import os

from .catalog import SHA, git, require


REF = "refs/heads/swsc-orchestrator-state-v1"
MAX_BYTES = 1 << 20


class Shared:
    def __init__(self, repo, remote="origin"):
        self.repo, self.remote = repo, remote

    def read(self, revision):
        probe = git(self.repo, "ls-remote", "--exit-code", "--refs", self.remote, REF, check=False)
        if probe.returncode == 2:
            return None, []
        require(probe.returncode == 0, "could not confirm GitHub queue")
        parent = probe.stdout.decode().split()[0]
        require(SHA.fullmatch(parent), "invalid queue revision")
        if git(self.repo, "cat-file", "-e", f"{parent}^{{commit}}", check=False).returncode:
            git(self.repo, "fetch", "--no-tags", self.remote, parent)
        spec = f"{parent}:queue.json"
        require(int(git(self.repo, "cat-file", "-s", spec).stdout) <= MAX_BYTES, "queue size limit")
        data = json.loads(git(self.repo, "show", spec).stdout)
        require(set(data) == {"version", "revision", "events"} and data["version"] == 1
                and data["revision"] == revision and isinstance(data["events"], list),
                "invalid or different shared queue")
        return parent, data["events"]

    def write(self, revision, parent, events):
        raw = json.dumps({"version": 1, "revision": revision, "events": events},
                         separators=(",", ":")).encode()
        require(len(raw) <= MAX_BYTES, "queue size limit")
        blob = git(self.repo, "hash-object", "-w", "--stdin", data=raw).stdout.strip()
        tree = git(self.repo, "mktree", data=b"100644 blob " + blob + b"\tqueue.json\n").stdout.strip()
        parents = ("-p", parent) if parent else ()
        identity = {**os.environ,
                    "GIT_AUTHOR_NAME": "SWSC Orchestrator", "GIT_COMMITTER_NAME": "SWSC Orchestrator",
                    "GIT_AUTHOR_EMAIL": "swsc-orchestrator@users.noreply.github.com",
                    "GIT_COMMITTER_EMAIL": "swsc-orchestrator@users.noreply.github.com"}
        comm = git(self.repo, "-c", "commit.gpgSign=false", "commit-tree", tree.decode(), *parents,
                   "-m", "Update public SWSC queue", env=identity).stdout.decode().strip()
        push = git(self.repo, "-c", "push.followTags=false", "push", "--porcelain", self.remote,
                   f"{comm}:{REF}", check=False)
        require(push.returncode == 0, "GitHub did not confirm the state update. Refresh before retrying.")

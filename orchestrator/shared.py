"""Publish only fixed-schema queue events using a fast-forward Git claim."""

import json
import os
import re

from .catalog import SHA, git, require


REF = "refs/heads/swsc-orchestrator-state-v1"
MAX_BYTES = 1 << 20


class Shared:
    def __init__(self, repo, remote="origin"):
        self.repo, self.remote = repo, remote

    def tip(self):
        probe = git(self.repo, "ls-remote", "--exit-code", "--refs", self.remote, REF, check=False)
        if probe.returncode == 2:
            return None
        require(probe.returncode == 0, "could not confirm GitHub queue")
        parent = probe.stdout.decode().split()[0]
        require(SHA.fullmatch(parent), "invalid queue revision")
        return parent

    def read_at(self, parent, *, queue_only=False):
        require(SHA.fullmatch(parent), "invalid queue commit")
        if git(self.repo, "--no-replace-objects", "cat-file", "-e",
               f"{parent}^{{commit}}", check=False).returncode:
            git(self.repo, "fetch", "--no-tags", self.remote, parent)
        if queue_only:
            tree = git(self.repo, "--no-replace-objects", "ls-tree", "-z", parent).stdout
            require(re.fullmatch(rb"100644 blob [0-9a-f]{40}\tqueue\.json\x00", tree),
                    "queue commit contains unexpected paths or mode")
        spec = f"{parent}:queue.json"
        require(int(git(self.repo, "--no-replace-objects", "cat-file", "-s", spec).stdout)
                <= MAX_BYTES, "queue size limit")
        data = json.loads(git(self.repo, "--no-replace-objects", "show", spec).stdout)
        require(isinstance(data, dict) and set(data) == {"version", "revision", "events"}
                and type(data["version"]) is int and data["version"] == 1
                and isinstance(data["revision"], str) and SHA.fullmatch(data["revision"])
                and isinstance(data["events"], list),
                "invalid or different shared queue")
        return data

    def read(self, revision):
        parent = self.tip()
        if parent is None:
            return None, []
        data = self.read_at(parent)
        require(data["revision"] == revision, "invalid or different shared queue")
        return parent, data["events"]

    def prepare(self, revision, parent, events):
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
        return git(self.repo, "-c", "commit.gpgSign=false", "commit-tree", tree.decode(), *parents,
                   "-m", "Update public SWSC queue", env=identity).stdout.decode().strip()

    def publish(self, commit, *, expected_parent=None):
        # Migration needs a compare-and-swap even if the remote regresses or disappears.
        lease = ()
        if expected_parent is not None:
            require(SHA.fullmatch(expected_parent)
                    and self.parents(commit) == [expected_parent], "candidate is not a fast-forward")
            lease = (f"--force-with-lease={REF}:{expected_parent}",)
        push = git(self.repo, "-c", "push.followTags=false", "push", "--porcelain", self.remote,
                   *lease, f"{commit}:{REF}", check=False)
        require(push.returncode == 0, "GitHub did not confirm the state update. Refresh before retrying.")

    def parents(self, commit):
        require(SHA.fullmatch(commit), "invalid queue candidate")
        headers = git(self.repo, "--no-replace-objects", "cat-file", "commit",
                      commit).stdout.split(b"\n\n", 1)[0].splitlines()
        return [line.removeprefix(b"parent ").decode("ascii") for line in headers if line.startswith(b"parent ")]

    def write(self, revision, parent, events):
        self.publish(self.prepare(revision, parent, events))

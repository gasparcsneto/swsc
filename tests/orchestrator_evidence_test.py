import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from orchestrator.__main__ import execute, make_parser
from orchestrator.catalog import git, parse
from orchestrator.evidence import (
    CLOUD, DOSSIER, MANIFEST, PREPARATION, QUALIFICATION, SBOM, TASK, load_scientific_evidence,
)
from orchestrator.ledger import Ledger


ROOT = Path(__file__).resolve().parents[1]
PREP_PATH = f"{DOSSIER}/{PREPARATION}"
RUN_PATH = f"{DOSSIER}/{QUALIFICATION}"
REVISION = "a" * 40


class ScientificEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tasks = parse((ROOT / "orchestrator/tasks.json").read_bytes(),
                           lambda path: (ROOT / path).read_bytes())
        self.blobs = {path: (ROOT / path).read_bytes()
                      for path in (PREP_PATH, RUN_PATH, MANIFEST, SBOM, CLOUD)}

    def read(self, repo, revision, path):
        self.assertEqual(repo, ROOT)
        self.assertEqual(revision, REVISION)
        if path not in self.blobs:
            raise FileNotFoundError(path)
        return self.blobs[path]

    def evidence(self, tasks=None):
        with patch("orchestrator.evidence.read_blob", side_effect=self.read):
            return load_scientific_evidence(ROOT, REVISION, self.tasks if tasks is None else tasks)

    def edit_receipt(self, path, **fields):
        data = json.loads(self.blobs[path])
        self.blobs[path] = json.dumps({**data, **fields}).encode()

    def test_reads_reviewed_evidence_and_preserves_owner_attribution(self):
        view = self.evidence()
        self.assertEqual(view["status"], "available")
        self.assertEqual(view["provenance"], "owner_attestation")
        self.assertEqual(view["documentary_verification"], "public_references_matched")
        self.assertEqual(view["preparation"]["bootstrap"], "READY")
        self.assertIs(view["preparation"]["offline_resolved"], True)
        self.assertIs(view["preparation"]["elf_reproduced"], True)
        self.assertEqual(view["qualification"]["cases"], 6)
        self.assertEqual(view["qualification"]["offers"], 71218)
        self.assertEqual(view["qualification"]["independent_recovery"], "pending")
        self.assertEqual(view["qualification"]["recovery_scope"], "same_instance")

    def test_evidence_and_references_must_match_the_reviewed_bytes(self):
        for path in (PREP_PATH, RUN_PATH, MANIFEST, SBOM, CLOUD):
            with self.subTest(path=path):
                original = self.blobs[path]
                self.blobs[path] = original + b" "
                self.assertEqual(self.evidence()["status"], "invalid")
                self.blobs[path] = original

    def test_rejects_invalid_schema_and_supports_an_older_catalog(self):
        original = self.blobs[PREP_PATH]
        self.blobs[PREP_PATH] = b"{"
        self.assertEqual(self.evidence()["status"], "invalid")
        self.blobs[PREP_PATH] = b"[" * 2000 + b"]" * 2000
        self.assertEqual(self.evidence()["status"], "invalid")
        self.blobs[PREP_PATH] = original
        self.edit_receipt(PREP_PATH, schema_version=True)
        self.assertEqual(self.evidence()["status"], "invalid")
        self.edit_receipt(PREP_PATH, schema_version=2)
        self.assertEqual(self.evidence()["status"], "incompatible")
        self.blobs[PREP_PATH] = original
        self.assertEqual(self.evidence(tasks={})["reason"], "task_not_in_catalog")
        modified = json.loads((ROOT / "orchestrator/tasks.json").read_bytes())
        modified["tasks"][0]["source_revisions"] = []
        previous = parse(json.dumps(modified).encode(), lambda path: (ROOT / path).read_bytes())
        self.assertEqual(self.evidence(tasks=previous)["status"], "incompatible")

    def test_git_reader_uses_revision_and_can_read_an_older_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            git(repo, "config", "user.name", "SWSC test")
            git(repo, "config", "user.email", "swsc-test@example.invalid")
            git(repo, "commit", "-qm", "previous checkout", "--allow-empty")
            old = git(repo, "rev-parse", "HEAD").stdout.decode().strip()
            for name, raw in self.blobs.items():
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "reviewed dossier")
            approved = git(repo, "rev-parse", "HEAD").stdout.decode().strip()
            (repo / PREP_PATH).write_text("unreviewed copy")
            self.assertEqual(load_scientific_evidence(repo, old, self.tasks)["status"], "unavailable")
            self.assertEqual(load_scientific_evidence(repo, approved, self.tasks)["status"], "available")

    def test_status_keeps_pending_and_queue_contents_for_every_evidence_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "config.json"
            config.write_text(json.dumps({"revision": REVISION, "shared": False}))
            ledger = Ledger(root, REVISION, self.tasks)
            with ledger.session() as (db, _):
                original_rows = ledger.rows(db)
                original_history = ledger.history(db)
            config_before = config.read_bytes()
            approved = self.blobs[RUN_PATH]
            unsupported = json.dumps({**json.loads(approved), "schema_version": 2}).encode()
            for raw, expected in ((approved, "available"), (None, "unavailable"),
                                  (b"{", "invalid"), (unsupported, "incompatible")):
                with self.subTest(expected=expected):
                    if raw is None:
                        self.blobs.pop(RUN_PATH, None)
                    else:
                        self.blobs[RUN_PATH] = raw
                    args = make_parser().parse_args(["--state", str(root), "status"])
                    with patch("orchestrator.__main__.load", return_value=self.tasks), \
                            patch("orchestrator.evidence.read_blob", side_effect=self.read), \
                            contextlib.redirect_stdout(io.StringIO()) as stdout:
                        execute(args, ROOT)
                    status = json.loads(stdout.getvalue())
                    self.assertEqual(status["scientific_evidence"]["status"], expected)
                    self.assertEqual(status["tasks"][0]["id"], TASK)
                    self.assertEqual(status["tasks"][0]["state"], "pending")
                    self.assertEqual(status["tasks"][0]["readiness"], "approval")
                    with ledger.session() as (db, _):
                        self.assertEqual(ledger.rows(db), original_rows)
                        self.assertEqual(ledger.history(db), original_history)
                    self.assertEqual(config.read_bytes(), config_before)


if __name__ == "__main__":
    unittest.main()

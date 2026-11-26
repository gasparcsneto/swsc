"""Tests for the P2-INDEX checkpoint, transaction, corruption and audit contract."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import evidence_index as index


class EvidenceIndex(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.index_path = self.root / "index.sqlite"
        self.plan_path = self.root / "plan.json"
        self.receipts = self.root / "receipts"
        self.artifacts = self.root / "artifacts"
        self.receipts.mkdir()
        self.artifacts.mkdir()
        self.runs = [{
            "id": f"c07-{i}", "profile": "hsf" if i % 2 else "baseline",
            "scenario_sha256": f"{i:064x}", "trace_sha256": f"{i + 1:064x}",
            "traffic_seed": i, "fault_seed": i + 100, "offered": i + 1,
            **({"policy_sha256": "a" * 64} if i % 2 else {}),
        } for i in range(4)]
        self.plan = {"schema_version": 2, "commit": "b" * 40,
                     "binary_sha256": "c" * 64, "runs": self.runs}
        self.plan_path.write_bytes(index.canonical(self.plan))
        self.plan_digest = index.sha256(self.plan_path.read_bytes())
        self.empty = index.init(self.index_path, self.plan_path, self.plan_digest)["checkpoint_sha256"]
        for i, run in enumerate(self.runs):
            raw = self.artifacts / f"evidence-{i}.jsonl"
            raw.write_bytes(f"synthetic evidence for {run['id']}\n".encode())
            original = {"bytes": raw.stat().st_size, "sha256": index.sha256(raw.read_bytes())}
            receipt = {
                "schema_version": 1, "id": run["id"], "plan_sha256": self.plan_digest,
                "identity": {**{key: run[key] for key in ("profile", "scenario_sha256",
                             "trace_sha256", "traffic_seed", "fault_seed", "offered")},
                             "policy_sha256": run.get("policy_sha256"),
                             "simulator_commit": self.plan["commit"],
                             "binary_sha256": self.plan["binary_sha256"]},
                "original": original,
                "artifacts": [{"path": raw.name, "kind": "raw", **original}],
            }
            self.receipt(i).write_bytes(index.canonical(receipt))

    def receipt(self, i):
        return self.receipts / f"c07-{i}.json"

    def append(self, anchor, length):
        return index.append(self.index_path, self.plan_digest, anchor, self.receipts,
                            self.artifacts, length)

    def audit(self, anchor, *, require_complete=False, path=None, receipts=None):
        return index.audit(path or self.index_path, self.plan_path, self.plan_digest, anchor,
                           self.artifacts, receipts=receipts, require_complete=require_complete)

    def test_two_batches_only_read_new_receipts_and_one_tip(self):
        first = self.append(self.empty, 2)
        second = self.append(first["checkpoint_sha256"], 2)
        self.assertEqual(first["work"]["tip_rows_read"], 0)
        self.assertEqual(second["work"]["tip_rows_read"], 1)
        self.assertEqual(second["work"]["receipts_read"], 2)
        self.assertEqual(second["work"]["plan_entries_read"], 2)
        self.assertEqual(second["checkpoint"]["indexed"], 4)
        audit = self.audit(second["checkpoint_sha256"], require_complete=True, receipts=self.receipts)
        self.assertEqual(audit["checkpoint_sha256"], second["checkpoint_sha256"])
        self.assertEqual(audit["work"]["receipts_read"], 8)

    def test_concurrent_writers_cannot_advance_the_same_external_checkpoint_twice(self):
        def publish():
            try:
                return self.append(self.empty, 2)
            except ValueError as failure:
                return str(failure)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: publish(), range(2)))
        successes = [result for result in results if isinstance(result, dict)]
        errors = [result for result in results if isinstance(result, str)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("external anchor", errors[0])
        self.assertEqual(self.audit(successes[0]["checkpoint_sha256"])["checkpoint"]["indexed"], 2)

    def test_missing_or_corrupt_new_evidence_rolls_back_entire_batch(self):
        # The first receipt passes but the second cannot be read.
        missing = self.receipt(1).read_bytes()
        self.receipt(1).unlink()
        with self.assertRaises(FileNotFoundError):
            self.append(self.empty, 2)
        self.assertEqual(self.audit(self.empty)["checkpoint"]["indexed"], 0)
        self.receipt(1).write_bytes(missing)
        artifact = self.artifacts / "evidence-1.jsonl"
        original = artifact.read_bytes()
        artifact.write_bytes(b"X" + original[1:])
        with self.assertRaisesRegex(ValueError, "artifact SHA-256 mismatch"):
            self.append(self.empty, 2)
        self.assertEqual(self.audit(self.empty)["checkpoint"]["indexed"], 0)
        artifact.write_bytes(original)
        self.assertEqual(self.append(self.empty, 2)["checkpoint"]["indexed"], 2)

    def test_tip_check_rejects_stale_anchor_and_tampered_tip(self):
        first = self.append(self.empty, 2)
        anchor = first["checkpoint_sha256"]
        with self.assertRaisesRegex(ValueError, "external anchor"):
            self.append(self.empty, 1)
        with sqlite3.connect(self.index_path) as db:
            db.execute("UPDATE receipt SET payload=? WHERE position=2", (b"x",))
        with self.assertRaisesRegex(ValueError, "invalid receipt hash chain"):
            self.append(anchor, 1)

    def test_cached_next_plan_row_is_authenticated_before_receipt(self):
        first = self.append(self.empty, 1)
        with sqlite3.connect(self.index_path) as db:
            payload = db.execute("SELECT identity FROM plan_entry WHERE position=2").fetchone()[0]
            changed = json.loads(payload)
            changed["traffic_seed"] += 1
            db.execute("UPDATE plan_entry SET identity=? WHERE position=2", (index.canonical(changed),))
        with self.assertRaisesRegex(ValueError, "cached plan proof differs"):
            self.append(first["checkpoint_sha256"], 1)

    def test_integral_audit_detects_historical_tampering_and_missing_files(self):
        anchor = self.append(self.empty, 4)["checkpoint_sha256"]
        path = self.artifacts / "evidence-0.jsonl"
        original = path.read_bytes()
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.audit(anchor, require_complete=True)
        path.write_bytes(original)
        self.receipt(0).write_bytes(index.canonical({}))
        with self.assertRaisesRegex(ValueError, "authoritative receipt differs"):
            self.audit(anchor, receipts=self.receipts)
        with sqlite3.connect(self.index_path) as db:
            db.execute("UPDATE receipt SET payload=? WHERE position=1", (b"x",))
        with self.assertRaisesRegex(ValueError, "invalid receipt hash chain"):
            self.audit(anchor)

    def test_recover_matches_external_anchor_and_never_overwrites(self):
        old = self.root / "old.sqlite"
        shutil.copyfile(self.index_path, old)
        old.chmod(0o600)
        anchor = self.append(self.empty, 4)["checkpoint_sha256"]
        with self.assertRaisesRegex(ValueError, "external anchor"):
            self.audit(anchor, path=old)
        target = self.root / "fresh.sqlite"
        with self.assertRaisesRegex(ValueError, "do not reproduce"):
            index.recover(target, self.plan_path, self.plan_digest, "0" * 64, self.receipts,
                          self.artifacts, 4)
        self.assertFalse(target.exists())
        recovery = index.recover(target, self.plan_path, self.plan_digest, anchor, self.receipts,
                                 self.artifacts, 4)
        self.assertEqual(recovery["checkpoint_sha256"], anchor)
        self.assertEqual(self.audit(anchor, path=target)["checkpoint"]["indexed"], 4)
        before = target.read_bytes()
        with self.assertRaises(FileExistsError):
            index.recover(target, self.plan_path, self.plan_digest, anchor, self.receipts,
                          self.artifacts, 4)
        self.assertEqual(target.read_bytes(), before)

    def test_archive_manifest_must_bind_both_exact_digest_pairs(self):
        value = json.loads(self.receipt(0).read_bytes())
        compressed = b"external compressed artifact for index linkage fixture"
        stored = {"bytes": len(compressed), "sha256": index.sha256(compressed)}
        manifest = {
            "schema_version": 1, "raw": dict(value["original"], bytes=0),
            "compressed": {**stored, "codec": "zstd", "level": 1, "threads": 1, "encoder": "fixture"},
        }
        (self.artifacts / "entry.zst").write_bytes(compressed)
        value["artifacts"] = [{"kind": "archive_payload", "path": "entry.zst", **stored}]

        def update_receipt():
            raw = index.canonical(manifest)
            (self.artifacts / "archive.json").write_bytes(raw)
            value["artifacts"] = value["artifacts"][:1] + [{
                "kind": "archive_manifest", "path": "archive.json",
                "bytes": len(raw), "sha256": index.sha256(raw),
            }]
            self.receipt(0).write_bytes(index.canonical(value))

        update_receipt()
        with self.assertRaisesRegex(ValueError, "archive manifest does not bind"):
            self.append(self.empty, 1)
        manifest["raw"] = value["original"]
        update_receipt()
        self.assertEqual(self.append(self.empty, 1)["checkpoint"]["indexed"], 1)

    def test_external_plan_pinning_and_unsafe_artifact_path(self):
        self.plan_path.write_bytes(self.plan_path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "external C07 plan SHA-256"):
            self.audit(self.empty)
        payload = json.loads(self.receipt(0).read_bytes())
        payload["artifacts"][0]["path"] = "../receipts/c07-0.json"
        self.receipt(0).write_bytes(index.canonical(payload))
        with self.assertRaisesRegex(ValueError, "unsafe relative file path"):
            self.append(self.empty, 1)


if __name__ == "__main__":
    unittest.main()

import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sces_crypto
import sces_receipts as receipts

spec = importlib.util.spec_from_file_location(
    "sces_rclone", ROOT / "docs/phase2/sces-rclone-pi/sces-rclone-transfer.py")
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class FakeDrive:
    folder = "folder"
    owner = "owner"
    free = worker.RESERVE + 10000

    def __init__(self):
        self.uploads = self.lookups = 0
        self.data = None
        self.fail = None
        self.item = {"id": "object", "parents": [self.folder]}

    def admission(self):
        return self.free

    def verify_empty(self):
        if self.data is not None:
            raise ValueError("folder not empty")

    def lookup(self, name):
        self.lookups += 1
        self.item.update(name=name)
        return self.item.copy() if self.data is not None else None

    def upload(self, source, name, size):
        self.uploads += 1
        if self.fail != "before":
            self.data = source.read_bytes()
            self.item["size"] = str(size)
        if self.fail:
            raise OSError("simulated interruption")

    def verify_private(self, item, physical_id, parent):
        if item["parents"] != [parent] or physical_id != self.item["id"]:
            raise ValueError("parent or identity")
        if self.fail == "privacy":
            raise ValueError("shared")

    def readback(self, physical_id, path, size):
        assert physical_id == self.item["id"]
        path.write_bytes(self.data)

    def get(self, endpoint, **params):
        return self.item.copy()


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "sces-state"
        self.raw = receipts.digest(b"raw")
        self.key = b"k" * 32
        clear = self.root / "clear"
        clear.write_bytes(b"stored")
        self.stored = receipts.digest(clear.read_bytes())
        self.name = sces_crypto.opaque_name(self.key, "object", self.stored)
        reserved = self.root / "reserved"
        reserved.mkdir(mode=0o700)
        self.source = reserved / self.name
        sces_crypto.transfer("object", False, self.key, clear, self.stored, self.source)
        self.source.chmod(0o600)
        self.digest = receipts.digest(self.source.read_bytes())
        self.size = self.source.stat().st_size
        draft = self.root / "draft"
        draft.write_bytes(receipts.canonical({
            "schema_version": 1, "codec": "zstd-l1", "raw_sha256": self.raw, "raw_bytes": 3,
            "segments": [{"index": 0, "raw_sha256": self.raw, "raw_bytes": 3,
                          "stored_sha256": self.stored, "stored_bytes": 6}],
        }))
        self.sces("register", draft=draft)
        self.sces("reserve", raw_sha256=self.raw, stored_sha256=self.stored,
                  ciphertext_sha256=self.digest, ciphertext_bytes=self.size)
        request = self.root / "pending.json"
        request.write_text(json.dumps({"name": self.name}))
        request.chmod(0o600)
        self.drive = FakeDrive()
        self.db = worker.ledger(self.root)
        self.addCleanup(lambda: self.db.close())
        worker.initialize(self.db, self.drive, 1000)
        (self.root / "capacity.sqlite").chmod(0o600)

    def sces(self, command, **params):
        with receipts.locked_state(self.state) as root:
            return receipts.run(root, SimpleNamespace(command=command, **params))

    def run_transfer(self):
        worker.transfer(self.root, self.db, self.drive)

    def debit(self):
        return self.db.execute("SELECT bytes, physical_id FROM debits").fetchall()

    def test_lost_acknowledgment_reopens_ledger_and_confirms_after_aead(self):
        self.drive.fail = "after"
        with self.assertRaises(OSError):
            self.run_transfer()
        self.assertEqual(self.debit(), [(self.size, None)])
        self.db.close()
        self.db = worker.ledger(self.root)
        self.drive.fail = None
        self.run_transfer()
        self.run_transfer()
        self.assertEqual((self.drive.uploads, self.drive.lookups), (1, 3))
        self.assertEqual(self.debit(), [(self.size, "object")])
        readback = self.root / "readback" / self.name
        opened = self.root / "opened"
        with self.assertRaises(ValueError) as failed:
            sces_crypto.transfer("object", True, b"x" * 32, readback, self.stored, opened,
                                 expected_seal=(self.digest, self.size))
        self.assertIn("authentic", str(failed.exception).lower())
        self.assertTrue((self.state / "pending.json").exists())
        sces_crypto.transfer("object", True, self.key, readback, self.stored, opened,
                             expected_seal=(self.digest, self.size))
        confirmation = self.sces("confirm", stored_sha256=self.stored,
                                 readback=readback, remote_ref="object")
        self.assertEqual(confirmation["status"], "confirmed")
        self.assertFalse((self.state / "pending.json").exists())

    def test_absent_uncertain_upload_stays_reserved(self):
        self.drive.fail = "before"
        with self.assertRaises(OSError):
            self.run_transfer()
        self.drive.fail = None
        with self.assertRaisesRegex(ValueError, "reconcile"):
            self.run_transfer()
        self.assertEqual(self.drive.uploads, 1)
        self.assertEqual(self.debit(), [(self.size, None)])

    def test_readback_conflict_never_overwrites(self):
        self.run_transfer()
        self.drive.data = b"!" * self.size
        with self.assertRaisesRegex(ValueError, "hash"):
            self.run_transfer()
        self.assertEqual(self.drive.uploads, 1)
        self.assertEqual((self.root / "readback" / self.name).read_bytes(), self.source.read_bytes())

    def test_live_quota_drops_below_remaining_window(self):
        self.drive.free = worker.RESERVE + self.size
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.run_transfer()
        self.assertEqual(self.debit(), [])

    def test_window_exhausted_even_with_live_capacity(self):
        self.db.execute("UPDATE anchor SET budget=?", (self.size - 1,))
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.run_transfer()
        self.assertEqual(self.drive.uploads, 0)

    def test_privacy_and_identity_rechecked_on_reentry(self):
        self.run_transfer()
        self.drive.fail = "privacy"
        with self.assertRaisesRegex(ValueError, "shared"):
            self.run_transfer()
        self.drive.fail = None
        self.drive.item["id"] = "replacement"
        with self.assertRaisesRegex(ValueError, "physical ID changed"):
            self.run_transfer()

    def test_unledgered_name_never_adopted(self):
        self.drive.data = self.source.read_bytes()
        with self.assertRaisesRegex(ValueError, "unledgered"):
            self.run_transfer()
        self.assertEqual(self.debit(), [])

    def test_anchor_cannot_be_reset(self):
        with self.assertRaises(sqlite3.IntegrityError):
            worker.initialize(self.db, self.drive, 2000)

    def test_ledger_allows_only_one_unresolved_write(self):
        self.drive.fail = "before"
        with self.assertRaises(OSError):
            self.run_transfer()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO debits(name, digest, bytes) VALUES (?, ?, ?)",
                            ("second", self.digest, self.size))
        self.assertEqual(self.debit(), [(self.size, None)])

    def test_readback_receipt_conflict_is_preserved(self):
        self.run_transfer()
        path = (self.root / "readback" / self.name).with_suffix(".json")
        original = path.read_bytes()
        divergent = original.replace(b'"id": "object"', b'"id": "wrong"')
        self.assertNotEqual(original, divergent)
        path.write_bytes(divergent)
        with self.assertRaisesRegex(ValueError, "receipt conflicts"):
            self.run_transfer()
        self.assertEqual(path.read_bytes(), divergent)
        self.assertEqual(self.drive.uploads, 1)

    def test_fifo_is_rejected_before_processing_reserved_source(self):
        self.source.unlink()
        os.mkfifo(self.source, 0o600)
        with self.assertRaisesRegex(ValueError, "state must be private"):
            self.run_transfer()
        self.assertEqual(self.drive.uploads, 0)


class DriveContractTests(unittest.TestCase):
    def setUp(self):
        self.drive = worker.Drive.__new__(worker.Drive)
        self.drive.folder = "folder"
        self.drive.owner = "owner"
        self.drive.get = Mock()

    def test_lookup_is_exact_and_bounded_at_large_cardinality(self):
        self.drive.get.return_value = {"files": []}
        for index in range(1000):
            self.assertIsNone(self.drive.lookup(f"{index:064x}"))
        self.assertEqual(self.drive.get.call_count, 1000)
        for call in self.drive.get.call_args_list:
            self.assertEqual(call.args, ("files",))
            self.assertEqual(call.kwargs["pageSize"], 2)
            self.assertRegex(call.kwargs["q"],
                             r"^'folder' in parents and name = '[a-f0-9]{64}' and trashed = false$")
        for response in ({"files": [], "incompleteSearch": True},
                         {"files": [], "nextPageToken": "small"},
                         {"files": [{}, {}]}):
            self.drive.get.return_value = response
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                self.drive.lookup("a" * 64)

    def test_owner_parent_privacy_and_acl(self):
        item = dict(id="folder", parents=["root"], ownedByMe=True, shared=False,
                    trashed=False, mimeType=worker.FOLDER)
        self.drive.get.return_value = {
            "permissions": [{"id": "owner", "type": "user", "role": "owner"}]}
        self.drive.verify_private(item, "folder", "root", folder=True)
        for fields in ({"parents": ["other"]}, {"shared": True}, {"trashed": True},
                       {"ownedByMe": False}, {"id": "other"}):
            with self.assertRaisesRegex(ValueError, "privacy"):
                self.drive.verify_private({**item, **fields}, "folder", "root", folder=True)
        self.drive.get.return_value["permissions"].append(
            {"id": "other", "type": "user", "role": "writer"})
        with self.assertRaisesRegex(ValueError, "ACL"):
            self.drive.verify_private(item, "folder", "root", folder=True)

    def test_account_mismatch_stops_before_folder_access(self):
        self.drive.get.return_value = {"user": {"permissionId": "wrong"}}
        with self.assertRaisesRegex(ValueError, "account"):
            self.drive.admission()
        self.assertEqual(self.drive.get.call_count, 1)

    def test_upload_limit_is_in_bytes(self):
        self.drive.rclone = Mock()
        self.drive.upload(Path("/fixture"), "a" * 64, 37)
        args = self.drive.rclone.call_args.args
        self.assertEqual(args[args.index("--max-transfer") + 1], "37B")

    def test_drive_byte_counts_reject_lossy_or_overflowing_values(self):
        self.assertEqual(worker.drive_bytes("658800"), 658800)
        for value in (True, 1.5, "-1", "7e3", "９", str(1 << 63)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                worker.drive_bytes(value)


if __name__ == "__main__":
    unittest.main()

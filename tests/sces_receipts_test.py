import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sces_receipts as receipts


def segment(index, name, raw_bytes):
    return {
        "index": index,
        "raw_sha256": receipts.digest(name.encode()),
        "raw_bytes": raw_bytes,
        "stored_sha256": receipts.digest(("compressed:" + name).encode()),
        "stored_bytes": len(name) + 5,
    }


class SCESReceiptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.state = self.home / "state"
        self.final = self.home / "manifest.json"
        self.readback = self.home / "readback.bin"
        self.blocks = [segment(0, "first", receipts.RAW_BLOCK), segment(1, "last", 5)]
        self.raw = receipts.digest(b"first-last")

    def step(self, command, **options):
        with receipts.locked_state(self.state) as root:
            return receipts.run(root, SimpleNamespace(command=command, **options))

    def register(self, raw, segments):
        draft = self.home / f"draft-{raw}.json"
        value = {"schema_version": 1, "codec": "zstd-l1", "raw_sha256": raw,
                 "raw_bytes": sum(row["raw_bytes"] for row in segments), "segments": segments}
        draft.write_bytes(receipts.canonical(value))
        self.step("register", draft=draft)
        return value

    def reserve(self, row, payload):
        return self.step("reserve", raw_sha256=self.raw, stored_sha256=row["stored_sha256"],
                         ciphertext_sha256=receipts.digest(payload), ciphertext_bytes=len(payload))

    def confirm(self, row, payload, remote):
        self.readback.write_bytes(payload)
        return self.step("confirm", stored_sha256=row["stored_sha256"], readback=self.readback,
                         remote_ref=remote)

    def send_objects(self):
        for position, row in enumerate(self.blocks):
            payload = f"sealed-object-{position}".encode()
            self.reserve(row, payload)
            self.confirm(row, payload, f"opaque_object_{position}")

    def test_one_pending_transfer_and_readback_gate(self):
        self.register(self.raw, self.blocks)
        self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 0)
        first = self.reserve(self.blocks[0], b"seal1")
        self.assertEqual(self.step("next", raw_sha256=self.raw), first)
        with self.assertRaisesRegex(ValueError, "pending"):
            self.reserve(self.blocks[1], b"seal2")
        with self.assertRaisesRegex(ValueError, "pinned ciphertext"):
            self.confirm(self.blocks[0], b"wrong", "opaqueId")
        with self.assertRaisesRegex(ValueError, "before finalizing"):
            self.step("finalize", raw_sha256=self.raw, output=self.final)
        self.assertEqual(self.confirm(self.blocks[0], b"seal1", "opaqueId")["status"], "confirmed")
        self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 1)
        self.assertFalse(self.final.exists())
        self.reserve(self.blocks[1], b"seal2")
        with self.assertRaisesRegex(ValueError, "already belongs"):
            self.confirm(self.blocks[1], b"seal2", "opaqueId")
        with self.assertRaisesRegex(ValueError, "without URL"):
            self.confirm(self.blocks[1], b"seal2", "https://example.org/token")
        self.confirm(self.blocks[1], b"seal2", "opaqueId2")
        self.assertEqual(self.step("next", raw_sha256=self.raw)["status"], "complete")

    def test_shared_object_confirmed_once_across_plans(self):
        self.register(self.raw, self.blocks)
        another = self.blocks[0]["raw_sha256"]
        self.register(another, [self.blocks[0]])
        self.reserve(self.blocks[0], b"sealed-first")
        self.assertEqual(self.step("next", raw_sha256=another)["status"], "blocked")
        self.confirm(self.blocks[0], b"sealed-first", "sharedOpaqueID")
        self.assertEqual(self.step("next", raw_sha256=another)["status"], "complete")
        self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 1)

    def test_final_delivery_independent_of_index_and_immutable(self):
        frozen = self.register(self.raw, self.blocks)
        self.send_objects()
        prepared = self.step("finalize", raw_sha256=self.raw, output=self.final)
        value = json.loads(self.final.read_bytes())
        self.assertEqual(value["draft"], frozen)
        self.assertEqual([r["stored_sha256"] for r in value["objects"]],
                         [segment["stored_sha256"] for segment in self.blocks])
        self.assertEqual(prepared["manifest_sha256"], receipts.digest(self.final.read_bytes()))
        with self.assertRaisesRegex(ValueError, "prepared from"):
            self.step("reserve-final", raw_sha256=self.raw, manifest_sha256="0" * 64,
                      ciphertext_sha256="1" * 64, ciphertext_bytes=4)

        payload = b"encrypted final"
        final_pin = receipts.digest(payload)
        self.step("reserve-final", raw_sha256=self.raw, manifest_sha256=prepared["manifest_sha256"],
                  ciphertext_sha256=final_pin, ciphertext_bytes=len(payload))
        self.readback.write_bytes(payload)
        with self.assertRaisesRegex(ValueError, "externally pinned"):
            self.step("confirm-final", raw_sha256=self.raw, readback=self.readback,
                      expected_ciphertext_sha256="0" * 64, expected_ciphertext_bytes=len(payload),
                      remote_ref="opaqueFinalId")
        options = {"raw_sha256": self.raw, "readback": self.readback, "expected_ciphertext_sha256": final_pin,
                   "expected_ciphertext_bytes": len(payload), "remote_ref": "opaqueFinalId"}
        delivered = self.step("confirm-final", **options)
        self.assertEqual(self.step("confirm-final", **options), delivered)
        self.assertFalse((self.state / "pending.json").exists())
        (self.state / "index.sqlite").unlink()
        self.assertEqual(self.step("status", raw_sha256=self.raw), delivered)
        self.assertEqual(self.step("rebuild"), {"status": "rebuilt", "plans": 1,
                                                "receipts": 2, "deliveries": 1})
        self.assertEqual(self.step("next", raw_sha256=self.raw)["status"], "complete")
        inode = self.final.stat().st_ino
        self.step("finalize", raw_sha256=self.raw, output=self.final)
        self.assertEqual(self.final.stat().st_ino, inode)

    def test_replays_one_pending_index_write_without_rescanning_authorities(self):
        self.register(self.raw, self.blocks)
        self.reserve(self.blocks[0], b"cipher1")
        before = receipts.replay_intent

        def interrupt(root, db):
            if (root / ".intent.json").exists():
                raise RuntimeError("injected process stop before updating index")
            before(root, db)

        with patch.object(receipts, "replay_intent", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                self.confirm(self.blocks[0], b"cipher1", "opaqueStored")
        self.assertTrue((self.state / ".intent.json").exists())
        self.assertTrue((self.state / "pending.json").exists())
        with patch.object(receipts, "rebuild", side_effect=AssertionError("unexpected rescan")):
            self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 1)
        self.assertFalse((self.state / ".intent.json").exists())
        self.assertFalse((self.state / "pending.json").exists())

    def test_rebuild_removes_recognized_stale_sidecars_only(self):
        self.register(self.raw, self.blocks)
        self.reserve(self.blocks[0], b"cipher1")
        self.confirm(self.blocks[0], b"cipher1", "opaqueStored")
        sidecars = [self.state / f"index.sqlite-{suffix}" for suffix in ("journal", "wal", "shm")]
        for path in sidecars:
            path.write_bytes(b"stale SQLite cache")
        other = self.state / "index.sqlite-unrelated"
        other.write_bytes(b"keep")
        self.assertEqual(self.step("rebuild")["receipts"], 1)
        self.assertTrue(all(not path.exists() for path in sidecars))
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 1)

    def test_rebuild_refuses_nonregular_sidecar_without_removing_any(self):
        self.register(self.raw, self.blocks)
        regular = self.state / "index.sqlite-journal"
        regular.write_bytes(b"stale")
        link = self.state / "index.sqlite-shm"
        link.symlink_to(self.home / "unrelated")
        with self.assertRaisesRegex(ValueError, "regular owner-controlled"):
            self.step("rebuild")
        self.assertTrue(link.is_symlink())
        self.assertEqual(regular.read_bytes(), b"stale")
        self.assertFalse((self.state / receipts.REBUILD_MARKER).exists())

    def test_interrupted_cache_swap_requires_rebuild_before_reuse(self):
        self.register(self.raw, self.blocks)
        sidecar = self.state / "index.sqlite-journal"
        sidecar.write_bytes(b"stale")
        with patch.object(receipts.os, "replace", side_effect=RuntimeError("injected swap interruption")):
            with self.assertRaisesRegex(RuntimeError, "injected"):
                self.step("rebuild")
        self.assertFalse(sidecar.exists())
        self.assertTrue((self.state / receipts.REBUILD_MARKER).exists())
        with self.assertRaisesRegex(ValueError, "replacement was interrupted"):
            self.step("next", raw_sha256=self.raw)
        self.assertEqual(self.step("rebuild")["plans"], 1)
        self.assertFalse((self.state / receipts.REBUILD_MARKER).exists())
        self.assertEqual(self.step("next", raw_sha256=self.raw)["index"], 0)

    def test_rejects_draft_and_dereference_tampering(self):
        self.register(self.raw, self.blocks)
        self.reserve(self.blocks[0], b"cipher1")
        underlying = self.home / "opaque"
        underlying.write_bytes(b"cipher1")
        self.readback.symlink_to(underlying)
        with self.assertRaises(OSError):
            self.step("confirm", stored_sha256=self.blocks[0]["stored_sha256"],
                      readback=self.readback, remote_ref="ref")
        self.readback.unlink()
        self.confirm(self.blocks[0], b"cipher1", "ref")
        immutable = self.state / "receipts" / (self.blocks[0]["stored_sha256"] + ".json")
        immutable.write_bytes(immutable.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "not canonical"):
            self.step("rebuild")


if __name__ == "__main__":
    unittest.main()

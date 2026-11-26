import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from drive_transport import RcloneStore, TransportError


class RcloneStoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.destination = self.root / "remote"
        self.destination.mkdir()
        self.config = self.root / "rclone.conf"
        self.config.touch(mode=0o600)
        self.config.write_text("[swsc]\ntype = local\n")

    def local(self, **options):
        return RcloneStore(self.config, f"swsc:{self.destination}", drive=False, **options)

    @unittest.skipUnless(shutil.which("rclone"), "rclone required")
    def test_local_round_trip_destination_preserved_and_budget_charged(self):
        store = self.local(transfer_limit=14)
        key = f"v1/af/{'a' * 64}/parts/00000000.bin"
        self.assertIsNone(store.size(key))
        store.put(key, bytes((0, 255, 18, 11, 1, 2, 3)))
        self.assertEqual(store.size(key), 7)
        with self.assertRaises(FileExistsError):
            store.put(key, b"1234567")
        with self.assertRaisesRegex(TransportError, "requested size limit"):
            store.get(key, 6)
        self.assertEqual(store.get(key, 7), bytes((0, 255, 18, 11, 1, 2, 3)))
        with self.assertRaisesRegex(TransportError, "budget"):
            store.get(key, 7)
        self.assertEqual({key: value for key, value in store.counts.items() if key != "commands"},
                         {"upload_bytes": 7, "download_bytes": 7,
                          "upload_attempts": 1, "download_attempts": 1})
        previous_commands = store.counts["commands"]
        self.assertEqual(store.size(key), 7)
        self.assertEqual(store.counts["commands"], previous_commands + 1)
        self.assertTrue(store.quota()["available"])

    def test_local_path_rejects_links(self):
        store = self.local()
        (self.destination / "alias").symlink_to(self.root)
        with self.assertRaisesRegex(TransportError, "unexpected type"):
            store.put("alias/outside", b"opaque")
        self.assertFalse((self.root / "outside").exists())

    def test_duplicate_or_inaccessible_name_never_treated_as_missing(self):
        store = self.local()
        listing = json.dumps([{"Name": "same", "IsDir": True}] * 2).encode()
        with patch.object(store, "_run", return_value=listing), self.assertRaisesRegex(
            TransportError, "ambiguous"
        ):
            store.size("same/archive")
        with patch.object(store, "_run", side_effect=TransportError("rclone lsjson failed (exit 1)")), (
            self.assertRaises(TransportError)
        ):
            store.size("missing")

    def test_drive_config_must_be_private_dedicated_and_least_scope(self):
        template = "[swsc]\ntype = drive\nscope = {}\nroot_folder_id = fakefolderid123\ntoken = local-test-only\n"
        self.config.write_text(template.format("drive"))
        with self.assertRaisesRegex(ValueError, "drive.file"):
            RcloneStore(self.config, "swsc:")
        self.config.write_text(template.format("drive.file"))
        with self.assertRaisesRegex(ValueError, "drive.file"):
            RcloneStore(self.config, "swsc:other")
        RcloneStore(self.config, "swsc:")
        self.config.write_text(template.format("drive.file") + "\n[another]\ntype=local\n")
        with self.assertRaisesRegex(ValueError, "only the dedicated remote"):
            RcloneStore(self.config, "swsc:")
        self.config.chmod(0o640)
        with self.assertRaisesRegex(ValueError, "owner-only"):
            RcloneStore(self.config, "swsc:")

    def test_key_bounds_and_unknown_capacity(self):
        store = self.local()
        for key in ("../bad", "/outside", "prefix//name", "x/../name", "remote:other"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                store.size(key)
        with patch.object(store, "_run", return_value=b'{"used":22}'):
            self.assertEqual(store.quota(), {"total": None, "free": None, "used": 22, "available": False})
        with patch.object(store, "_run", return_value=b'{"free":true}'), self.assertRaises(TransportError):
            store.quota()

    def test_bounded_capture_and_redacted_errors(self):
        executable = self.root / "fake-rclone"
        executable.write_text("#!/bin/sh\nprintf '%s' '01234'\nprintf '%s' 'TOKEN_TEST_ONLY' >&2\nexit 1\n")
        executable.chmod(0o700)
        store = self.local(executable=executable)
        with self.assertRaisesRegex(TransportError, "output limit"):
            store._run(("cat", "swsc:x"), 3)
        with self.assertRaisesRegex(TransportError, r"rclone cat failed \(exit 1\)") as captured:
            store._run(("cat", "swsc:x"), 7)
        self.assertNotIn("TOKEN_TEST_ONLY", str(captured.exception))


if __name__ == "__main__":
    unittest.main()

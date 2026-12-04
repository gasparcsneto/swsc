from concurrent.futures import ThreadPoolExecutor
import hashlib
from importlib.util import find_spec
import io
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
if find_spec("cryptography") is not None:
    import sces_storage as storage
else:
    storage = None


@unittest.skipUnless(storage and shutil.which("zstd") and
                     (sys.platform == "darwin" or hasattr(os, "memfd_create")), "needs SCES crypto")
class StorageTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        # The standard CI runner tests reserve policy without supplying a 100 GiB disk.
        self.enterContext(patch.object(storage.shutil, "disk_usage",
                                       return_value=SimpleNamespace(free=200 << 30)))
        self.store = storage.Storage(self.root, bytes(32))
        self.id = "a" * 64
        self.raw = b"synthetic" * 101
        self.sha = hashlib.sha256(self.raw).hexdigest()

    def put(self):
        return self.store.put(self.id, io.BytesIO(self.raw), len(self.raw), self.sha)

    def test_dedup_order_and_idempotency(self):
        self.raw = b"a" * (2 * storage.BLOCK) + b"final"
        self.sha = storage.digest(self.raw)
        first = self.put()
        self.assertEqual(first["members"][0], first["members"][1])
        self.assertEqual(b"".join(self.store.read(self.id)), self.raw)
        self.assertEqual(next(self.store.read(self.id, ordinal=2)), b"final")
        path = self.store.path(self.id)
        inode = path.stat().st_ino
        self.assertEqual(self.put(), first)
        self.assertEqual(path.stat().st_ino, inode)
        with self.assertRaisesRegex(ValueError, "already represents"):
            self.store.put(self.id, io.BytesIO(b"other"), 5, storage.digest(b"other"))
        self.assertEqual(self.store.restore(self.id, "verified.raw").read_bytes(), self.raw)
        with self.assertRaises(FileExistsError):
            self.store.restore(self.id, "verified.raw")

    def test_corrupt_index_and_rebuild_without_original(self):
        self.put()
        self.store.index.write_bytes(b"broken")
        with self.assertRaises(sqlite3.DatabaseError):
            next(self.store.read(self.id, ordinal=0))
        self.assertEqual(self.store.reconcile()["containers"], 1)
        self.assertEqual(next(self.store.read(self.id, ordinal=0)), self.raw)
        self.store.index.unlink()
        self.assertEqual(self.store.reconcile()["containers"], 1)
        self.assertEqual(next(self.store.read(self.id, ordinal=0)), self.raw)

    def test_corrupt_segment_never_publishes_raw(self):
        self.put()
        final = self.store.path(self.id)
        final.chmod(0o600)
        with final.open("r+b") as file:
            byte = file.read(1)
            file.seek(0)
            file.write(bytes([byte[0] ^ 1]))
        with self.assertRaisesRegex(ValueError, "ciphertext SHA"):
            self.store.restore(self.id, "damaged.raw")
        self.assertFalse((self.root / "damaged.raw").exists())
        with self.assertRaisesRegex(ValueError, "ciphertext SHA"):
            self.store.reconcile()

    def test_nonblocking_writer_and_simulated_out_of_space(self):
        with self.store.lock():
            with self.assertRaises(BlockingIOError):
                self.put()
        insufficient = SimpleNamespace(free=0)
        with patch.object(storage.shutil, "disk_usage", return_value=insufficient):
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.put()
        self.assertFalse(self.store.path(self.id).exists())

    def test_two_publishers_have_one_active_writer(self):
        entered, release = Event(), Event()
        write = self.store.write_payload

        def hold(*args):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("fixture writer timed out")
            return write(*args)

        with patch.object(self.store, "write_payload", side_effect=hold):
            with ThreadPoolExecutor(max_workers=1) as pool:
                active = pool.submit(self.put)
                try:
                    self.assertTrue(entered.wait(5))
                    with self.assertRaises(BlockingIOError):
                        self.put()
                finally:
                    release.set()
                catalog = active.result(timeout=10)
        self.assertEqual(self.put(), catalog)

    def test_short_reads_are_assembled_and_wrong_pin_is_rejected(self):
        class Fragmented(io.BytesIO):
            def read(self, size):
                return super().read(min(size, 17))

        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.store.put(self.id, Fragmented(self.raw), len(self.raw), "f" * 64)
        self.assertFalse(self.store.path(self.id).exists())
        self.store.put(self.id, Fragmented(self.raw), len(self.raw), self.sha)
        self.assertEqual(b"".join(self.store.read(self.id)), self.raw)

    def test_sync_failure_keeps_container_recoverable_without_index(self):
        with patch.object(storage, "sync_directory", side_effect=OSError("fixture fsync")):
            with self.assertRaisesRegex(OSError, "fixture fsync"):
                self.put()
        self.assertTrue(self.store.path(self.id).exists())
        self.assertFalse(self.store.index.exists())
        self.assertEqual(self.store.reconcile()["containers"], 1)

    def test_interrupted_process_before_and_after_publication(self):
        for after in (False, True):
            id_ = ("c" if after else "b") * 64
            script = """
import io, os, sys
sys.path.insert(0, sys.argv[1])
import sces_storage
from types import SimpleNamespace
sces_storage.shutil.disk_usage = lambda path: SimpleNamespace(free=200 << 30)
store = sces_storage.Storage(sys.argv[2], bytes(32))
if sys.argv[4] == "True":
    sces_storage.sync_directory = lambda path: os._exit(73)
else:
    def interrupt(target, *args):
        target.write(b"partial")
        target.flush()
        os._exit(73)
    store.write_payload = interrupt
raw = b"fixture"
store.put(sys.argv[3], io.BytesIO(raw), len(raw), sces_storage.digest(raw))
"""
            test = subprocess.run([sys.executable, "-B", "-c", script, TOOLS, self.root, id_, str(after)],
                                  capture_output=True, timeout=30)
            self.assertEqual(test.returncode, 73, test.stderr)
            self.assertEqual(self.store.path(id_).exists(), after)
        self.assertEqual(self.store.reconcile(), {"containers": 1, "incomplete": 1})
        self.assertEqual(next(self.store.read("c" * 64, ordinal=0)), b"fixture")
        self.store.put("b" * 64, io.BytesIO(b"fixture"), 7, storage.digest(b"fixture"))
        self.assertEqual(b"".join(self.store.read("b" * 64)), b"fixture")

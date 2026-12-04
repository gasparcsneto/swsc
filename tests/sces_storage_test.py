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

    def test_idempotent_retry_checks_reserve_with_or_without_index(self):
        self.put()
        published = self.store.path(self.id)
        original = published.read_bytes()
        below = SimpleNamespace(free=storage.RESERVE - 1)
        with patch.object(storage.shutil, "disk_usage", return_value=below):
            before = self.store.index.read_bytes()
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.put()
            self.assertEqual(self.store.index.read_bytes(), before)
            self.store.index.unlink()
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.put()
            self.assertFalse(self.store.index.exists())
        self.assertEqual(published.read_bytes(), original)

    def test_capacity_drop_after_catalog_seal_prevents_publication(self):
        seal = storage.crypto.seal
        disk = SimpleNamespace(free=200 << 30)

        def drop(key, context, plain, **kwargs):
            result = seal(key, context, plain, **kwargs)
            if context.endswith(b"catalog"):
                # Still above 100 GiB, but without the SQLite allowance.
                disk.free = storage.RESERVE + len(result)
            return result

        with patch.object(storage.shutil, "disk_usage", return_value=disk), patch.object(
            storage.crypto, "seal", side_effect=drop
        ):
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.put()
        self.assertFalse(self.store.path(self.id).exists())
        self.assertFalse(self.store.index.exists())
        self.assertFalse(self.store.rebuild_marker.exists())

    def test_capacity_drop_after_marker_prevents_container_link(self):
        begin = self.store.begin_index_change
        disk = SimpleNamespace(free=200 << 30)

        def drop():
            begin()
            disk.free = storage.RESERVE

        with patch.object(storage.shutil, "disk_usage", return_value=disk), patch.object(
            self.store, "begin_index_change", side_effect=drop
        ):
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.put()
        self.assertFalse(self.store.path(self.id).exists())
        self.assertTrue(self.store.rebuild_marker.exists())
        self.assertEqual(self.store.reconcile()["containers"], 0)

    def test_capacity_drop_before_sqlite_commit_blocks_cache_use(self):
        self.put()
        first = self.store.path(self.id).read_bytes()
        second_id = "b" * 64
        record = self.store.record
        disk = SimpleNamespace(free=200 << 30)

        def drop(*args):
            record(*args)
            disk.free = storage.RESERVE

        with patch.object(storage.shutil, "disk_usage", return_value=disk), patch.object(
            self.store, "record", side_effect=drop
        ):
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.store.put(second_id, io.BytesIO(self.raw), len(self.raw), self.sha)
        self.assertTrue(self.store.path(second_id).exists())
        self.assertEqual(self.store.path(self.id).read_bytes(), first)
        with self.assertRaisesRegex(ValueError, "transition interrupted"):
            next(self.store.read(self.id, ordinal=0))
        self.assertEqual(self.store.reconcile()["containers"], 2)
        for ident in (self.id, second_id):
            self.assertEqual(next(self.store.read(ident, ordinal=0)), self.raw)

    def test_restore_serializes_against_put_restore_and_reconcile(self):
        self.put()
        entered, release = Event(), Event()
        read = self.store.read

        def hold(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("fixture restorer timed out")
            return read(*args, **kwargs)

        with patch.object(self.store, "read", side_effect=hold):
            with ThreadPoolExecutor(max_workers=1) as pool:
                active = pool.submit(self.store.restore, self.id, "first.raw")
                try:
                    self.assertTrue(entered.wait(5))
                    for operation in (self.put, lambda: self.store.restore(self.id, "second.raw"),
                                      self.store.reconcile):
                        with self.assertRaises(BlockingIOError):
                            operation()
                finally:
                    release.set()
                self.assertEqual(active.result(timeout=10).read_bytes(), self.raw)
        self.assertFalse((self.root / "second.raw").exists())

    def test_retry_with_two_containers_and_lost_or_partial_index_requires_reconcile(self):
        second_id = "b" * 64
        self.put()
        self.store.put(second_id, io.BytesIO(self.raw), len(self.raw), self.sha)
        self.store.index.unlink()
        with self.assertRaisesRegex(ValueError, "index missing"):
            self.put()
        self.assertFalse(self.store.index.exists())
        with self.assertRaisesRegex(ValueError, "index missing"):
            next(self.store.read(second_id, ordinal=0))
        self.assertEqual(b"".join(self.store.read(second_id)), self.raw)
        self.assertEqual(self.store.reconcile()["containers"], 2)
        # Simulate a partial index written by the old implementation.
        with sqlite3.connect(self.store.index) as db:
            db.execute("DELETE FROM members WHERE id=?", (second_id,))
            db.execute("DELETE FROM containers WHERE id=?", (second_id,))
        with self.assertRaisesRegex(ValueError, "incomplete index"):
            self.put()
        with self.assertRaisesRegex(ValueError, "incomplete index"):
            next(self.store.read(self.id, ordinal=0))
        self.assertEqual(self.store.reconcile()["containers"], 2)
        self.assertEqual(self.put()["raw_sha256"], self.sha)

    def make_wal(self):
        script = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
db.execute("PRAGMA wal_autocheckpoint=0")
db.execute("DELETE FROM members")
db.commit()
os._exit(73)
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, self.store.index],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 73, result.stderr)
        return {path.name: path.read_bytes() for path in self.store.sidecars()}

    def test_interrupted_rebuild_preserves_wal_and_blocks_old_index(self):
        self.put()
        sidecars = self.make_wal()
        self.assertEqual(set(sidecars), {"index.sqlite-wal", "index.sqlite-shm"})
        script = """
import os, sys
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import sces_storage
sces_storage.shutil.disk_usage = lambda path: SimpleNamespace(free=200 << 30)
store = sces_storage.Storage(sys.argv[2], bytes(32))
sces_storage.os.replace = lambda *paths: os._exit(74)
store.reconcile()
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, TOOLS, self.root],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 74, result.stderr)
        self.assertTrue(self.store.rebuild_marker.exists())
        self.assertEqual(self.store.sidecars(), [])
        quarantine, = self.root.glob(".index-sidecars-*")
        for name, data in sidecars.items():
            self.assertEqual((quarantine / name).read_bytes(), data)
        with self.assertRaisesRegex(ValueError, "transition interrupted"):
            self.put()
        with self.assertRaisesRegex(ValueError, "transition interrupted"):
            next(self.store.read(self.id, ordinal=0))
        self.assertEqual(b"".join(self.store.read(self.id)), self.raw)
        self.assertEqual(self.store.reconcile()["containers"], 1)
        self.assertFalse(self.store.rebuild_marker.exists())
        self.assertEqual(next(self.store.read(self.id, ordinal=0)), self.raw)

    def test_reconcile_with_live_wal_files_and_unsafe_sidecar(self):
        self.put()
        sidecars = self.make_wal()
        self.assertTrue(sidecars)
        unsafe = self.root / "index.sqlite-journal"
        unsafe.symlink_to(self.store.path(self.id))
        with self.assertRaisesRegex(ValueError, "invalid SQLite path"):
            self.store.reconcile()
        self.assertEqual({p.name for p in self.store.sidecars()}, {*sidecars, unsafe.name})
        unsafe.unlink()
        self.assertEqual(self.store.reconcile()["containers"], 1)
        self.assertEqual(next(self.store.read(self.id, ordinal=0)), self.raw)

    def test_rebuild_below_reserve_keeps_index_and_sidecars_unchanged(self):
        self.put()
        sidecars = self.make_wal()
        index = self.store.index.read_bytes()
        disk = SimpleNamespace(free=storage.RESERVE - 1)
        with patch.object(storage.shutil, "disk_usage", return_value=disk):
            with self.assertRaisesRegex(OSError, "100 GiB"):
                self.store.reconcile()
        self.assertFalse(self.store.rebuild_marker.exists())
        self.assertEqual(self.store.index.read_bytes(), index)
        self.assertEqual({path.name: path.read_bytes() for path in self.store.sidecars()}, sidecars)

    def test_failed_sync_after_replacement_keeps_marker_until_retry(self):
        self.put()
        self.store.index.unlink()
        sync = storage.sync_directory

        def fail_after_replace(path):
            if path.name.startswith(".index-"):
                self.assertTrue(self.store.index.exists())
                raise OSError("fixture directory sync")
            sync(path)

        with patch.object(storage, "sync_directory", side_effect=fail_after_replace):
            with self.assertRaisesRegex(OSError, "fixture directory sync"):
                self.store.reconcile()
        self.assertTrue(self.store.rebuild_marker.exists())
        with self.assertRaisesRegex(ValueError, "transition interrupted"):
            next(self.store.read(self.id, ordinal=0))
        self.assertEqual(self.store.reconcile()["containers"], 1)
        self.assertEqual(next(self.store.read(self.id, ordinal=0)), self.raw)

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

from contextlib import redirect_stderr
import hashlib
import io
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
if find_spec("cryptography") is not None:
    from drive_archive import Archive
else:
    Archive = None


class MemoryStore:
    def __init__(self):
        self.objects = {}
        self.failed_read = None
        self.failed_write = None
        self.free = 1 << 30

    def size(self, key):
        return len(self.objects[key]) if key in self.objects else None

    def get(self, key, limit):
        if self.failed_read and key.endswith(self.failed_read):
            raise OSError("interrupted read")
        value = self.objects[key]
        if len(value) > limit:
            raise ValueError("oversized remote object")
        return value

    def put(self, key, value):
        if key in self.objects:
            raise FileExistsError
        self.objects[key] = value
        if self.failed_write and key.endswith(self.failed_write):
            raise OSError("interrupted write acknowledgement")

    def quota(self):
        return {"total": 1 << 30, "free": self.free, "available": self.free is not None}


@unittest.skipUnless(
    Archive and shutil.which("zstd") and (sys.platform == "darwin" or hasattr(os, "memfd_create")),
    "requires cryptography, zstd, and Darwin or Linux memory files",
)
class DriveArchiveTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="swsc-drive-test-")
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.raw = b"scientific-observation\n" * 4
        self.source = self.root / "source.ndjson"
        self.source.write_bytes(self.raw)
        self.digest = hashlib.sha256(self.raw).hexdigest()
        self.key = bytes(range(32))
        self.store = MemoryStore()
        self.archive = self.open_archive()
        self.output = self.root / "output.ndjson"

    def open_archive(self):
        return Archive(self.store, self.key, part_bytes=32)

    def run_timeout_cli(self, operation, arguments, hook, failure_at):
        import drive_archive

        key = self.root / "key"
        key.write_bytes(self.key)
        key.chmod(0o600)
        argv = ["drive_archive", "--config", str(self.root / "unused.conf"),
                "--remote", "fixture:", "--key", str(key), "--max-transfer", "100000",
                "--local-test", operation, "--sha256", self.digest, *arguments]
        original = getattr(drive_archive.crypto, hook)
        calls = 0

        def timeout_after_progress(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == failure_at:
                raise subprocess.TimeoutExpired("zstd", 1)
            return original(*args, **kwargs)

        output = io.StringIO()
        with patch.object(sys, "argv", argv), patch("drive_transport.RcloneStore", return_value=self.store), patch(
            "drive_archive.Archive", return_value=self.archive
        ), patch.object(drive_archive.crypto, hook, side_effect=timeout_after_progress), redirect_stderr(output):
            self.assertEqual(drive_archive.main(), 1)
        self.assertEqual(calls, failure_at)
        self.assertIn("timed out", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())

    def test_cli_decompression_timeout_does_not_publish(self):
        self.archive.put(self.source, self.digest)
        self.run_timeout_cli("get", ["--output", str(self.output)], "_decompress", 3)
        self.assertFalse(self.output.exists())
        stage, = self.root.glob(".swsc-restore-*.part")
        self.assertEqual(stage.read_bytes(), self.raw[:32])

    def test_cli_compression_timeout_does_not_publish_commit(self):
        self.run_timeout_cli("put", ["--source", str(self.source)], "seal", 4)
        self.assertEqual(len(self.store.objects), 3)
        self.assertTrue(all("/parts/" in path for path in self.store.objects))

    def test_immutable_resume_after_written_part_without_acknowledgement(self):
        self.store.failed_write = "/00000001.bin"
        with self.assertRaisesRegex(OSError, "acknowledgement"):
            self.archive.put(self.source, self.digest)
        with self.assertRaisesRegex(ValueError, "no committed"):
            self.open_archive().restore(self.digest, self.output)
        self.assertFalse(self.output.exists())
        before = dict(self.store.objects)
        self.store.failed_write = None
        put = self.open_archive().put(self.source, self.digest)
        self.assertEqual(put["reused_parts"], 2)
        self.assertEqual(put["parts"], 3)
        self.assertEqual(put["status"], "committed")
        self.assertEqual({key: self.store.objects[key] for key in before}, before)
        index = self.open_archive().describe(self.digest)
        self.assertNotIn(self.digest, "\n".join(self.store.objects))
        self.assertTrue(all(self.raw[:24] not in x for x in self.store.objects.values()))
        self.assertEqual(index["raw_sha256"], self.digest)
        old = dict(self.store.objects)
        dedup = self.open_archive().put(self.source, self.digest)
        self.assertEqual(dedup["verification"], "full_sha256")
        self.assertEqual(self.store.objects, old)

    def test_locked_partial_resumes_and_existing_output_is_preserved(self):
        self.archive.put(self.source, self.digest)
        self.store.failed_read = "/00000001.bin"
        with self.assertRaisesRegex(OSError, "interrupted"):
            self.open_archive().restore(self.digest, self.output)
        stage, = self.root.glob(".swsc-restore-*.part")
        self.assertEqual(stage.read_bytes(), self.raw[:32])
        self.assertFalse(self.output.exists())
        with stage.open("ab") as partial:
            partial.write(b"torn")
        self.store.failed_read = None
        result = self.open_archive().restore(self.digest, self.output)
        self.assertEqual(result["resumed_parts"], 1)
        self.assertEqual(self.output.read_bytes(), self.raw)
        inode = self.output.stat().st_ino
        self.assertEqual(self.open_archive().restore(self.digest, self.output)["status"], "already_restored")
        self.assertEqual(self.output.stat().st_ino, inode)
        other = self.root / "conflict"
        other.write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "existing output differs"):
            self.open_archive().restore(self.digest, other)
        self.assertEqual(other.read_bytes(), b"unrelated")

    def test_corruption_rejected_by_restore_audit_and_dedup(self):
        self.archive.put(self.source, self.digest)
        part = next(key for key in self.store.objects if key.endswith("/00000001.bin"))
        before = self.store.objects[part]
        self.store.objects[part] = before[:-1] + bytes((before[-1] ^ 1,))
        for action in (lambda: self.open_archive().restore(self.digest, self.output),
                       lambda: self.open_archive().audit(self.digest),
                       lambda: self.open_archive().put(self.source, self.digest)):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                action()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_rejects_wrong_hash_and_quota_before_upload(self):
        with self.assertRaisesRegex(ValueError, "source SHA"):
            self.archive.put(self.source, "a" * 64)
        self.store.free = None
        with self.assertRaisesRegex(ValueError, "quota unavailable"):
            self.archive.put(self.source, self.digest)
        with self.assertRaisesRegex(ValueError, "insufficient free space"):
            self.archive.put(self.source, self.digest, explicit_free=17)
        self.store.free = 17
        with self.assertRaisesRegex(ValueError, "insufficient free space"):
            self.archive.put(self.source, self.digest, explicit_free=1 << 30)
        self.assertFalse(self.store.objects)

    def test_zero_length_artifact_and_commit_retry(self):
        self.source.write_bytes(b"")
        digest = hashlib.sha256(b"").hexdigest()
        self.store.failed_write = "/commit.bin"
        with self.assertRaisesRegex(OSError, "acknowledgement"):
            self.archive.put(self.source, digest)
        self.assertEqual(self.open_archive().put(self.source, digest)["status"], "deduplicated")
        self.assertEqual(self.open_archive().audit(digest)["parts"], 0)
        self.open_archive().restore(digest, self.output)
        self.assertEqual(self.output.read_bytes(), b"")

    def test_insufficient_restore_space_stops_without_publication(self):
        self.archive.put(self.source, self.digest)
        with patch("drive_archive.os.fstatvfs", return_value=SimpleNamespace(f_bavail=0, f_frsize=4096)):
            with self.assertRaisesRegex(ValueError, "insufficient local space"):
                self.open_archive().restore(self.digest, self.output)
        self.assertFalse(self.output.exists())
        partial, = self.root.glob(".swsc-restore-*.part")
        self.assertEqual(partial.stat().st_size, 0)

    @unittest.skipUnless(shutil.which("rclone"), "rclone is required")
    def test_local_rclone_put_and_restore_in_separate_processes(self):
        config_root = self.root / "config"
        config_root.mkdir(mode=0o700)
        config = config_root / "rclone.conf"
        config.write_bytes(b"[probe]\ntype=local\n")
        config.chmod(0o600)
        target = self.root / "remote"
        target.mkdir(mode=0o700)
        key_path = config_root / "archive.key"
        key_path.write_bytes(self.key)
        key_path.chmod(0o600)
        command = [sys.executable, ROOT / "tools/drive_archive.py", "--local-test",
                   "--config", config, "--remote", "probe:" + str(target),
                   "--key", key_path, "--max-transfer", "1048576"]
        put = json.loads(subprocess.check_output(command + ["put", "--source", self.source,
                                                            "--sha256", self.digest]))
        self.assertEqual(put["status"], "committed")
        result = json.loads(subprocess.check_output(command + ["get", "--sha256", self.digest,
                                                               "--output", self.output]))
        self.assertEqual(result["status"], "restored")
        self.assertEqual(self.output.read_bytes(), self.raw)
        audit = json.loads(subprocess.check_output(command + ["audit", "--sha256", self.digest]))
        self.assertEqual(audit["status"], "audited")


if __name__ == "__main__":
    unittest.main()

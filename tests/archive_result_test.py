"""Black-box checks for the local content-addressed Zstandard archive tool."""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "archive_result.py"
ZSTD = shutil.which("zstd")


def digest(contents):
    return hashlib.sha256(contents).hexdigest()


def file_mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@unittest.skipUnless(ZSTD, "the local zstd executable is required")
class ArchiveResultTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "archive"
        self.root.mkdir(mode=0o700)
        self.source = self.directory / "run.jsonl"
        # Model observables are opaque to archiving. Preserve formatting and LF.
        self.ndjson = (
            b'{"record":"header","schema_version":2,"trace_sha256":"example"}\n'
            b'{"record":"event",  "event":{"cycle":0,"packet":0}}\n'
            b'{"record":"commit","commit":{"request_id":0,"cycle":1}}\n'
            b'{"record":"response","packet":9223372036854775808,"request_id":0}\n'
            b'{"record":"footer","counts":{"offered":1,"delivered":1}}\n'
        )
        self.source.write_bytes(self.ndjson)
        self.raw_sha = digest(self.ndjson)
        self.entry = self.root / self.raw_sha
        self.compressed = self.entry / "result.zst"
        self.manifest = self.entry / "manifest.json"

    def invoke(self, *args, env=None):
        return subprocess.run(
            [sys.executable, TOOL, *args], text=True, capture_output=True,
            check=False, timeout=15, env=env,
        )

    def assert_success(self, process):
        self.assertEqual(process.returncode, 0, f"{process.stdout}\n{process.stderr}")

    def assert_failure(self, process):
        self.assertNotEqual(process.returncode, 0, f"{process.stdout}\n{process.stderr}")
        self.assertTrue(process.stderr.strip(), "CLI must diagnose unsuccessful operations")

    def archive(self, expected=None, env=None):
        return self.invoke(
            "archive", "--source", self.source, "--root", self.root,
            "--expected-sha256", expected or self.raw_sha, env=env,
        )

    def verify(self):
        return self.invoke("verify", "--entry", self.entry)

    def restore(self, output, env=None):
        return self.invoke("restore", "--entry", self.entry, "--output", output, env=env)

    def setup_proxy(self, on_compress):
        """Delegate to real zstd and inject a fault at the process boundary."""
        helpers = self.directory / "path"
        helpers.mkdir()
        proxy = helpers / "zstd"
        proxy.write_text(
            f"#!{sys.executable}\n"
            "import subprocess, sys\n"
            "from pathlib import Path\n"
            f"args = sys.argv[1:]\nreal = {ZSTD!r}\n"
            "compression = not any(flag in args for flag in "
            "('--version', '-V', '--decompress', '-d', '-dc', '-t', '--test'))\n"
            "if compression:\n"
            + "".join(f"    {line}\n" for line in on_compress.splitlines())
            + "raise SystemExit(subprocess.run([real, *args], check=False).returncode)\n"
        )
        proxy.chmod(0o700)
        return os.environ | {"PATH": f"{helpers}{os.pathsep}{os.environ.get('PATH', '')}"}

    def test_hsf_v2_round_trip_reconstructs_records_and_both_hashes(self):
        self.assert_success(self.archive())
        self.assert_success(self.verify())
        manifest = json.loads(self.manifest.read_bytes())
        packed = self.compressed.read_bytes()
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["raw"], {"bytes": len(self.ndjson), "sha256": self.raw_sha})
        self.assertEqual(manifest["compressed"]["codec"], "zstd")
        self.assertEqual(manifest["compressed"]["sha256"], digest(packed))
        self.assertEqual(manifest["compressed"]["bytes"], len(packed))
        self.assertEqual(manifest["compressed"]["level"], 1)
        self.assertEqual(manifest["compressed"]["threads"], 1)
        self.assertTrue(manifest["compressed"]["encoder"])
        independently_decoded = subprocess.run(
            [ZSTD, "-dc", "--", self.compressed], capture_output=True, check=True, timeout=15
        ).stdout
        self.assertEqual(independently_decoded, self.ndjson)
        restored = self.directory / "restored.jsonl"
        self.assert_success(self.restore(restored))
        self.assertEqual(restored.read_bytes(), self.ndjson)
        self.assertEqual(
            [json.loads(line) for line in restored.read_bytes().splitlines()],
            [json.loads(line) for line in self.ndjson.splitlines()],
        )
        self.assertEqual(self.source.read_bytes(), self.ndjson)
        self.assertEqual(set(self.root.iterdir()), {self.entry})
        self.assertEqual({path.name for path in self.entry.iterdir()}, {"manifest.json", "result.zst"})
        for path in (self.compressed, self.manifest, restored):
            self.assertEqual(file_mode(path), 0o600)
        self.assertEqual(file_mode(self.entry), 0o700)

    def test_opaque_binary_and_idempotent_archive_keep_published_bytes(self):
        opaque = b"\x00\xff\x00" + bytes(range(256)) * 32 + b"\n\x00"
        self.source.write_bytes(opaque)
        self.raw_sha = digest(opaque)
        self.entry = self.root / self.raw_sha
        self.manifest = self.entry / "manifest.json"
        self.compressed = self.entry / "result.zst"
        self.assert_success(self.archive())
        before = [(path.stat().st_ino, path.read_bytes()) for path in (self.manifest, self.compressed)]
        self.assert_success(self.archive())
        self.assertEqual(
            [(path.stat().st_ino, path.read_bytes()) for path in (self.manifest, self.compressed)],
            before,
        )
        restored = self.directory / "opaque.bin"
        self.assert_success(self.restore(restored))
        self.assertEqual(restored.read_bytes(), opaque)
        self.assertEqual(self.source.read_bytes(), opaque)
        self.assertEqual(set(self.root.iterdir()), {self.entry})

    def test_wrong_or_stale_input_sha_does_not_publish(self):
        self.assert_failure(self.archive(expected="0" * 64))
        self.assertEqual(list(self.root.iterdir()), [])
        self.source.write_bytes(self.ndjson[:-1])
        self.assert_failure(self.archive())
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.source.read_bytes(), self.ndjson[:-1])

    def test_existing_unverified_entry_is_never_replaced(self):
        self.entry.mkdir(mode=0o700)
        self.compressed.write_bytes(b"occupied compressed bytes")
        self.manifest.write_bytes(b"occupied manifest bytes")
        self.compressed.chmod(0o600)
        self.manifest.chmod(0o600)
        self.assert_failure(self.archive())
        self.assertEqual(self.compressed.read_bytes(), b"occupied compressed bytes")
        self.assertEqual(self.manifest.read_bytes(), b"occupied manifest bytes")
        self.assertEqual(set(self.root.iterdir()), {self.entry})

    def test_corruption_and_truncation_fail_verification_and_restore(self):
        self.assert_success(self.archive())
        packed = self.compressed.read_bytes()
        restored = self.directory / "should-not-appear"
        modified = bytearray(packed)
        modified[len(modified) // 2] ^= 0x40
        for data in (bytes(modified), packed[:-1]):
            with self.subTest(compressed_bytes=len(data)):
                self.compressed.write_bytes(data)
                self.assert_failure(self.verify())
                self.assert_failure(self.restore(restored))
                self.assertFalse(restored.exists())
                self.assertEqual(self.compressed.read_bytes(), data)
                self.assertEqual(set(self.root.iterdir()), {self.entry})

    def test_existing_restore_destination_is_not_overwritten(self):
        self.assert_success(self.archive())
        restored = self.directory / "existing"
        restored.write_bytes(b"prior result")
        before = restored.stat().st_ino
        self.assert_failure(self.restore(restored))
        self.assertEqual(restored.read_bytes(), b"prior result")
        self.assertEqual(restored.stat().st_ino, before)
        self.assert_success(self.verify())

    def test_matching_private_restore_is_idempotent(self):
        self.assert_success(self.archive())
        restored = self.directory / "present"
        restored.write_bytes(self.ndjson)
        restored.chmod(0o600)
        before = restored.stat().st_ino
        self.assert_success(self.restore(restored))
        self.assertEqual(restored.read_bytes(), self.ndjson)
        self.assertEqual(restored.stat().st_ino, before)
        restored.chmod(0o644)
        self.assert_failure(self.restore(restored))
        self.assertEqual(restored.stat().st_ino, before)
        self.assertEqual(file_mode(restored), 0o644)

    def test_public_existing_archive_root_is_rejected(self):
        self.root.chmod(0o755)
        self.assert_failure(self.archive())
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(file_mode(self.root), 0o755)

    def test_compressor_failure_rolls_back_without_litter(self):
        environment = self.setup_proxy(
            "sys.stdout.buffer.write(b'partial compressed output')\n"
            "raise SystemExit(75)"
        )
        self.assert_failure(self.archive(env=environment))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.source.read_bytes(), self.ndjson)

    def test_source_mutation_during_archiving_preserves_prior_source_and_no_archive(self):
        environment = self.setup_proxy(
            "status = subprocess.run([real, *args], check=False).returncode\n"
            f"source = Path({str(self.source)!r})\n"
            "source.write_bytes(source.read_bytes() + b'changed')\n"
            "raise SystemExit(status)"
        )
        self.assert_failure(self.archive(env=environment))
        self.assertEqual(self.source.read_bytes(), self.ndjson + b"changed")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_concurrent_valid_publications_converge_to_one_complete_entry(self):
        command = [
            sys.executable, TOOL, "archive", "--source", self.source,
            "--root", self.root, "--expected-sha256", self.raw_sha,
        ]
        pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "text": True}
        with subprocess.Popen(command, **pipes) as first, subprocess.Popen(command, **pipes) as second:
            for process in (first, second):
                stdout, stderr = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0, f"{stdout}\n{stderr}")
        self.assert_success(self.verify())
        self.assertEqual(set(self.root.iterdir()), {self.entry})
        self.assertEqual({path.name for path in self.entry.iterdir()}, {"manifest.json", "result.zst"})

    def test_late_content_address_collision_does_not_publish_over_occupant(self):
        environment = self.setup_proxy(
            "status = subprocess.run([real, *args], check=False).returncode\n"
            f"entry = Path({str(self.entry)!r})\n"
            "entry.mkdir(mode=0o700)\n"
            "(entry / 'occupant').write_bytes(b'created by competing writer')\n"
            "raise SystemExit(status)"
        )
        self.assert_failure(self.archive(env=environment))
        self.assertEqual(set(self.root.iterdir()), {self.entry})
        self.assertEqual({path.name for path in self.entry.iterdir()}, {"occupant"})
        self.assertEqual((self.entry / "occupant").read_bytes(), b"created by competing writer")
        self.assertEqual(self.source.read_bytes(), self.ndjson)


if __name__ == "__main__":
    unittest.main()

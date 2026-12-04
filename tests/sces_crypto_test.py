import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

try:
    import sces_crypto
except ModuleNotFoundError as error:
    if error.name != "cryptography":
        raise
    sces_crypto = None


@unittest.skipUnless(
    sces_crypto and shutil.which("zstd") and (sys.platform == "darwin" or hasattr(os, "memfd_create")),
    "requires cryptography, zstd, and Darwin or Linux memory files",
)
class ScesCryptoTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name)
        self.key = os.urandom(32)

    def test_keygen_is_private_and_exclusive(self):
        path = self.root / "operator.key"
        command = [sys.executable, str(TOOLS / "sces_crypto.py"), "keygen", str(path)]
        created = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(created.stdout), {
            "schema_version": 1, "status": "created", "key_bytes": 32,
        })
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        key = path.read_bytes()
        self.assertEqual(len(key), 32)
        failed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(path.read_bytes(), key)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_object_and_index_retry_preserves_original_ciphertext(self):
        data = b"canonical evidence bytes\n" * 128
        source = self.root / "source"
        source.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        names = set()
        for kind in ("object", "index"):
            cipher, plain = self.root / f"{kind}.sealed", self.root / f"{kind}.raw"
            first = sces_crypto.transfer(kind, False, self.key, source, digest, cipher)
            names.add(first["id"])
            sealed = cipher.read_bytes()
            inode = cipher.stat().st_ino
            self.assertEqual(first["status"], "created")
            self.assertRegex(first["id"], r"^[0-9a-f]{64}$")
            self.assertNotEqual(first["id"], digest)
            self.assertEqual(first["ciphertext_sha256"], hashlib.sha256(sealed).hexdigest())
            self.assertEqual(first["ciphertext_bytes"], len(sealed))
            retry = sces_crypto.transfer(kind, False, self.key, source, digest, cipher)
            self.assertEqual(retry, {**first, "status": "reused"})
            self.assertEqual(cipher.read_bytes(), sealed)
            self.assertEqual(cipher.stat().st_ino, inode)
            restored = sces_crypto.transfer(kind, True, self.key, cipher, digest, plain)
            self.assertEqual(restored["status"], "created")
            self.assertEqual(restored["ciphertext_sha256"], first["ciphertext_sha256"])
            self.assertEqual(restored["plaintext_bytes"], len(data))
            self.assertEqual(plain.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(plain.stat().st_mode), 0o600)
            self.assertEqual(sces_crypto.transfer(kind, True, self.key, cipher, digest, plain)["status"], "reused")
        self.assertEqual(len(names), 2)

    def test_refuses_wrong_kind_key_pin_and_tampering_without_output(self):
        source = self.root / "source"
        source.write_bytes(b"payload")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        cipher, plain = self.root / "envelope", self.root / "expect-absent"
        sces_crypto.transfer("object", False, self.key, source, digest, cipher)
        for kind, key, expected in (
            ("index", self.key, digest),
            ("object", os.urandom(32), digest),
            ("object", self.key, "0" * 64),
        ):
            with self.assertRaisesRegex(ValueError, "authentication"):
                sces_crypto.transfer(kind, True, key, cipher, expected, plain)
            self.assertFalse(plain.exists())
        sealed = cipher.read_bytes()
        cipher.write_bytes(sealed[:-1] + bytes([sealed[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "authentication"):
            sces_crypto.transfer("object", True, self.key, cipher, digest, plain)
        self.assertFalse(plain.exists())
        with self.assertRaisesRegex(ValueError, "expected SHA-256"):
            sces_crypto.transfer("object", False, self.key, source, "0" * 64, plain)
        self.assertFalse(plain.exists())

    def test_open_checks_ciphertext_pin_before_publication(self):
        source, first, second, output = (
            self.root / name for name in ("input", "first", "second", "output")
        )
        data = b"same authenticated contents"
        source.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        first_pin = sces_crypto.transfer("object", False, self.key, source, digest, first)
        second_pin = sces_crypto.transfer("object", False, self.key, source, digest, second)
        self.assertNotEqual(first_pin["ciphertext_sha256"], second_pin["ciphertext_sha256"])
        for pin, error in [
            ((first_pin["ciphertext_sha256"], first_pin["ciphertext_bytes"]), "ciphertext.*SHA-256"),
            ((second_pin["ciphertext_sha256"], second_pin["ciphertext_bytes"] + 1), "ciphertext length"),
        ]:
            with self.assertRaisesRegex(ValueError, error):
                sces_crypto.transfer("object", True, self.key, second, digest, output, expected_seal=pin)
            self.assertFalse(output.exists())
        sces_crypto.transfer("object", True, self.key, first, digest, output,
                             expected_seal=(first_pin["ciphertext_sha256"], first_pin["ciphertext_bytes"]))
        self.assertEqual(output.read_bytes(), data)

    def test_refuses_conflicting_private_output_and_final_symlink(self):
        source, cipher, plain = (self.root / name for name in ("input", "sealed", "plain"))
        source.write_bytes(b"payload")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        sces_crypto.transfer("object", False, self.key, source, digest, cipher)
        other = b"private pre-existing file"
        plain.write_bytes(other)
        plain.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "existing plaintext output"):
            sces_crypto.transfer("object", True, self.key, cipher, digest, plain)
        alias = self.root / "alias"
        alias.symlink_to(plain)
        with self.assertRaises(OSError):
            sces_crypto.transfer("object", True, self.key, cipher, digest, alias)
        self.assertEqual(plain.read_bytes(), other)
        self.assertTrue(alias.is_symlink())
        simulated = self.root / "other.envelope"
        simulated.write_bytes(b"other")
        simulated.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "envelope"):
            sces_crypto.transfer("object", False, self.key, source, digest, simulated)
        self.assertEqual(simulated.read_bytes(), b"other")

    def test_native_cap_counts_complete_envelope_and_refuses_no_split(self):
        source, target = self.root / "native-limit", self.root / "sealed"
        raw = os.urandom(sces_crypto.MAX_ENVELOPE)
        source.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError, "sealed envelope exceeds"):
            sces_crypto.transfer("object", False, self.key, source, digest, target)
        self.assertFalse(target.exists())
        with source.open("ab") as stream:
            stream.write(b"x")
        for kind in ("object", "index"):
            with self.assertRaisesRegex(ValueError, "file exceeds"):
                sces_crypto.transfer(kind, False, self.key, source, digest, target)
            with self.assertRaisesRegex(ValueError, "file exceeds"):
                sces_crypto.transfer(kind, True, self.key, source, digest, target)
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_cli_name_and_transfer_report(self):
        source, key, cipher = (self.root / item for item in ("obj", "key", "obj.sealed"))
        source.write_bytes(b"cli fixture")
        key.write_bytes(self.key)
        key.chmod(0o600)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        cli = [sys.executable, str(TOOLS / "sces_crypto.py")]
        pin = ["--key", str(key), "--expected-sha256", digest]
        name = subprocess.check_output(cli + ["name", "--kind", "object", *pin], text=True)
        metadata = subprocess.check_output(
            cli + ["seal-object", "--source", str(source), "--output", str(cipher), *pin], text=True,
        )
        result = json.loads(metadata)
        self.assertEqual(result["id"], json.loads(name)["id"])
        self.assertEqual(result["operation"], "seal-object")
        self.assertEqual(result["plaintext_sha256"], digest)
        self.assertEqual(result["status"], "created")

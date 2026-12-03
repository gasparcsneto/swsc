import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

try:
    import drive_crypto
except ModuleNotFoundError as error:
    if error.name != "cryptography":
        raise
    drive_crypto = None


@unittest.skipUnless(
    drive_crypto and shutil.which("zstd") and (sys.platform == "darwin" or hasattr(os, "memfd_create")),
    "requires cryptography, zstd, and Darwin or Linux memory files",
)
class DriveCryptoTests(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.context = b"test/part/000000"

    def test_private_binary_key(self):
        with tempfile.TemporaryDirectory() as staging:
            root = Path(staging)
            path = root / "drive.key"
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
                target.write(self.key)
            self.assertEqual(drive_crypto.load_key(path), self.key)
            alias = root / "alias"
            alias.symlink_to(path)
            with self.assertRaises(OSError):
                drive_crypto.load_key(alias)
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "private"):
                drive_crypto.load_key(path)
            path.chmod(0o600)
            path.write_bytes(self.key + b"\n")
            with self.assertRaisesRegex(ValueError, "exactly 32 bytes"):
                drive_crypto.load_key(path)

    def test_name_is_opaque_and_specific_to_key(self):
        digest = hashlib.sha256(b"fixture").hexdigest()
        first = drive_crypto.object_id(self.key, digest)
        self.assertRegex(first, r"^[a-f0-9]{64}$")
        self.assertNotEqual(first, digest)
        self.assertEqual(first, drive_crypto.object_id(self.key, digest))
        self.assertNotEqual(first, drive_crypto.object_id(os.urandom(32), digest))
        with self.assertRaises(ValueError):
            drive_crypto.object_id(self.key, digest.upper())

    def test_roundtrip_randomizes_envelope(self):
        for raw in (b"", b"repeated science\n" * 1_500):
            with self.subTest(raw_size=len(raw)):
                first = drive_crypto.seal(self.key, self.context, raw)
                second = drive_crypto.seal(self.key, self.context, raw)
                self.assertNotEqual(first, second)
                self.assertEqual(drive_crypto.unseal(self.key, self.context, first, len(raw)), raw)
                self.assertEqual(drive_crypto.unseal(self.key, self.context, second, len(raw)), raw)

    def test_bounded_incompressible_block(self):
        raw = os.urandom(drive_crypto.MAX_PLAIN)
        encrypted = drive_crypto.seal(self.key, self.context, raw)
        self.assertLessEqual(len(encrypted), drive_crypto.MAX_SEALED)
        self.assertEqual(drive_crypto.unseal(self.key, self.context, encrypted, len(raw)), raw)
        with self.assertRaisesRegex(ValueError, "length"):
            drive_crypto.unseal(self.key, self.context, encrypted, len(raw) - 1)

    def test_authentication_and_truncation_fail_closed(self):
        envelope = drive_crypto.seal(self.key, self.context, b"fixture")
        cases = (
            (self.key, self.context, envelope[:-1]),
            (self.key, self.context, envelope + b"\x00"),
            (self.key, self.context, envelope[:-1] + bytes([envelope[-1] ^ 1])),
            (self.key, self.context + b"-other", envelope),
            (os.urandom(32), self.context, envelope),
        )
        for key, context, ciphertext in cases:
            with self.assertRaisesRegex(ValueError, "authentication"):
                drive_crypto.unseal(key, context, ciphertext, 7)

    def test_decompress_enforces_authenticated_length(self):
        raw = hashlib.shake_256(b"SWSC bounded pipe fixture v1").digest(256 << 10)
        envelope = drive_crypto.seal(self.key, self.context, raw)
        original_header = envelope[:drive_crypto.HEADER.size]
        _, _, nonce = drive_crypto.HEADER.unpack(original_header)
        cipher = drive_crypto.AESGCM(drive_crypto._subkey(self.key, b"AES-256-GCM"))
        compressed = cipher.decrypt(
            nonce, envelope[drive_crypto.HEADER.size:], drive_crypto._aad(self.context, original_header),
        )
        for size in (7, len(raw) + 1):
            forged_nonce = os.urandom(12)
            header = drive_crypto.HEADER.pack(drive_crypto.MAGIC, size, forged_nonce)
            malformed = header + cipher.encrypt(forged_nonce, compressed, drive_crypto._aad(self.context, header))
            with self.assertRaisesRegex(ValueError, "size|length"):
                drive_crypto.unseal(self.key, self.context, malformed, size)

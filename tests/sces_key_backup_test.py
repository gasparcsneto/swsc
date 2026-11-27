import getpass
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sces_key_backup as backup
from cryptography.exceptions import InvalidTag

MASTER = bytes(range(32))
PASSWORD = b"fixture synthetic ownership only 2026"
CATALOG = hashlib.sha256(b"synthetic catalog").digest()


class KeyBackupTests(unittest.TestCase):
    def test_roundtrip_uses_random_salt_and_nonce(self):
        first = backup.seal(MASTER, PASSWORD, CATALOG)
        second = backup.seal(MASTER, PASSWORD, CATALOG)
        self.assertEqual(len(first), backup.ENVELOPE_BYTES)
        first_header = backup.HEADER.unpack_from(first)
        second_header = backup.HEADER.unpack_from(second)
        self.assertNotEqual(first_header[-3], second_header[-3])
        self.assertNotEqual(first_header[-2], second_header[-2])
        self.assertEqual(backup.open_envelope(first, PASSWORD, CATALOG), MASTER)

    def test_authentication_rejects_tampering_and_wrong_password(self):
        envelope = backup.seal(MASTER, PASSWORD, CATALOG)
        for offset in (backup.HEADER.size - 33, len(envelope) - 1):
            with self.subTest(offset=offset), self.assertRaises(InvalidTag):
                altered = bytearray(envelope)
                altered[offset] ^= 1
                backup.open_envelope(bytes(altered), PASSWORD, CATALOG)
        with self.assertRaises(InvalidTag):
            backup.open_envelope(envelope, b"fixture synthetic wrong password", CATALOG)

    def test_invalid_profile_size_or_anchor_rejected_before_kdf(self):
        envelope = backup.seal(MASTER, PASSWORD, CATALOG)
        unsupported = bytearray(envelope)
        unsupported[len(backup.MAGIC)] = 2
        excessive_memory = bytearray(envelope)
        excessive_memory[len(backup.MAGIC) + 5] = 255
        cases = [(bytes(x), CATALOG) for x in (unsupported, excessive_memory)]
        cases.extend(((envelope[:-1], CATALOG), (envelope + b"x", CATALOG), (envelope, bytes(32))))
        with patch.object(backup, "derive", side_effect=AssertionError("unexpected KDF")):
            for altered, pin in cases:
                with self.subTest(size=len(altered)), self.assertRaises(ValueError):
                    backup.open_envelope(altered, PASSWORD, pin)

    def test_terminal_confirmation_and_visible_input_refused(self):
        with patch.object(backup.getpass, "getpass", side_effect=[PASSWORD.decode()] * 2):
            self.assertEqual(backup.password_from_terminal(confirm=True), PASSWORD)
        with patch.object(backup.getpass, "getpass", side_effect=["first", "second"]):
            with self.assertRaises(ValueError):
                backup.password_from_terminal(confirm=True)

        def echo_warning(_prompt):
            warnings.warn("terminal does not suppress echo", getpass.GetPassWarning)

        with patch.object(backup.getpass, "getpass", side_effect=echo_warning):
            with self.assertRaises(getpass.GetPassWarning):
                backup.password_from_terminal(confirm=False)

    def test_cli_uses_only_private_binding_and_refuses_unpinned_output(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            source = directory / "synthetic.key"
            source.write_bytes(MASTER)
            source.chmod(0o600)
            destination = directory / "backup.sceskb"
            recovered = directory / "recovered.key"

            def run(mode, src, dst, cipher=None, password=None):
                env = os.environ.copy()
                env.pop(backup.PASSWORD_VARIABLE.decode(), None)
                if password is not None:
                    env[backup.PASSWORD_VARIABLE.decode()] = password.decode()
                command = [
                    sys.executable, "-B", str(ROOT / "tools/sces_key_backup.py"),
                    mode, "--source", str(src), "--output", str(dst),
                    "--catalog-sha256", CATALOG.hex(),
                ]
                if cipher is not None:
                    command += ["--ciphertext-sha256", cipher]
                result = subprocess.run(command, env=env, capture_output=True)
                self.assertNotIn(PASSWORD, result.stdout + result.stderr)
                self.assertNotIn(MASTER, result.stdout + result.stderr)
                return result.returncode

            self.assertNotEqual(run("seal", source, destination), 0)
            self.assertFalse(destination.exists())
            self.assertEqual(run("seal", source, destination, password=PASSWORD), 0)
            original = destination.read_bytes()
            self.assertNotEqual(run("seal", source, destination, password=PASSWORD), 0)
            self.assertEqual(destination.read_bytes(), original)
            self.assertNotEqual(run("open", destination, recovered, "0" * 64, PASSWORD), 0)
            self.assertFalse(recovered.exists())
            digest = hashlib.sha256(original).hexdigest()
            self.assertEqual(run("open", destination, recovered, digest, PASSWORD), 0)
            self.assertEqual(recovered.read_bytes(), MASTER)
            self.assertEqual(stat.S_IMODE(recovered.stat().st_mode), 0o600)
            self.assertEqual(source.read_bytes(), MASTER)


if __name__ == "__main__":
    unittest.main()

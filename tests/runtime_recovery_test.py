"""Exercise the public recovery fixture across fresh local processes."""

import base64
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "benchmarks/runtime_recovery/fixture.py"
GATE_BINARY = Path(os.environ.get("SWSC_TEST_BINARY", ROOT / "target/release/swsc"))
SCES = Path(os.environ.get("SWSC_RUNTIME_SCES_BIN", GATE_BINARY.with_name("sces"))).resolve()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(
    sys.platform in ("linux", "darwin") and find_spec("cryptography") and shutil.which("zstd")
    and SCES.is_file() and os.access(SCES, os.X_OK),
    "requires native SCES binary, zstd and cryptography",
)
class RuntimeRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def call(self, command, *args):
        return subprocess.run(
            [sys.executable, "-B", TOOL, command, "--sces-bin", SCES, *args],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )

    def export(self, origin="linux", name="producer"):
        out = self.root / name
        result = self.call("export", "--origin", origin, "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(set(out.iterdir()), {out / "anchor.json", out / "bundle.json"})
        self.assertEqual(report["anchor_sha256"], sha((out / "anchor.json").read_bytes()))
        self.assertEqual(report["producer_platform"], sys.platform)
        return out, report

    def recovery(self, source, pin, *, origin="linux", bundle=None):
        out = self.root / "receiver"
        result = self.call(
            "recover", "--expect-origin", origin, "--out", out,
            "--anchor", source / "anchor.json", "--bundle", bundle or source / "bundle.json",
            "--anchor-sha256", pin,
        )
        return out, result

    def assert_rejected(self, source, pin, diagnostic, **options):
        out, result = self.recovery(source, pin, **options)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(diagnostic, result.stderr)
        self.assertFalse(out.exists())
        self.assertEqual(list(self.root.glob(".runtime-recovery-*")), [])

    def reanchor(self, source, bundle):
        bundle_bytes = canonical(bundle)
        (source / "bundle.json").write_bytes(bundle_bytes)
        anchor_path = source / "anchor.json"
        anchor = json.loads(anchor_path.read_bytes())
        anchor["bundle_sha256"] = sha(bundle_bytes)
        encoded = canonical(anchor)
        anchor_path.write_bytes(encoded)
        return sha(encoded)

    def test_relocation_and_recovery_of_both_origin_roles(self):
        for origin in ("linux", "mac"):
            with self.subTest(origin=origin):
                producer, issued = self.export(origin)
                inbox = self.root / f"inbox-{origin}"
                producer.rename(inbox)
                out, result = self.recovery(inbox, issued["anchor_sha256"], origin=origin)
                self.assertEqual(result.returncode, 0, result.stderr)
                audit = json.loads(result.stdout)
                self.assertEqual(audit["status"], "restored_and_audited")
                self.assertEqual(audit["indexed"], 2)
                self.assertEqual(audit["resumed_from_indexed"], 1)
                self.assertEqual(audit["prefix_checkpoint_sha256"], issued["prefix_checkpoint_sha256"])
                self.assertEqual(audit["checkpoint_sha256"], issued["checkpoint_sha256"])
                self.assertEqual(audit["plan_sha256"], issued["plan_sha256"])
                self.assertEqual(audit["recovery_platform"], sys.platform)
                self.assertEqual({path.name for path in out.iterdir()}, {"index.sqlite", *audit["artifacts"]})
                for name, metadata in audit["artifacts"].items():
                    raw = (out / name).read_bytes()
                    self.assertEqual({"sha256": sha(raw), "bytes": len(raw)}, metadata)
                    self.assertTrue(json.loads(raw)["id"].startswith(f"runtime-fixture-{origin}-"))
                with sqlite3.connect(f"file:{out / 'index.sqlite'}?mode=ro", uri=True) as db:
                    rows = db.execute("SELECT id FROM receipt ORDER BY position").fetchall()
                    self.assertEqual(rows, [(f"runtime-fixture-{origin}-0",), (f"runtime-fixture-{origin}-1",)])
                shutil.rmtree(out)

    def test_two_exports_keep_semantic_pins_and_use_fresh_envelopes(self):
        _, first = self.export()
        _, second = self.export(name="second")
        self.assertEqual(first["plan_sha256"], second["plan_sha256"])
        self.assertEqual(first["checkpoint_sha256"], second["checkpoint_sha256"])
        self.assertNotEqual(first["bundle_sha256"], second["bundle_sha256"])

    def test_wrong_pin_role_or_modified_bundle_leave_no_output(self):
        source, issued = self.export()
        pin = issued["anchor_sha256"]
        self.assert_rejected(source, "f" * 64, "received SHA-256")
        self.assert_rejected(source, pin, "expected public fixture and origin", origin="mac")
        bundle = source / "bundle.json"
        with bundle.open("ab") as stream:
            stream.write(b" ")
        self.assert_rejected(source, pin, "received SHA-256")

    def test_rehashed_damaged_envelope_still_fails_aead(self):
        source, _ = self.export()
        bundle = json.loads((source / "bundle.json").read_bytes())
        first = bundle["sealed"]["runtime-fixture-linux-0"]
        original = base64.b64decode(first["index"])
        changed = original[:-1] + bytes([original[-1] ^ 1])
        first["index"] = base64.b64encode(changed).decode("ascii")
        first["sealed_sha256"] = sha(changed)
        self.assert_rejected(source, self.reanchor(source, bundle), "envelope authentication failed")

    def test_authenticated_draft_cannot_expand_materialization_scope(self):
        source, _ = self.export()
        bundle = json.loads((source / "bundle.json").read_bytes())
        first = bundle["sealed"]["runtime-fixture-linux-0"]
        key, sealed, opened, draft, replacement = (
            self.root / name for name in ("test.key", "sealed", "opened", "changed", "replacement")
        )
        key.write_bytes(hashlib.sha256(f'{bundle["scope"]}/linux/public test key'.encode()).digest())
        key.chmod(0o600)
        sealed.write_bytes(base64.b64decode(first["index"]))

        def crypto(command, source, destination, expected):
            subprocess.run(
                [sys.executable, "-B", ROOT / "tools/sces_crypto.py", command, "--key", key,
                 "--source", source, "--output", destination, "--expected-sha256", expected],
                check=True, capture_output=True, timeout=30,
            )

        crypto("open-index", sealed, opened, first["manifest_sha256"])
        manifest = json.loads(opened.read_bytes())
        manifest["draft"]["raw_bytes"] += 1
        manifest["draft"]["segments"][0]["raw_bytes"] += 1
        changed = canonical(manifest)
        draft.write_bytes(changed)
        first["manifest_sha256"] = sha(changed)
        crypto("seal-index", draft, replacement, first["manifest_sha256"])
        wire = replacement.read_bytes()
        first["index"] = base64.b64encode(wire).decode("ascii")
        first["sealed_sha256"] = sha(wire)
        self.assert_rejected(source, self.reanchor(source, bundle), "SCES draft exceeds the materialization scope")

    def test_reanchored_receipt_cannot_choose_another_local_file(self):
        source, _ = self.export()
        bundle = json.loads((source / "bundle.json").read_bytes())
        bundle["receipts"]["runtime-fixture-linux-0"]["artifacts"][0]["path"] = "public-fixture.key"
        self.assert_rejected(source, self.reanchor(source, bundle), "receipt is outside the expected synthetic fixture")

    def test_valid_sces_with_wrong_checkpoint_does_not_publish(self):
        source, _ = self.export()
        anchor_path = source / "anchor.json"
        anchor = json.loads(anchor_path.read_bytes())
        anchor["checkpoint_sha256"] = "a" * 64
        anchor_path.write_bytes(canonical(anchor))
        self.assert_rejected(source, sha(anchor_path.read_bytes()), "do not reproduce the external checkpoint")
        anchor["prefix_checkpoint_sha256"] = "b" * 64
        anchor_path.write_bytes(canonical(anchor))
        self.assert_rejected(source, sha(anchor_path.read_bytes()), "do not reproduce the external checkpoint")

    def test_input_limits_and_existing_output_are_enforced(self):
        source, issued = self.export()
        link = self.root / "bundle-link"
        link.symlink_to(source / "bundle.json")
        self.assert_rejected(source, issued["anchor_sha256"], "runtime recovery fixture:", bundle=link)
        oversized = self.root / "oversized"
        oversized.write_bytes(bytes((64 << 10) + 1))
        self.assert_rejected(source, issued["anchor_sha256"], "exceeds byte limit", bundle=oversized)
        out = self.root / "receiver"
        out.mkdir()
        marker = out / "existing"
        marker.write_text("preserve me")
        _, result = self.recovery(source, issued["anchor_sha256"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("output directory must be new", result.stderr)
        self.assertEqual(marker.read_text(), "preserve me")

    def test_atomic_publication_rejects_a_competing_destination(self):
        from benchmarks.runtime_recovery import fixture

        stage, out = self.root / "stage", self.root / "receiver"
        stage.mkdir()
        (stage / "complete").write_bytes(b"new fixture")
        native_rename = fixture.rename_exclusive

        def competing_publisher(fd, source, destination):
            self.assertFalse(out.exists())
            out.mkdir()
            (out / "prior").write_bytes(b"independent fixture")
            native_rename(fd, source, destination)

        with patch.object(fixture, "rename_exclusive", side_effect=competing_publisher):
            with self.assertRaises(FileExistsError):
                fixture.publish(stage, out, ("complete",))
        self.assertEqual(list(out.iterdir()), [out / "prior"])
        self.assertEqual((out / "prior").read_bytes(), b"independent fixture")

    def test_after_rename_sync_failure_only_a_complete_directory_is_visible(self):
        from benchmarks.runtime_recovery import fixture

        stage, out = self.root / "stage", self.root / "receiver"
        stage.mkdir()
        (stage / "bundle.json").write_bytes(b"bundle")
        (stage / "anchor.json").write_bytes(b"anchor")
        native_sync = fixture.sces_receipts.fsync_directory

        def fail_after_rename(path):
            if path == stage:
                raise OSError("simulated missing directory sync")
            native_sync(path)

        with patch.object(fixture.sces_receipts, "fsync_directory", side_effect=fail_after_rename):
            with self.assertRaisesRegex(ValueError, "durability could not be confirmed"):
                fixture.publish(stage, out, ("bundle.json", "anchor.json"))
        self.assertEqual({path.name: path.read_bytes() for path in out.iterdir()},
                         {"bundle.json": b"bundle", "anchor.json": b"anchor"})

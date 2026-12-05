"""Simulated Debian bootstrap. No downloads, compiler, packages or worker."""

from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import debian_bootstrap as bootstrap


class BootstrapTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.state = self.root / "private state"
        self.env = {"HOME": str(self.root), "PATH": "/usr/bin:/bin"}

    def mocked_preparation(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for method in ("check_checkout", "check_host", "check_space", "check_native",
                       "frozen_source", "check_executable"):
            stack.enter_context(patch.object(bootstrap, method))
        stack.enter_context(patch.object(bootstrap, "read_pins", return_value=({"toolchain": {}}, {}, {})))

        def install(component, expected, run, target, env, reserve, report):
            target.mkdir(exist_ok=True)
            (target / component).write_text(expected)

        def cache(run, source, rust, seed, env, sbom, existing):
            seed.mkdir()
            return 21

        stack.enter_context(patch.object(bootstrap, "install_component", side_effect=install))
        stack.enter_context(patch.object(bootstrap, "populate_cache", side_effect=cache))

    def test_ready_report_and_private_worker_exports(self):
        self.mocked_preparation()
        run, report = bootstrap.prepare(self.repo, self.state, bootstrap.GIB)
        self.assertEqual(report["status"], "READY")
        self.assertTrue(report["offline_resolved"])
        self.assertEqual(report["verified_registry_archives"], 21)
        self.assertEqual(json.loads((run / "report.json").read_text()), report)
        self.assertNotIn(str(self.root), (run / "report.json").read_text())
        handoff = (run / "environment.sh").read_text()
        self.assertIn(f"SWSC_RUST_TOOLCHAIN='{run / 'toolchain'}'", handoff)
        self.assertIn(f"SWSC_SEED_CACHE='{run / 'seed-cache'}'", handoff)

    def test_mismatched_native_pins_block_before_download(self):
        self.mocked_preparation()
        with patch.object(bootstrap, "check_native", side_effect=bootstrap.Blocked("native pin differs")), \
             patch.object(bootstrap, "install_component") as installer:
            run, report = bootstrap.prepare(self.repo, self.state, bootstrap.GIB)
        self.assertEqual((report["status"], report["stage"]), ("BLOCKED", "native"))
        installer.assert_not_called()
        self.assertFalse((run / "environment.sh").exists())

    def test_interrupted_download_is_preserved_without_handoff(self):
        self.mocked_preparation()

        def interrupted(component, expected, run, target, env, reserve, report):
            (run / "downloads" / "partial.tar.xz").write_bytes(b"partial")
            raise KeyboardInterrupt

        with patch.object(bootstrap, "install_component", side_effect=interrupted):
            run, report = bootstrap.prepare(self.repo, self.state, bootstrap.GIB)
        self.assertEqual((report["status"], report["reason"]), ("BLOCKED", "interrupted"))
        self.assertEqual((run / "downloads" / "partial.tar.xz").read_bytes(), b"partial")
        self.assertFalse((run / "environment.sh").exists())

    def test_offline_failure_is_sanitized_and_does_not_publish(self):
        self.mocked_preparation()
        with patch.object(bootstrap, "populate_cache", side_effect=OSError("private absolute path")):
            run, report = bootstrap.prepare(self.repo, self.state, bootstrap.GIB)
        self.assertEqual((report["status"], report["stage"]), ("BLOCKED", "cargo"))
        self.assertNotIn("private absolute path", (run / "report.json").read_text())
        self.assertTrue((run / "toolchain" / "rustc").is_file())
        self.assertFalse((run / "environment.sh").exists())

    def test_bad_archive_sha_prevents_install(self):
        (self.root / "downloads").mkdir()

        def fetch(name, archive):
            archive.write_bytes(b"unverified bytes")

        with patch.object(bootstrap, "download", side_effect=fetch), \
             patch.object(bootstrap, "check_space"), patch.object(bootstrap, "tool") as run:
            with self.assertRaisesRegex(bootstrap.Blocked, "SHA-256"):
                bootstrap.install_component("rustc", "0" * 64, self.root, self.root / "prefix",
                                            self.env, bootstrap.GIB, {})
            run.assert_not_called()
            self.assertFalse((self.root / "extract-rustc").exists())

    def test_bad_archive_path_prevents_install_even_with_matching_digest(self):
        (self.root / "downloads").mkdir()
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:xz") as archive:
            info = tarfile.TarInfo("../../escaped")
            info.size = 1
            archive.addfile(info, io.BytesIO(b"x"))
        raw = payload.getvalue()
        with patch.object(bootstrap, "download", side_effect=lambda name, path: path.write_bytes(raw)), \
             patch.object(bootstrap, "check_space"), patch.object(bootstrap, "tool") as run:
            with self.assertRaises(tarfile.FilterError):
                bootstrap.install_component("rustc", hashlib.sha256(raw).hexdigest(), self.root,
                                            self.root / "prefix", self.env, bootstrap.GIB, {})
            run.assert_not_called()
            self.assertFalse((self.root / "escaped").exists())

    def test_dirty_checkout_and_unapproved_revision(self):
        sha = b"a" * 40 + b"\n"
        origin = bootstrap.ORIGIN.encode()
        with patch.object(bootstrap, "git", side_effect=[(0, sha), (0, origin), (1, b""), (0, b"?? unexpected")]):
            with self.assertRaisesRegex(bootstrap.Blocked, "dirty"):
                bootstrap.check_checkout(self.repo, self.env, {})
        with patch.object(bootstrap, "git",
                          side_effect=[(0, sha), (0, origin), (1, b""), (0, b""), (0, b""), (1, b"")]):
            with self.assertRaisesRegex(bootstrap.Blocked, "origin/main"):
                bootstrap.check_checkout(self.repo, self.env, {})

    def test_cache_covers_locked_closure_and_resolves_offline_separately(self):
        source = self.root / "source"
        source.mkdir()
        lock = source / "Cargo.lock"
        lock.write_bytes(b"unchanged lock")
        sbom = {"components": [{"name": "workspace"}, {"name": "dependency"}]}
        seed = self.root / "seed"
        calls = []

        def invoke(args, cwd, env, **kwargs):
            calls.append((args, cwd, dict(env)))
            return 0, b""

        with patch.object(bootstrap, "tool", side_effect=invoke), \
             patch.object(bootstrap, "LOCK_SHA", hashlib.sha256(lock.read_bytes()).hexdigest()), \
             patch.object(bootstrap, "registry_inputs", return_value=sbom) as verify:
            self.assertEqual(bootstrap.populate_cache(self.root, source, self.root / "rust", seed, self.env, sbom), 1)
        self.assertEqual(calls[0][0][1:3], ["fetch", "--locked"])
        self.assertEqual(calls[1][0][1:4], ["metadata", "--offline", "--locked"])
        self.assertEqual(calls[1][2]["CARGO_HOME"], str(seed))
        verify.assert_called_once_with(source, self.root / "fetched-cache", seed)

    def test_existing_seed_is_verified_and_never_used_as_a_write_destination(self):
        source = self.root / "source"
        source.mkdir()
        lock = source / "Cargo.lock"
        lock.write_bytes(b"unchanged lock")
        existing, seed = self.root / "existing", self.root / "seed"
        existing.mkdir()
        sbom = {"components": [{"name": "workspace"}]}
        with patch.object(bootstrap, "tool", return_value=(0, b"")) as command, \
             patch.object(bootstrap, "LOCK_SHA", hashlib.sha256(lock.read_bytes()).hexdigest()), \
             patch.object(bootstrap, "registry_inputs", return_value=sbom) as verify:
            bootstrap.populate_cache(self.root, source, self.root / "rust", seed, self.env, sbom, existing)
        verify.assert_called_once_with(source, existing, seed)
        command.assert_called_once()
        self.assertEqual(command.call_args.args[0][1:4], ["metadata", "--offline", "--locked"])
        self.assertEqual(command.call_args.args[2]["CARGO_HOME"], str(seed))

    def test_concurrent_attempt_refused_and_previous_evidence_kept(self):
        with bootstrap.workspace(self.state) as first:
            (first / "evidence").write_bytes(b"keep")
            with self.assertRaisesRegex(bootstrap.Blocked, "already active"):
                with bootstrap.workspace(self.state):
                    self.fail("second attempt admitted")
        with bootstrap.workspace(self.state) as second:
            self.assertNotEqual(first, second)
            self.assertEqual((first / "evidence").read_bytes(), b"keep")

    def test_symlinked_state_and_lock_are_rejected(self):
        redirect = self.root / "redirect"
        redirect.mkdir()
        self.state.symlink_to(redirect, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            with bootstrap.workspace(self.state / "unexpected"):
                self.fail("symlinked ancestor accepted")
        self.assertFalse((redirect / "unexpected").exists())
        self.state.unlink()
        self.state.mkdir(mode=0o700)
        (self.state / "bootstrap.lock").symlink_to(redirect / "unexpected")
        with self.assertRaises(OSError):
            with bootstrap.workspace(self.state):
                self.fail("symlinked lock accepted")
        self.assertFalse((redirect / "unexpected").exists())

    def test_nonnative_or_uninstalled_package_blocks_with_exact_version(self):
        rows = []
        for name, version in bootstrap.NATIVE_PACKAGES.items():
            status = "unpacked" if name == "libc6-dev" else "installed"
            rows.append(f"{name}\tamd64\t{status}\t{version}")
        with patch.object(bootstrap, "tool", return_value=(0, "\n".join(rows).encode())), \
             patch.object(bootstrap, "check_executable") as executable:
            with self.assertRaisesRegex(bootstrap.Blocked, "libc6-dev"):
                bootstrap.check_native(self.root, self.env, {}, {}, {})
            executable.assert_not_called()

    def test_state_path_traversal_is_refused_before_creating_directories(self):
        with self.assertRaisesRegex(bootstrap.Blocked, "traversal"):
            with bootstrap.workspace(self.root / "unexpected" / ".." / "elsewhere"):
                self.fail("parent traversal accepted")
        self.assertFalse((self.root / "unexpected").exists())

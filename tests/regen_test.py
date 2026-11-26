"""Independent local black-box tests of capture and rebuild."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "regen.py"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_bytes(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


class RegenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        supplied = os.environ.get("SWSC_REGEN_TEST_BINARY")
        if supplied:
            cls.binary = Path(supplied).resolve(strict=True)
        else:
            if not shutil.which("cargo") or not shutil.which("rustc"):
                raise unittest.SkipTest("Rust toolchain or SWSC_REGEN_TEST_BINARY required")
            build = tempfile.TemporaryDirectory()
            cls.addClassCleanup(build.cleanup)
            target = Path(build.name)
            subprocess.run(
                ["cargo", "build", "--release", "--locked", "--offline"],
                cwd=ROOT, env=os.environ | {"CARGO_TARGET_DIR": str(target)}, check=True,
                capture_output=True, timeout=90,
            )
            cls.binary = target / "release" / "swsc"
        cls.rustc = subprocess.check_output(["rustc", "-Vv"], cwd=ROOT, text=True).strip()
        cls.cargo = subprocess.check_output(["cargo", "-V"], cwd=ROOT, text=True).strip()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / "source"
        self.source.mkdir()
        shutil.copytree(ROOT / "src", self.source / "src")
        for file in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml"):
            shutil.copyfile(ROOT / file, self.source / file)
        self.git("init", "--quiet")
        self.git("add", ".")
        self.git("-c", "user.name=SWSC Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "--quiet", "-m", "Freeze minimal regeneration fixture")
        self.source_commit = self.git("rev-parse", "HEAD").strip()
        self.wire_commit = "1" * 40
        self.bundle = self.directory / "bundle"
        self.bundle.mkdir()
        self.scenario = self.bundle / "scenario.json"
        self.trace = self.bundle / "trace.jsonl"
        self.original = self.directory / "original.jsonl"
        self.plan = self.directory / "spec.json"
        self.manifest = self.directory / "manifest.json"
        self.output = self.directory / "rebuild"
        scenario = json.loads((ROOT / "tests" / "fixtures" / "minimal.json").read_bytes())
        scenario["traffic"].update(traffic_seed=7, fault_seed=11, attempt_limit=2)
        scenario["timing"].update(duration_cycles=14, drain_cycles=2)
        self.scenario.write_bytes(json_bytes(scenario))
        rows = [{"record": "header", "schema_version": 1}]
        rows.extend(
            {"id": packet, "cycle": cycle, "source": 0, "destination": 0, "bytes": 32}
            for packet, cycle in enumerate((0, 8))
        )
        self.trace.write_bytes(b"".join(map(json_bytes, rows)))
        self.assert_success(subprocess.run(
            [self.binary, "stream", "--scenario", self.scenario, "--trace", self.trace,
             "--trace-sha256", sha(self.trace), "--output", self.original, "--commit", self.wire_commit],
            text=True, capture_output=True, check=False, timeout=15,
        ))
        self.spec = {
            "schema_version": 1,
            "id": "tiny-fixture",
            "profile": "baseline",
            "provenance": {
                "source_commit": self.source_commit,
                "wire_commit": self.wire_commit,
                "binary_sha256": sha(self.binary),
                "rustc_vv": self.rustc,
                "cargo_version": self.cargo,
                "source_files": {
                    file.relative_to(self.source).as_posix(): sha(file)
                    for file in [
                        *(self.source / name for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml")),
                        *sorted((self.source / "src").rglob("*.rs")),
                    ]
                },
            },
            "inputs": {
                "scenario": {"path": "scenario.json", "sha256": sha(self.scenario)},
                "trace": {"path": "trace.jsonl", "sha256": sha(self.trace)},
                "policy": None,
            },
            "experiment": {
                "traffic_seed": 7, "fault_seed": 11, "generator": {"algorithm": "splitmix64", "version": 1},
                "horizon": 16, "offered": 2, "measurement": [1, 14], "header_bytes": 16,
                "classification": "B", "source_evidence": "local independently generated test fixture",
            },
        }

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.source, *args], text=True, timeout=15)

    def invoke(self, *args, env=None):
        return subprocess.run([sys.executable, TOOL, *args], cwd=ROOT, text=True,
                              capture_output=True, check=False, timeout=20, env=env)

    def assert_success(self, process):
        self.assertEqual(process.returncode, 0, f"{process.stdout}\n{process.stderr}")

    def assert_failure(self, process):
        self.assertNotEqual(process.returncode, 0, f"{process.stdout}\n{process.stderr}")
        self.assertTrue(process.stderr.strip() or process.stdout.strip(), "CLI must diagnose failure")

    def capture(self, *, original=None, output=None, binary=None):
        self.plan.write_bytes(json_bytes(self.spec))
        args = ["capture", "--spec", self.plan, "--bundle", self.bundle, "--source", self.source,
                "--original", original or self.original, "--output", output or self.manifest,
                "--binary", binary or self.binary]
        return self.invoke(*args)

    def rebuild_args(self, pin, *, binary=None, output=None, timeout=None, source=None,
                     attestation=None, diagnostic=None):
        args = ["rebuild", "--manifest", self.manifest, "--manifest-sha256", pin,
                "--bundle", self.bundle, "--source", source or self.source,
                "--binary", binary or self.binary, "--output", output or self.output]
        if timeout is not None:
            args += ["--timeout-seconds", str(timeout)]
        if attestation is not None:
            receipt, receipt_pin = attestation
            args += ["--source-attestation", receipt, "--source-attestation-sha256", receipt_pin]
        if diagnostic is not None:
            args += ["--diagnostic-output", diagnostic]
        return args

    def rebuild(self, pin, **options):
        return self.invoke(*self.rebuild_args(pin, **options))

    def pin(self):
        self.assert_success(self.capture(binary=self.binary))
        return sha(self.manifest)

    def fingerprint(self, path):
        info = path.stat()
        return info.st_ino, info.st_size, info.st_mtime_ns, sha(path)

    def fake_binary(self, script):
        path = self.directory / "fixture-binary"
        path.write_text(f"#!{sys.executable}\n{script}\n")
        path.chmod(0o700)
        self.spec["provenance"]["binary_sha256"] = sha(path)
        self.assert_success(self.capture(binary=path))
        return path, sha(self.manifest)

    def test_real_round_trip_preserves_all_pinned_inputs(self):
        files = [self.scenario, self.trace, self.original, self.source / "Cargo.lock"]
        before = [self.fingerprint(path) for path in files]
        pin = self.pin()
        self.assertEqual([self.fingerprint(path) for path in files], before)
        files.append(self.manifest)
        before.append(self.fingerprint(self.manifest))
        self.assert_success(self.rebuild(pin))
        self.assertEqual((self.output / "result.jsonl").read_bytes(), self.original.read_bytes())
        self.assertTrue((self.output / "report.json").is_file())
        self.assertEqual([self.fingerprint(path) for path in files], before)
        published = sorted(self.output.iterdir())
        published_before = [self.fingerprint(path) for path in published]
        self.assert_success(self.rebuild(pin))
        self.assertEqual([self.fingerprint(path) for path in published], published_before)
        self.assertEqual([self.fingerprint(path) for path in files], before)

    def test_real_hsf_result_rebuilds_with_policy_pin(self):
        policy = self.bundle / "policy.json"
        policy.write_bytes(json_bytes({
            "schema_version": 1,
            "objects": [{"id": 1, "owner": 0, "size_bytes": 8, "initial_value": 0}],
            "hsf": {
                "initial_epoch": 0, "contexts_per_destination": 1, "replay_window": 4,
                "contexts": [{"id": 0, "source": 0, "domain": 1, "generation": 0, "destinations": [0]}],
                "rules": [
                    {"domain": 1, "object": 1, "operation": operation,
                     "start_byte": 0, "end_byte": 8, "start_epoch": 0, "end_epoch": 1}
                    for operation in ("write", "read")
                ],
                "controls": [], "response_slots": 1,
            },
        }))
        rows = [{"record": "header", "schema_version": 2}]
        rows.extend({
            "id": index, "cycle": cycle, "ingress": 0, "destination": 0, "bytes": 32,
            "response_bytes": 32, "operation": {"object": 1, "offset": 0, "size": 8, "command": command},
        } for index, (cycle, command) in enumerate((
            (0, {"type": "write", "value": 17}),
            (8, {"type": "read"}),
        )))
        self.trace.write_bytes(b"".join(map(json_bytes, rows)))
        self.original = self.directory / "hsf-original.jsonl"
        self.spec["profile"] = "hsf"
        self.spec["experiment"]["classification"] = "A"
        self.spec["inputs"]["trace"]["sha256"] = sha(self.trace)
        self.spec["inputs"]["policy"] = {"path": "policy.json", "sha256": sha(policy)}
        self.assert_success(subprocess.run(
            [self.binary, "hsf-stream", "--scenario", self.scenario, "--policy", policy, "--trace", self.trace,
             "--trace-sha256", sha(self.trace), "--output", self.original, "--commit", self.wire_commit],
            text=True, capture_output=True, check=False, timeout=15,
        ))
        pin = self.pin()
        self.assert_success(self.rebuild(pin))
        self.assertEqual((self.output / "result.jsonl").read_bytes(), self.original.read_bytes())
        changed = policy.read_bytes() + b" "
        policy.write_bytes(changed)
        another_output = self.directory / "after-policy-change"
        self.assert_failure(self.rebuild(pin, output=another_output))
        self.assertFalse(another_output.exists())
        self.assertEqual(policy.read_bytes(), changed)

    def test_external_manifest_pin_rejects_adulteration(self):
        pin = self.pin()
        valid = self.manifest.read_bytes()
        self.manifest.write_bytes(valid + b" ")
        self.assert_failure(self.rebuild(pin))
        self.assertFalse(self.output.exists())
        self.assertEqual(self.manifest.read_bytes(), valid + b" ")
        self.assert_failure(self.rebuild("A" * 64))
        self.assertFalse(self.output.exists())

    def test_authenticated_reference_can_still_fail_byte_reproduction(self):
        reference = self.directory / "different-representation.jsonl"
        raw = b" " + self.original.read_bytes()
        reference.write_bytes(raw)
        self.assert_success(self.capture(original=reference))
        pin = sha(self.manifest)
        snapshot = self.fingerprint(reference), self.fingerprint(self.manifest)
        diagnostic = self.directory / "diagnostic"
        attempt = self.rebuild(pin, diagnostic=diagnostic)
        self.assert_failure(attempt)
        self.assertIn("regenerated bytes or observations differ", attempt.stderr)
        self.assertFalse(self.output.exists())
        candidate = diagnostic / "result.jsonl"
        self.assertEqual(candidate.read_bytes(), self.original.read_bytes())
        report = json.loads((diagnostic / "report.json").read_bytes())
        self.assertEqual(report["verification"], "divergent")
        self.assertEqual(report["manifest_sha256"], pin)
        self.assertEqual(report["expected_result_sha256"], sha(reference))
        self.assertEqual(report["expected_result_bytes"], len(raw))
        self.assertEqual(report["result_sha256"], sha(candidate))
        self.assertEqual(report["result_bytes"], candidate.stat().st_size)
        self.assertEqual((self.fingerprint(reference), self.fingerprint(self.manifest)), snapshot)

    def test_checkout_rejects_dirty_bytes_even_if_spec_hash_matches(self):
        lockfile = self.source / "Cargo.lock"
        lockfile.write_bytes(lockfile.read_bytes() + b"\n# dirty fixture\n")
        self.spec["provenance"]["source_files"]["Cargo.lock"] = sha(lockfile)
        attempt = self.capture()
        self.assert_failure(attempt)
        self.assertIn("source closure Git blob mismatch: Cargo.lock", attempt.stderr)
        self.assertFalse(self.manifest.exists())

    def test_export_requires_intact_externally_pinned_blob_receipt(self):
        pin = self.pin()
        export = self.directory / "export"
        shutil.copytree(self.source, export, ignore=shutil.ignore_patterns(".git"))
        receipt = self.directory / "source-attestation.json"
        blobs = {
            name: self.git("rev-parse", f"{self.source_commit}:{name}").strip()
            for name in self.spec["provenance"]["source_files"]
        }
        raw = json_bytes({"schema_version": 1, "source_commit": self.source_commit, "blobs": blobs})
        receipt.write_bytes(raw)
        receipt_pin = sha(receipt)

        attempt = self.rebuild(pin, source=export)
        self.assert_failure(attempt)
        self.assertIn("externally pinned source attestation", attempt.stderr)
        self.assertFalse(self.output.exists())

        receipt.write_bytes(raw + b" ")
        attempt = self.rebuild(pin, source=export, attestation=(receipt, receipt_pin))
        self.assert_failure(attempt)
        self.assertIn("external source attestation SHA-256 mismatch", attempt.stderr)
        self.assertFalse(self.output.exists())

        receipt.write_bytes(raw)
        self.assert_success(self.rebuild(pin, source=export, attestation=(receipt, receipt_pin)))
        self.assertEqual((self.output / "result.jsonl").read_bytes(), self.original.read_bytes())

    def test_capture_rejects_claimed_toolchain_mismatch(self):
        self.spec["provenance"]["rustc_vv"] += "\nfixture mismatch"
        attempt = self.capture()
        self.assert_failure(attempt)
        self.assertIn("toolchain", attempt.stderr.lower())
        self.assertFalse(self.manifest.exists())

    def test_recipe_seed_mismatch_prevents_manifest_publication(self):
        self.spec["experiment"]["traffic_seed"] += 1
        self.assert_failure(self.capture())
        self.assertFalse(self.manifest.exists())

    def test_lockfile_change_is_rejected_despite_matching_binary(self):
        pin = self.pin()
        lock = self.source / "Cargo.lock"
        mutated = lock.read_bytes() + b"\n# injected fixture change\n"
        lock.write_bytes(mutated)
        self.assert_failure(self.rebuild(pin))
        self.assertFalse(self.output.exists())
        self.assertEqual(lock.read_bytes(), mutated)

    def test_corrupt_pinned_input_is_rejected_before_rebuild(self):
        pin = self.pin()
        changed = self.trace.read_bytes()[:-2]
        self.trace.write_bytes(changed)
        self.assert_failure(self.rebuild(pin))
        self.assertFalse(self.output.exists())
        self.assertEqual(self.trace.read_bytes(), changed)

    def test_incompatible_binary_is_rejected(self):
        pin = self.pin()
        different = self.directory / "incompatible"
        different.write_bytes(self.binary.read_bytes() + b"x")
        different.chmod(0o700)
        self.assert_failure(self.rebuild(pin, binary=different))
        self.assertFalse(self.output.exists())

    def test_storage_collision_preserves_existing_artifact(self):
        pin = self.pin()
        self.output.mkdir()
        marker = self.output / "previous"
        marker.write_bytes(b"do not overwrite")
        self.assert_failure(self.rebuild(pin))
        self.assertEqual(list(self.output.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"do not overwrite")
        unavailable = self.directory / "unavailable"
        unavailable.write_bytes(b"parent is a file")
        self.assert_failure(self.rebuild(pin, output=unavailable / "output"))
        self.assertEqual(unavailable.read_bytes(), b"parent is a file")

    def test_late_output_collision_rolls_back_staging(self):
        binary, pin = self.fake_binary(
            "import os, subprocess, sys\nfrom pathlib import Path\n"
            "if 'stream' in sys.argv:\n"
            f"    result = subprocess.run([{str(self.binary)!r}, *sys.argv[1:]], check=False)\n"
            f"    destination = Path({str(self.output)!r})\n"
            "    destination.mkdir()\n"
            "    (destination / 'occupant').write_bytes(b'competing publication')\n"
            "    raise SystemExit(result.returncode)\n"
            f"os.execv({str(self.binary)!r}, [{str(self.binary)!r}, *sys.argv[1:]])"
        )
        self.assert_failure(self.rebuild(pin, binary=binary))
        self.assertEqual({item.name for item in self.output.iterdir()}, {"occupant"})
        self.assertEqual((self.output / "occupant").read_bytes(), b"competing publication")
        self.assertFalse(list(self.directory.glob(".regen-*")))

    def test_subprocess_error_does_not_publish_partial_result(self):
        binary, pin = self.fake_binary(
            "import os, sys\nfrom pathlib import Path\n"
            "if 'stream' in sys.argv:\n"
            "    output = Path(sys.argv[sys.argv.index('--output') + 1])\n"
            "    output.write_bytes(b'partial fixture output')\n"
            "    raise SystemExit(73)\n"
            f"os.execv({str(self.binary)!r}, [{str(self.binary)!r}, *sys.argv[1:]])"
        )
        self.assert_failure(self.rebuild(pin, binary=binary))
        self.assertFalse(self.output.exists())

    def test_timed_out_subprocess_can_be_retried_without_contaminated_output(self):
        trigger = self.directory / "sleep"
        binary, pin = self.fake_binary(
            "import os, sys, time\nfrom pathlib import Path\n"
            f"if 'stream' in sys.argv and Path({str(trigger)!r}).exists(): time.sleep(30)\n"
            f"os.execv({str(self.binary)!r}, [{str(self.binary)!r}, *sys.argv[1:]])"
        )
        trigger.touch()
        self.assert_failure(self.rebuild(pin, binary=binary, timeout=1))
        self.assertFalse(self.output.exists())
        trigger.unlink()
        self.assert_success(self.rebuild(pin, binary=binary, timeout=10))
        self.assertEqual((self.output / "result.jsonl").read_bytes(), self.original.read_bytes())

    def test_interrupt_does_not_publish_partial_artifact(self):
        launched = self.directory / "launched"
        binary, pin = self.fake_binary(
            "import os, sys, time\nfrom pathlib import Path\n"
            "if 'stream' in sys.argv:\n"
            f"    Path({str(launched)!r}).write_text('running')\n"
            "    time.sleep(30)\n"
            f"os.execv({str(self.binary)!r}, [{str(self.binary)!r}, *sys.argv[1:]])"
        )
        process = subprocess.Popen(
            [sys.executable, TOOL, *self.rebuild_args(pin, binary=binary)],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
        try:
            finish = time.monotonic() + 5
            while not launched.exists() and process.poll() is None and time.monotonic() < finish:
                time.sleep(0.02)
            self.assertTrue(launched.exists(), "test subprocess did not reach simulation")
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=5)
            self.assertNotEqual(process.returncode, 0)
            self.assertFalse(self.output.exists())
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()

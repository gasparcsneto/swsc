"""Black-box campaign v2 tests. Set SWSC_TEST_BINARY to a compiled SWSC CLI."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]
CAMPAIGN = REPO / "tools" / "campaign.py"
ARCHIVER = REPO / "tools" / "archive_result.py"
SCENARIO = REPO / "tests" / "fixtures" / "minimal.json"
REAL_BINARY = os.environ.get("SWSC_TEST_BINARY")
RESPONSE_ID = 1 << 63


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


class Fixture(unittest.TestCase):
    def prepare(self, binary):
        temporary = tempfile.TemporaryDirectory(prefix="swsc-campaign-v2-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.binary = binary
        self.output = self.directory / "campaign"
        self.plan_path = self.directory / "plan.json"
        self.plan = {"schema_version": 2, "commit": "2" * 40,
                     "binary_sha256": digest(binary), "runs": []}
        scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
        scenario["traffic"]["attempt_limit"] = 4
        scenario["timing"]["drain_cycles"] = 4
        self.scenario = self.directory / "case.json"
        write_json(self.scenario, scenario)
        self.policy = self.directory / "policy.json"
        write_json(self.policy, {
            "schema_version": 1,
            "objects": [{"id": 1, "owner": 0, "size_bytes": 8, "initial_value": 0}],
            "hsf": {
                "initial_epoch": 0, "contexts_per_destination": 1, "replay_window": 2,
                "contexts": [{"id": 4, "source": 0, "domain": 2,
                              "generation": 0, "destinations": [0]}],
                "rules": [{"domain": 2, "object": 1, "operation": "write",
                           "start_byte": 0, "end_byte": 8, "start_epoch": 0, "end_epoch": 2}],
                "controls": [{"cycle": 5, "action": {"type": "revoke", "epoch": 1}}],
                "response_slots": 1,
            },
        })

    def add(self, ident, *, profile="baseline", marker=12):
        trace = self.directory / f"{ident}.jsonl"
        request = {"id": 0, "cycle": 0, "destination": 0, "bytes": 8}
        if profile == "hsf":
            write_jsonl(trace, [
                {"record": "header", "schema_version": 2},
                dict(request, ingress=4, response_bytes=8,
                     operation={"object": 1, "offset": 0, "size": 8,
                                "command": {"type": "write", "value": marker}}),
                {"id": 1, "cycle": 3, "replay_of": 0},
            ])
        else:
            write_jsonl(trace, [
                {"record": "header", "schema_version": 1},
                dict(request, source=0),
            ])
        run = {
            "id": ident, "profile": profile,
            "scenario": self.scenario.name, "scenario_sha256": digest(self.scenario),
            "trace": trace.name, "trace_sha256": digest(trace),
            "traffic_seed": 0, "fault_seed": 0, "offered": 2 if profile == "hsf" else 1,
        }
        if profile == "hsf":
            run.update(policy=self.policy.name, policy_sha256=digest(self.policy))
        self.plan["runs"].append(run)

    def launch(self, *args):
        write_json(self.plan_path, self.plan)
        return subprocess.run([
            sys.executable, "-B", CAMPAIGN, "--binary", self.binary, "--plan", self.plan_path,
            "--output", self.output, *args,
        ], text=True, capture_output=True, timeout=30)

    def archived(self):
        return sorted(path for path in (self.output / ".archives").iterdir()
                      if not path.name.startswith("."))

    def restore_records(self, entry):
        output = self.directory / f"raw-{entry.name}.jsonl"
        proc = subprocess.run([sys.executable, "-B", ARCHIVER, "restore", "--entry", entry,
                               "--output", output], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(digest(output), entry.name)
        return [json.loads(line) for line in output.read_bytes().splitlines()]


@unittest.skipUnless(REAL_BINARY, "set SWSC_TEST_BINARY to exercise the real CLI")
class CampaignV2(Fixture):
    def setUp(self):
        self.prepare(Path(REAL_BINARY).resolve(strict=True))

    def test_mixed_profiles_resume_across_bounded_batches(self):
        self.add("01-hsf", profile="hsf", marker=12)
        self.add("02-baseline")
        self.add("03-hsf", profile="hsf", marker=19)
        reports = [
            (["01-hsf completed"], ["02-baseline", "03-hsf"]),
            (["01-hsf verified", "02-baseline completed"], ["03-hsf"]),
            (["01-hsf verified", "02-baseline verified", "03-hsf completed"], []),
        ]
        for ordinal, (required, missing) in enumerate(reports, 1):
            proc = self.launch("--batch-size", "1")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for message in required:
                self.assertIn(message, proc.stdout)
            self.assertIn(f"batch complete: 1 new runs; pending {len(missing)}", proc.stdout)
            for run in missing:
                self.assertFalse((self.output / run).exists(), run)
            self.assertEqual(len(self.archived()), ordinal)
            plan_marker = json.loads((self.output / ".plan.json").read_bytes())
            self.assertEqual(plan_marker["plan_sha256"], digest(self.plan_path))
            self.assertEqual(plan_marker["runs"], 3)
            completed = self.plan["runs"][:ordinal]
            for run in completed:
                checkpoint_dir = self.output / run["id"]
                self.assertFalse((checkpoint_dir / "result.jsonl").exists())
                manifest = json.loads((checkpoint_dir / "manifest.json").read_bytes())
                self.assertEqual(manifest["identity"]["profile"], run["profile"])
                self.assertEqual(manifest["archive"]["raw"]["sha256"], manifest["result"]["sha256"])
                if run["profile"] == "hsf":
                    self.assertEqual(manifest["identity"]["policy_sha256"], digest(self.policy))

        # Inspect raw bytes through the restoration path, not through campaign internals.
        outputs = [self.restore_records(entry) for entry in self.archived()]
        hsf = [rows for rows in outputs if rows[0]["schema_version"] == 2]
        baseline = [rows for rows in outputs if rows[0]["schema_version"] == 1]
        self.assertEqual(len(baseline), 1)
        self.assertEqual(len(hsf), 2)
        effects = set()
        for rows in hsf:
            self.assertEqual(rows[0]["policy_sha256"], digest(self.policy))
            effect_rows = [row["commit"] for row in rows if row["record"] == "commit"]
            self.assertEqual(len(effect_rows), 1)
            self.assertEqual(effect_rows[0]["request_id"], 0)
            effects.add(effect_rows[0]["effect"]["value"])
            self.assertEqual([row["request_id"] for row in rows if row["record"] == "confirmation"], [0])
            self.assertEqual([row["packet"] for row in rows if row["record"] == "response"], [RESPONSE_ID])
            final = {row["packet"]: row["state"] for row in rows if row["record"] == "terminal"}
            self.assertEqual(set(final), {0, 1, RESPONSE_ID})
            self.assertEqual(final[1]["reason"], "replay_duplicate")
            self.assertEqual(len([row for row in rows if row["record"] == "control"]), 1)
        self.assertEqual(effects, {12, 19})
        proc = self.launch("--batch-size", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sum(line.endswith(" verified") for line in proc.stdout.splitlines()), 3)
        self.assertEqual(len(self.archived()), 3)

    def test_policy_changes_and_reduced_prefix_do_not_resume(self):
        self.add("one", profile="hsf")
        self.add("two", profile="hsf")
        first = self.launch("--batch-size", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        checkpoint = (self.output / "one" / "manifest.json").read_bytes()
        policy = self.policy.read_bytes()
        self.policy.write_bytes(policy + b" ")
        changed = self.launch("--batch-size", "1")
        self.assertNotEqual(changed.returncode, 0)
        self.assertIn("policy", changed.stderr.lower())
        self.policy.write_bytes(policy)
        second = self.plan["runs"].pop()
        reduced = self.launch("--batch-size", "1")
        self.assertNotEqual(reduced.returncode, 0)
        self.assertIn("plan", reduced.stderr.lower())
        self.plan["runs"].append(second)
        self.assertEqual((self.output / "one" / "manifest.json").read_bytes(), checkpoint)
        self.assertFalse((self.output / "two").exists())
        restored = self.launch("--batch-size", "1")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertIn("one verified", restored.stdout)
        self.assertIn("two completed", restored.stdout)
        self.assertEqual(len(self.archived()), 1, "identical raw results share a CAS entry")

    def test_missing_next_input_preserves_committed_batch_and_can_resume(self):
        self.add("one", profile="hsf")
        self.add("two")
        first = self.launch("--batch-size", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("one completed", first.stdout)
        previous = self.output / "one"
        archived = self.archived()
        self.assertEqual(len(archived), 1)
        preserved = [previous / "manifest.json", previous / "scenario.json",
                     archived[0] / "manifest.json", archived[0] / "result.zst"]
        before = {path: (digest(path), path.stat().st_mtime_ns) for path in preserved}

        trace = self.directory / self.plan["runs"][1]["trace"]
        backup = trace.with_suffix(".saved")
        expected = digest(trace)
        trace.rename(backup)
        try:
            interrupted = self.launch("--batch-size", "1")
            self.assertNotEqual(interrupted.returncode, 0)
            self.assertIn("one verified", interrupted.stdout)
            self.assertIn(trace.name, interrupted.stderr)
            self.assertFalse((self.output / "two").exists())
            self.assertEqual(self.archived(), archived)
            self.assertEqual(
                {path: (digest(path), path.stat().st_mtime_ns) for path in preserved}, before,
            )
        finally:
            backup.rename(trace)

        self.assertEqual(digest(trace), expected)
        resumed = self.launch("--batch-size", "1")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("one verified", resumed.stdout)
        self.assertIn("two completed", resumed.stdout)
        self.assertEqual(len(self.archived()), 2)
        self.assertEqual(
            {path: (digest(path), path.stat().st_mtime_ns) for path in preserved}, before,
        )

    def test_changed_scenario_manifest_with_matching_claimed_digest_blocks_resume(self):
        self.add("one", profile="hsf")
        self.add("two")
        first = self.launch("--batch-size", "1")
        self.assertEqual(first.returncode, 0, first.stderr)

        previous = self.output / "one"
        archived = self.archived()
        scenario_path = previous / "scenario.json"
        checkpoint_path = previous / "manifest.json"
        scenario = json.loads(scenario_path.read_bytes())
        scenario["scenario"]["traffic"]["traffic_seed"] = 17
        write_json(scenario_path, scenario)
        checkpoint = json.loads(checkpoint_path.read_bytes())
        checkpoint["scenario_manifest_sha256"] = digest(scenario_path)
        write_json(checkpoint_path, checkpoint)
        expected = {path: digest(path) for path in (scenario_path, checkpoint_path)}

        resumed = self.launch("--batch-size", "1")
        self.assertNotEqual(resumed.returncode, 0)
        self.assertIn("checkpoint scenario differs from pinned input", resumed.stderr)
        self.assertNotIn("one verified", resumed.stdout)
        self.assertNotIn("two completed", resumed.stdout)
        self.assertFalse((self.output / "two").exists())
        self.assertEqual(self.archived(), archived)
        self.assertEqual({path: digest(path) for path in expected}, expected)

    def test_understated_checkpoint_result_size_blocks_resume(self):
        self.add("one", profile="hsf")
        self.add("two")
        first = self.launch("--batch-size", "1")
        self.assertEqual(first.returncode, 0, first.stderr)

        checkpoint_path = self.output / "one" / "manifest.json"
        checkpoint = json.loads(checkpoint_path.read_bytes())
        archived = self.archived()
        archive_manifest = json.loads((archived[0] / "manifest.json").read_bytes())
        self.assertEqual(checkpoint["result"]["bytes"], archive_manifest["raw"]["bytes"])
        checkpoint["result"]["bytes"] -= 1
        write_json(checkpoint_path, checkpoint)
        expected = digest(checkpoint_path)

        resumed = self.launch("--batch-size", "1")
        self.assertNotEqual(resumed.returncode, 0)
        self.assertIn("archive metadata disagrees with checkpoint", resumed.stderr)
        self.assertNotIn("one verified", resumed.stdout)
        self.assertNotIn("two completed", resumed.stdout)
        self.assertFalse((self.output / "two").exists())
        self.assertEqual(self.archived(), archived)
        self.assertEqual(digest(checkpoint_path), expected)

    def test_corrupt_prior_archive_blocks_new_launch(self):
        self.add("one", profile="hsf")
        self.add("two")
        first = self.launch("--batch-size", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        archive = self.archived()[0] / "result.zst"
        changed = archive.read_bytes()[:-1]
        archive.write_bytes(changed)
        checkpoint = (self.output / "one" / "manifest.json").read_bytes()
        resumed = self.launch("--batch-size", "1")
        self.assertNotEqual(resumed.returncode, 0)
        self.assertNotIn("two completed", resumed.stdout)
        self.assertFalse((self.output / "two").exists())
        self.assertEqual(archive.read_bytes(), changed)
        self.assertEqual((self.output / "one" / "manifest.json").read_bytes(), checkpoint)


class DiskBarrier(Fixture):
    def test_insufficient_disk_does_not_invoke_simulator(self):
        with tempfile.TemporaryDirectory(prefix="swsc-campaign-sentinel-") as folder:
            sentinel = Path(folder) / "simulator.py"
            marker = sentinel.with_suffix(".invoked")
            sentinel.write_text(
                f"#!{sys.executable}\nfrom pathlib import Path\n"
                f"Path({str(marker)!r}).touch()\nraise SystemExit(23)\n",
                encoding="utf-8",
            )
            sentinel.chmod(0o700)
            self.prepare(sentinel)
            self.add("one")
            proc = self.launch("--min-free-bytes", str(1 << 60))
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("insufficient free space", proc.stderr.lower())
            self.assertFalse(marker.exists(), "simulator must not launch before disk check")
            self.assertFalse((self.output / "one").exists())


if __name__ == "__main__":
    unittest.main()

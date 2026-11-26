import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TOOL = Path(__file__).resolve().parents[1] / "tools" / "campaign.py"
FAKE_BINARY = """#!{python}
import json
from pathlib import Path
import sys

args = dict(zip(sys.argv[2::2], sys.argv[3::2]))
out = Path(args['--output'])
commit = args['--commit']
sha = "a" * 64
if sys.argv[1] == "publish":
    out.write_text(json.dumps({{"commit":commit,"scenario_sha256":sha,"scenario":{{"traffic":{{"traffic_seed":29,"fault_seed":0}}}}}}))
else:
    Path(__file__).with_suffix(".calls").open("a").write(args["--trace"] + "\\n")
    header = {{"record":"header","schema_version":1,"commit":commit,"scenario_sha256":sha,"trace_sha256":args["--trace-sha256"]}}
    row = {{"record":"terminal","packet":0,"state":{{"state":"refused"}}}}
    event = {{"record":"event","event":{{"packet":0,"sequence":0,"kind":{{"type":"offered"}}}}}}
    footer = {{"record":"footer","event_count":1,"terminal_count":1,"counts":{{"offered":1,"admitted":0,"refused":1,"pending_admission":0,"delivered":0,"dropped":0,"in_flight":0}}}}
    records = [header, event, row, footer]
    trace = Path(args["--trace"]).read_text()
    if trace == "truncate":
        records.pop()
    if trace == "fail" and not Path(__file__).with_suffix(".retried").exists():
        Path(__file__).with_suffix(".retried").touch()
        out.write_text("partial")
        sys.exit(3)
    if trace == "extra":
        records.append(row)
    if trace == "late":
        records.insert(-1, {{"record":"event","event":{{"packet":0,"sequence":1,"kind":{{"type":"refused"}}}}}})
        footer["event_count"] = 2
    out.write_text("".join(json.dumps(record) + "\\n" for record in records))
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Campaign(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.binary = self.dir / "sim.py"
        self.binary.write_text(FAKE_BINARY.format(python=sys.executable))
        self.binary.chmod(0o755)
        self.scenario = self.dir / "scenario.json"
        self.scenario.write_text("{}")
        self.out = self.dir / "out"
        self.plan_path = self.dir / "plan.json"
        self.plan = {
            "schema_version": 1,
            "commit": "1" * 40,
            "binary_sha256": digest(self.binary),
            "runs": [],
        }

    def case(self, id, value="trace"):
        trace = self.dir / f"{id}.jsonl"
        trace.write_text(value)
        self.plan["runs"].append({
            "id": id,
            "scenario": self.scenario.name,
            "scenario_sha256": digest(self.scenario),
            "trace": trace.name,
            "trace_sha256": digest(trace),
            "traffic_seed": 29,
            "fault_seed": 0,
            "offered": 1,
        })

    def launch(self):
        self.plan_path.write_text(json.dumps(self.plan))
        return subprocess.run(
            [sys.executable, TOOL, "--plan", self.plan_path, "--output", self.out, "--binary", self.binary],
            capture_output=True, text=True,
        )

    def calls(self):
        return len(self.binary.with_suffix(".calls").read_text().splitlines())

    def test_completed_run_is_verified_and_not_reexecuted(self):
        self.case("one")
        first = self.launch()
        self.assertEqual(first.returncode, 0, first.stderr)
        manifest = self.out / "one" / "manifest.json"
        before = manifest.read_bytes()
        second = self.launch()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("one verified", second.stdout)
        self.assertEqual(self.calls(), 1)
        self.assertEqual(manifest.read_bytes(), before)

    def test_failure_keeps_previous_runs_and_restarts_only_missing_run(self):
        self.case("one")
        self.case("two", "fail")
        first = self.launch()
        self.assertNotEqual(first.returncode, 0)
        self.assertTrue((self.out / "one" / "manifest.json").exists())
        self.assertFalse((self.out / "two").exists())
        self.assertFalse(list(self.out.glob(".swsc-run-*")))
        second = self.launch()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.calls(), 3)
        self.assertIn("one verified", second.stdout)
        self.assertIn("two completed", second.stdout)

    def test_refuses_corrupt_checkpoint_or_different_identity(self):
        self.case("one")
        self.assertEqual(self.launch().returncode, 0)
        self.plan["commit"] = "2" * 40
        self.assertNotEqual(self.launch().returncode, 0)
        self.plan["commit"] = "1" * 40
        result = self.out / "one" / "result.jsonl"
        result.write_bytes(result.read_bytes().replace(b'"refused"', b'"altered"', 1))
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertEqual(self.calls(), 1)

    def test_rejects_a_reduced_or_reordered_plan_in_the_same_namespace(self):
        self.case("one")
        self.case("two")
        self.assertEqual(self.launch().returncode, 0)
        self.plan["runs"].reverse()
        self.assertNotEqual(self.launch().returncode, 0)
        self.plan["runs"].pop()
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertEqual(self.calls(), 2)

    def test_prevents_invalid_output_and_changed_inputs(self):
        self.case("partial", "truncate")
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertFalse((self.out / "partial").exists())
        self.plan["runs"].clear()
        self.out = self.dir / "extra-output"
        self.case("extra", "extra")
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertFalse((self.out / "extra").exists())
        self.plan["runs"].clear()
        self.out = self.dir / "late-output"
        self.case("late", "late")
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertFalse((self.out / "late").exists())
        self.plan["runs"].clear()
        self.out = self.dir / "different-output"
        self.case("different")
        (self.dir / "different.jsonl").write_text("changed")
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertEqual(self.calls(), 3)


if __name__ == "__main__":
    unittest.main()

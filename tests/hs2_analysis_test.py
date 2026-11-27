"""Exercise C07 H-S2 analysis links and statistical policy without simulation."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks/c07"))
import hs2_analysis as analysis


class Hs2AnalysisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        _, historical = analysis.history()
        self.name = "hs2-load01-seed00"
        old = historical[self.name]
        self.proof = json.loads((ROOT / "benchmarks/c07/hs2-projection-controls.json").read_bytes())["controls"][0]
        self.ids = analysis.logical_ids(1, 0)
        case = old["input"]
        runs = []
        for arm, ident in self.ids.items():
            is_hsf = arm == "hsf"
            scenario = case["scenario" if is_hsf else "baseline"]
            trace = case["wire" if is_hsf else "original"]
            run = {
                "id": ident, "profile": arm, "scenario": scenario["path"], "scenario_sha256": scenario["sha256"],
                "trace": trace["path"], "trace_sha256": trace["sha256"], "offered": case["offers"],
                "traffic_seed": 0, "fault_seed": 0,
            }
            if is_hsf:
                run.update(policy=case["policy"]["path"], policy_sha256=case["policy"]["sha256"])
            runs.append(run)
        self.plan = {
            "schema_version": 2, "commit": analysis.history()[0],
            "binary_sha256": old["binary_sha256"], "runs": runs,
        }
        execution = self.put("plan.json", self.plan)
        self.identities = dict(analysis.evidence_index.read_plan(self.root / "plan.json", execution["sha256"]))
        inputs = self.put("inputs.json", (ROOT / "benchmarks/hsf_cap/records/inputs.json").read_bytes())
        proof = self.put("projection.json", (ROOT / "benchmarks/c07/hs2-projection-controls.json").read_bytes())
        self.bindings = {
            "schema_version": 1, "scope": "historical_controls", "freeze_sha256": analysis.FREEZE_SHA256,
            "execution_plan": execution, "pairs": [{"case": self.name, "inputs": inputs, "projection": proof}],
            "receipts": [],
        }
        self.raw = b"fixture verified by its digest, not a simulated result\n"
        original = {"sha256": sha256(self.raw).hexdigest(), "bytes": len(self.raw)}
        self.put("result.jsonl", self.raw)
        self.receipt = {
            "schema_version": 1, "id": self.ids["baseline"], "plan_sha256": execution["sha256"],
            "identity": self.identities[self.ids["baseline"]], "original": original,
            "artifacts": [{"kind": "raw", "path": "result.jsonl", **original}],
        }

    def put(self, name, obj):
        raw = obj if isinstance(obj, bytes) else analysis.regen.canonical(obj)
        (self.root / name).write_bytes(raw)
        return {"path": name, "sha256": sha256(raw).hexdigest()}

    def attach_receipt(self):
        pin = self.put("receipt.json", self.receipt)
        self.bindings["receipts"] = [{"id": self.receipt["id"], "receipt": pin}]

    def analyze(self):
        binding = self.put("bindings.json", self.bindings)
        with patch.object(analysis, "verify", return_value=self.proof):
            return analysis.analyze(self.root / "bindings.json", binding["sha256"], self.root, self.root)

    def test_projection_uses_distinct_trace_pins_for_same_logical_pair(self):
        result = self.analyze()
        self.assertFalse(result["campaign_gate_closed"])
        self.assertEqual(len(result["qualified_input_pairs"]), 1)
        qualified = result["qualified_input_pairs"][0]
        self.assertEqual(qualified["run_ids"], self.ids)
        self.assertNotEqual(qualified["trace_sha256"]["baseline_v1"], qualified["trace_sha256"]["hsf_v2"])
        self.assertEqual(result["verified_result_receipts"], {})
        self.assertEqual(result["conditions"][0]["metrics"]["p50"]["status"], "historical_controls_only")

    def test_repinning_swapped_traces_scenario_policy_or_seed_is_rejected(self):
        orig = self.identities[self.ids["hsf"]]
        for field, alternate in (
            ("trace_sha256", self.proof["trace_sha256"]["baseline_v1"]),
            ("scenario_sha256", self.proof["scenario_sha256"]["baseline"]),
            ("policy_sha256", "1" * 64),
            ("traffic_seed", 2),
        ):
            with self.subTest(field=field):
                changed = {self.ids["hsf"]: {**orig, field: alternate}}
                with self.assertRaisesRegex(ValueError, "proof differs from execution-plan arm"):
                    analysis.check_identity(changed, self.ids["hsf"], "hsf", self.proof)

    def test_root_execution_plan_pin_is_verified(self):
        self.bindings["execution_plan"]["sha256"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "external C07 plan SHA-256 mismatch"):
            self.analyze()

    def test_projection_pin_and_independent_recalculation(self):
        row = self.bindings["pairs"][0]
        valid = row["projection"]
        row["projection"] = {**valid, "sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "projection SHA-256 mismatch"):
            self.analyze()
        row["projection"] = valid
        wrong = {**self.proof, "projection": {**self.proof["projection"], "sha256": "0" * 64}}
        binding = self.put("bindings.json", self.bindings)
        with patch.object(analysis, "verify", return_value=wrong):
            with self.assertRaisesRegex(ValueError, "proof differs from recomputed inputs"):
                analysis.analyze(self.root / "bindings.json", binding["sha256"], self.root, self.root)

    def test_receipt_pin_bundle_drift_and_repinning_against_wrong_plan(self):
        self.attach_receipt()
        path = self.root / "receipt.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "execution receipt SHA-256 mismatch"):
            self.analyze()
        saved = self.receipt["plan_sha256"]
        self.receipt["plan_sha256"] = "0" * 64
        self.attach_receipt()
        with self.assertRaisesRegex(ValueError, "receipt identity disagrees with frozen plan"):
            self.analyze()
        self.receipt["plan_sha256"] = saved
        self.attach_receipt()
        (self.root / "result.jsonl").write_bytes(b"X" + self.raw[1:])
        with self.assertRaisesRegex(ValueError, "artifact SHA-256 mismatch"):
            self.analyze()
        (self.root / "result.jsonl").write_bytes(self.raw)
        with self.assertRaisesRegex(ValueError, "receipt differs from the published raw result"):
            self.analyze()

    def test_historical_summary_uses_window_throughput_and_cohort_percentiles(self):
        _, anchors = analysis.history()
        published = anchors[self.name]["baseline"]
        measurement, cohort = published["measurement"], published["cohort"]
        observed = {
            "throughput": {
                "requests_per_cycle": {"numerator": measurement["deliveries"], "denominator": measurement["cycles"]},
                "request_payload_bytes_per_cycle": {
                    "numerator": measurement["served_payload_bytes"], "denominator": measurement["cycles"],
                },
            },
            "cohort": {"requests": {
                "latency_cycles": dict(cohort["latency_cycles"]), "counts": {"delivered": cohort["delivered"]},
                "censored": {"count": cohort["censored"]},
            }},
        }
        analysis.verify_historical_metrics(observed, published)
        observed["cohort"]["requests"]["latency_cycles"]["p50"] += 1
        with self.assertRaisesRegex(ValueError, "observations disagree with published metrics"):
            analysis.verify_historical_metrics(observed, published)

    def test_historical_reproduction_receipt_pins_every_metadata_file(self):
        summary = json.loads((ROOT / "benchmarks/c07/hs2-analysis-controls.json").read_bytes())
        self.assertFalse(summary["campaign_gate_closed"])
        self.assertEqual(summary["scope"], "historical_controls")
        recipe = summary["reproduction"]
        for entry in recipe["published_inputs"]:
            self.assertEqual(sha256((ROOT / entry["source"]).read_bytes()).hexdigest(), entry["sha256"])
        for entry in recipe["metadata"]:
            self.assertEqual(sha256(analysis.regen.canonical(entry["document"])).hexdigest(), entry["sha256"])
        bindings = next(entry for entry in recipe["metadata"] if entry["path"] == "bindings.json")
        self.assertEqual(bindings["sha256"], summary["bindings_sha256"])
        self.assertEqual(len(summary["verified_result_receipts"]), 4)
        self.assertEqual(len(summary["differences"]), 10)

    def test_bootstrap_preserves_ascending_seed_order_and_historical_no_inference(self):
        observations = {}
        for seed in reversed(analysis.SEEDS):
            ids = analysis.logical_ids(1, seed)
            for arm in analysis.ARMS:
                observed = 10 if arm == "baseline" else 10 + seed
                observations[ids[arm]] = {"cohort": {"requests": {"latency_cycles": {"p50": observed}}}}
        with patch.dict(analysis.METRICS, {"p50": analysis.METRICS["p50"]}, clear=True):
            with patch.object(analysis.stats, "bootstrap", wraps=analysis.stats.bootstrap) as boot:
                newer = analysis.analyze_condition(1, observations, "campaign")["metrics"]["p50"]
                boot.assert_called_once_with([Fraction(seed) for seed in analysis.SEEDS])
                past = analysis.analyze_condition(1, observations, "historical_controls")["metrics"]["p50"]
                self.assertEqual(boot.call_count, 1)
            self.assertEqual(newer["interval_scope"], "complete")
            self.assertEqual(newer["mean_difference"], {"numerator": 29, "denominator": 2})
            self.assertEqual(past["status"], "historical_controls_only")
            self.assertIsNone(past["interval_95"])
            del observations[analysis.logical_ids(1, 7)["hsf"]]
            incomplete = analysis.analyze_condition(1, observations, "campaign")["metrics"]["p50"]
            self.assertEqual(incomplete["status"], "incomplete_runs")
            self.assertEqual(incomplete["defined_pairs"], 29)
            self.assertIsNone(incomplete["interval_95"])

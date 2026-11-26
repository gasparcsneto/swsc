"""Exact statistical records checked against raw and arithmetic oracles."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import regen_test

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import scientific_statistics as statistics


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True) + "\n")
    return sha(path)


def raw_histograms(result, trace, window):
    """Simple whole-file oracle for small directed fixtures only."""
    offers = {row["id"]: row["cycle"] for line in trace.read_text().splitlines()[1:]
              if "id" in (row := json.loads(line))}
    rows = [json.loads(line) for line in result.read_text().splitlines()]
    envelopes = {}
    all_requests, cohort_requests = Counter(), Counter()
    all_responses, cohort_responses = Counter(), Counter()
    response_base = 1 << 63
    for row in rows:
        if row["record"] == "response":
            envelopes[row["request_id"]] = row["offer"]["cycle"]
        if row["record"] != "terminal" or row["state"]["state"] != "delivered":
            continue
        packet = row["packet"]
        response = packet >= response_base
        request = packet - response_base if response else packet
        original = offers[request]
        offered = envelopes[request] if response else original
        elapsed = row["state"]["cycle"] - offered
        (all_responses if response else all_requests)[elapsed] += 1
        if window[0] <= original < window[1]:
            (cohort_responses if response else cohort_requests)[elapsed] += 1
    return [sorted(scope.items()) for scope in (
        all_requests, cohort_requests, all_responses, cohort_responses,
    )]


class StatisticsTest(unittest.TestCase):
    def make_pairing(self):
        negative = [f"xy-{seed}" for seed in range(30)]
        positive = [f"up-down-{seed}" for seed in range(30)]
        contrast = {
            "id": "delivery", "stratum": {"width": 8, "packet_bytes": 32},
            "negative": negative, "positive": positive, "negative_route": "xy",
            "positive_route": "up_down", "metric": ["delivery"], "primary": True,
        }
        records = {}
        for seed in range(30):
            for identifier, route, numerator in ((negative[seed], "xy", seed), (positive[seed], "up_down", seed + 1)):
                records[identifier] = {
                    "id": identifier, "schema_version": 1,
                    "experiment": {"traffic_seed": seed, "fault_seed": seed, "horizon": 21000,
                                   "measurement": [1000, 11000], "header_bytes": 16,
                                   "offered": 100, "generator": {"algorithm": "splitmix64", "version": 1}},
                    "factors": {"width": 8, "height": 8, "packet_bytes": 32, "routing": route,
                                "pattern": "uniform", "load_numerator": 1, "load_denominator": 100,
                                "faults_sha256": "0"*64, "routing_comparison_sha256": "1"*64, "profile": "baseline"},
                    "input_pins": {"trace": {"sha256": f"{seed:064x}"}},
                    "physical_connectivity": {},
                    "observations": {"delivery": {"numerator": numerator, "denominator": 100}},
                }
        return contrast, records

    def test_physical_reach_uses_original_and_operational_denominators(self):
        geometry = {
            "tiles": [{"id": tile, "kind": "compute" if tile < 2 else "memory"} for tile in range(4)],
            "links": [{"from": source, "to": target}
                      for source, target in ((0, 2), (2, 0), (1, 3), (3, 1), (0, 1), (1, 0))],
            "faults": {"tiles": [3], "links": [{"from": 0, "to": 1}]},
        }
        reach = statistics.physical_connectivity(geometry)
        self.assertEqual(reach["largest_operational_component"], 2)
        self.assertEqual(reach["connected_compute_memory_per_original_pair"], {"numerator": 1, "denominator": 4})
        self.assertEqual(reach["connected_compute_memory_per_operational_pair"], {"numerator": 1, "denominator": 2})

    def test_paired_bootstrap_and_primary_decision(self):
        contrast, records = self.make_pairing()
        computed = statistics.summarize_contrast(contrast, records)
        self.assertEqual(computed["defined_pairs"], 30)
        self.assertEqual(computed["mean_difference"], {"numerator": 1, "denominator": 100})
        self.assertEqual(computed["interval_95"], [computed["mean_difference"]] * 2)
        self.assertEqual(computed["positive_difference_decision"], "supports_positive_difference")

    def test_ranked_heterogeneous_bootstrap_golden(self):
        self.assertEqual(tuple(next(statistics.bootstrap_indices(30))[:8]),
                         (6, 14, 8, 20, 13, 0, 21, 7))
        mean, bounds = statistics.bootstrap([Fraction(index) for index in range(30)])
        self.assertEqual(mean, Fraction(29, 2))
        self.assertEqual(bounds, (Fraction(343, 30), Fraction(527, 30)))

    def test_missing_and_null_distinct_without_seed_replacement(self):
        contrast, records = self.make_pairing()
        records["xy-1"]["observations"]["delivery"] = None
        missing = records.pop("up-down-2")
        result = statistics.summarize_contrast(contrast, records)
        self.assertEqual(result["status"], "incomplete_runs")
        self.assertEqual(result["pairs"][1]["negative"], {"available": True, "id": "xy-1", "value": None})
        self.assertEqual(result["pairs"][2]["positive"], {"available": False, "id": "up-down-2", "value": None})
        self.assertIsNone(result["interval_95"])
        records["up-down-2"] = missing
        result = statistics.summarize_contrast(contrast, records)
        self.assertEqual(result["status"], "inconclusive")
        self.assertIsNone(result["interval_95"])
        contrast["primary"] = False
        result = statistics.summarize_contrast(contrast, records)
        self.assertEqual(result["defined_pairs"], 29)
        self.assertEqual(result["interval_scope"], "secondary")

    def test_pair_rejects_different_traffic_map_seed_and_stratum(self):
        contrast, records = self.make_pairing()
        for branch, key in (("experiment", "traffic_seed"), ("factors", "width"),
                            ("factors", "faults_sha256"), ("input_pins", "trace")):
            with self.subTest(field=key):
                record = records["up-down-0"]
                old = record[branch][key]
                record[branch][key] = {"sha256": "wrong"} if key == "trace" else "wrong"
                with self.assertRaises(ValueError):
                    statistics.summarize_contrast(contrast, records)
                record[branch][key] = old

    def test_same_route_fault_pair_keeps_capacity_but_hsf_pair_can_change_envelope(self):
        contrast, records = self.make_pairing()
        contrast["positive_route"] = "xy"
        for seed in range(30):
            records[f"up-down-{seed}"]["factors"]["routing"] = "xy"
            records[f"up-down-{seed}"]["factors"]["faults_sha256"] = "2" * 64
        self.assertEqual(statistics.summarize_contrast(contrast, records)["status"], "complete")

        # The digest pins the envelope, including capacities, excluding map and route.
        arm = records["up-down-0"]["factors"]
        arm["routing_comparison_sha256"] = "3" * 64
        with self.assertRaisesRegex(ValueError, "scenario envelope"):
            statistics.summarize_contrast(contrast, records)

        for seed in range(30):
            records[f"up-down-{seed}"]["factors"]["profile"] = "hsf"
        self.assertEqual(statistics.summarize_contrast(contrast, records)["status"], "complete")

    def test_pinned_plan_and_appendable_receipt_prefix(self):
        contrast, records = self.make_pairing()
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            plan, receipts, run_path = (directory / name for name in ("plan", "receipts", "run"))
            plan_pin = write(plan, {"schema_version": 1, "runs": sorted(records), "contrasts": [contrast]})
            index = {"schema_version": 1, "plan_sha256": plan_pin, "runs": []}
            empty_pin = write(receipts, index)
            initial = statistics.aggregate(plan, plan_pin, receipts, empty_pin, directory)
            self.assertEqual(initial["available_runs"], 0)
            pin = write(run_path, records["xy-0"])
            index["runs"].append({"id": "xy-0", "record": "run", "sha256": pin})
            partial_pin = write(receipts, index)
            observed = statistics.aggregate(plan, plan_pin, receipts, partial_pin, directory)
            self.assertEqual(observed["planned_runs"], 60)
            self.assertEqual(observed["available_runs"], 1)
            self.assertEqual(observed["contrasts"][0]["pairs"][0]["negative"]["value"]["numerator"], 0)
            with self.assertRaisesRegex(ValueError, "receipts SHA-256"):
                statistics.aggregate(plan, plan_pin, receipts, empty_pin, directory)
            run_path.write_text("tampered")
            with self.assertRaisesRegex(ValueError, "scientific record SHA-256"):
                statistics.aggregate(plan, plan_pin, receipts, partial_pin, directory)

    def test_interrupted_publication_retries_without_overwriting(self):
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            output = directory / "canonical.json"
            payload = b'{"version":1}\n'

            def interrupt(staging, data):
                staging.write_bytes(data[:2])
                self.assertFalse(output.exists())
                raise KeyboardInterrupt

            with patch.object(statistics.regen, "write_file", interrupt), self.assertRaises(KeyboardInterrupt):
                statistics.publish(output, payload)
            self.assertEqual(list(directory.iterdir()), [])

            statistics.publish(output, payload)
            inode = output.stat().st_ino
            statistics.publish(output, payload)
            self.assertEqual(output.stat().st_ino, inode)
            with self.assertRaisesRegex(ValueError, "existing statistics output differs"):
                statistics.publish(output, b"changed")
            self.assertEqual(output.read_bytes(), payload)


class ArtifactStatisticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        regen_test.RegenTest.setUpClass()
        cls.addClassCleanup(regen_test.RegenTest.doClassCleanups)

    def extract_fixture(self, fixture):
        manifests = fixture.manifest
        return statistics.extract(manifests, sha(manifests), fixture.bundle, fixture.original, sha(fixture.original))

    def new_regen_fixture(self):
        fixture = regen_test.RegenTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        return fixture

    def compare_with_raw_oracle(self, fixture, record):
        expected = raw_histograms(fixture.original, fixture.trace, [1, 14])
        hist = record["latency_histograms"]
        self.assertEqual(hist["global"]["requests"], expected[0])
        self.assertEqual(hist["cohort"]["requests"], expected[1])
        if record["profile"] == "hsf":
            self.assertEqual(hist["global"]["responses"], expected[2])
            self.assertEqual(hist["cohort"]["responses"], expected[3])
        else:
            self.assertIsNone(hist["global"]["responses"])
        for scope in ("global", "cohort"):
            expected_samples = record["observations"][scope]["requests"]["latency_cycles"]["samples"]
            self.assertEqual(sum(count for _, count in hist[scope]["requests"]), expected_samples)

    def test_baseline_histograms_and_pins(self):
        fixture = self.new_regen_fixture()
        fixture.pin()
        record = self.extract_fixture(fixture)
        self.compare_with_raw_oracle(fixture, record)
        with self.assertRaisesRegex(ValueError, "historical result pin"):
            statistics.extract(fixture.manifest, sha(fixture.manifest), fixture.bundle, fixture.original, "0"*64)
        fixture.original.write_bytes(b" " + fixture.original.read_bytes())
        manifest = json.loads(fixture.manifest.read_bytes())
        with self.assertRaisesRegex(ValueError, "differ"):
            statistics.extract(fixture.manifest, sha(fixture.manifest), fixture.bundle, fixture.original,
                               manifest["observations"]["sha256"])

    def test_hsf_histograms_include_responses_and_confirmation(self):
        fixture = self.new_regen_fixture()
        fixture.test_real_hsf_result_rebuilds_with_policy_pin()
        policy = fixture.bundle / "policy.json"
        policy.write_bytes(policy.read_bytes()[:-1])  # That fixture appends one adversarial byte.
        record = self.extract_fixture(fixture)
        self.compare_with_raw_oracle(fixture, record)
        self.assertEqual(sum(count for _, count in record["latency_histograms"]["global"]["confirmations"]), 2)

    def test_censored_run_keeps_denominator_and_has_no_percentiles(self):
        fixture = self.new_regen_fixture()
        scenario = json.loads(fixture.scenario.read_bytes())
        scenario["timing"]["service_cycles"] = 100
        fixture.spec["inputs"]["scenario"]["sha256"] = write(fixture.scenario, scenario)
        fixture.original = fixture.directory / "censored.jsonl"
        fixture.assert_success(subprocess.run(
            [fixture.binary, "stream", "--scenario", fixture.scenario, "--trace", fixture.trace,
             "--trace-sha256", sha(fixture.trace), "--output", fixture.original, "--commit", fixture.wire_commit],
            text=True, capture_output=True, check=False, timeout=15,
        ))
        fixture.pin()
        record = self.extract_fixture(fixture)
        stored = record["observations"]["global"]["requests"]
        self.assertEqual(stored["delivery_per_offer"], {"numerator": 0, "denominator": 2})
        self.assertEqual(stored["censored"]["count"], 2)
        self.assertEqual(stored["latency_cycles"], {"samples": 0, "p50": None, "p95": None, "p99": None})
        self.assertEqual(record["latency_histograms"]["global"]["requests"], [])
        self.compare_with_raw_oracle(fixture, record)


if __name__ == "__main__":
    unittest.main()

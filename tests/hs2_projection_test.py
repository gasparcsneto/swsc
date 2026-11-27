"""Exercise H-S2 projection checks without generating simulation traffic."""

from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks/c07"))
import hs2_projection as projection


class Hs2ProjectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bundle = Path(directory.name)
        profile = projection.inputs.Profile(8, 0, 1, 3, 2)
        self.counts = {(8, 1, 0): {"offered": 3, "warmup_offered": 2, "cohort_offered": 1}}
        self.case = {
            "name": "hs2-load01-seed00", "map": "M0", "routing": "xy",
            "status": "pre_registered_m0_xy", "profile": vars(profile),
            "offers": 3, "warmup_offers": 2, "measurement_offers": 1,
            "window": {"warmup_end": 1000, "offers_end": 11000, "horizon": 21000},
        }
        intact = next(item for item in projection.inputs.maps(profile) if item["id"] == "M0")
        self.baseline = projection.inputs.scenario_for(profile, "uniform", intact)
        self.baseline["routing"] = "xy"
        self.protected = {
            **self.baseline,
            "timing": {**self.baseline["timing"], "ingress_cycles": 1, "service_cycles": 2},
        }
        self.policy = projection.prepare.policy(64)
        for key, payload in (
            ("baseline", self.baseline), ("scenario", self.protected), ("policy", self.policy),
        ):
            self.pin(key, projection.inputs.canonical(payload))
        self.offers = [
            {"id": attempt, "cycle": cycle, "source": source, "destination": destination, "bytes": 32}
            for attempt, (cycle, source, destination) in enumerate(((0, 4, 7), (999, 13, 63), (1000, 1, 35)))
        ]
        self.write_pair()

    def pin(self, key, raw):
        path = self.bundle / f"{key}.json"
        path.write_bytes(raw)
        self.case[key] = {"path": path.name, "sha256": sha256(raw).hexdigest()}

    def verify_case(self):
        return projection.verify_case(self.case, self.bundle, self.counts)

    def write_pair(self, *, mutate=None, wire_count=None):
        raw = projection.inputs.canonical
        baseline = raw({"record": "header", "schema_version": 1})
        protected = raw({"record": "header", "schema_version": 2})
        for offer in self.offers:
            baseline += raw(offer)
            if wire_count is None or offer["id"] < wire_count:
                wire = {
                    **offer, "ingress": offer["source"],
                    "operation": {
                        "object": offer["destination"], "offset": 0, "size": 16,
                        "command": {"type": "write", "value": offer["id"]},
                    },
                    "response_bytes": None,
                }
                if mutate is not None and offer["id"] == 0:
                    mutate(wire)
                protected += raw(wire)
        self.pin("original", baseline)
        self.pin("wire", protected)

    def test_lockstep_receipt_preserves_separate_trace_pins(self):
        receipt = self.verify_case()
        expected = sha256(b"SWSC C07 H-S2 offer projection v1\n"
                          b"[0,0,4,7,32]\n[1,999,13,63,32]\n[2,1000,1,35,32]\n").hexdigest()
        self.assertEqual(receipt["projection"]["sha256"], expected)
        self.assertEqual(receipt["projection"]["offers"], 3)
        self.assertEqual(receipt["projection"]["warmup_offers"], 2)
        self.assertEqual(receipt["projection"]["measurement_offers"], 1)
        self.assertEqual(receipt["trace_sha256"], {
            "baseline_v1": self.case["original"]["sha256"], "hsf_v2": self.case["wire"]["sha256"],
        })
        self.assertNotEqual(receipt["trace_sha256"]["baseline_v1"], receipt["trace_sha256"]["hsf_v2"])

    def test_each_full_trace_pin_is_independent(self):
        for key, label in (("original", "baseline trace"), ("wire", "HSF trace")):
            with self.subTest(key=key):
                self.write_pair()
                self.case[key]["sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, f"{label} SHA-256 mismatch"):
                    self.verify_case()

    def test_repinning_wrong_ingress_operation_or_responses_does_not_help(self):
        for mutate in (
            lambda wire: wire.update(ingress=5),
            lambda wire: wire["operation"]["command"].update(value=31),
            lambda wire: wire.update(response_bytes=32),
            lambda wire: wire.update(replay_of=0),
        ):
            with self.subTest(mutate=mutate):
                self.write_pair(mutate=mutate)
                with self.assertRaisesRegex(ValueError, "wire projection differs at offer 0"):
                    self.verify_case()

    def test_repinning_wrong_scenario_or_policy_does_not_help(self):
        self.policy["hsf"]["rules"][0]["operation"] = "read"
        self.pin("policy", projection.inputs.canonical(self.policy))
        with self.assertRaisesRegex(ValueError, "policy differs from its canonical envelope"):
            self.verify_case()
        self.policy["hsf"]["rules"][0]["operation"] = "write"
        self.pin("policy", projection.inputs.canonical(self.policy))
        self.protected["timing"]["service_cycles"] = 1
        self.pin("scenario", projection.inputs.canonical(self.protected))
        with self.assertRaisesRegex(ValueError, "scenario differs from its canonical envelope"):
            self.verify_case()

    def test_repinning_truncated_or_reordered_traffic_does_not_help(self):
        self.write_pair(wire_count=2)
        with self.assertRaisesRegex(ValueError, "coverage differs at offer 2"):
            self.verify_case()
        self.offers[1]["cycle"] = 1100
        self.write_pair()
        with self.assertRaisesRegex(ValueError, "offers out of order at ID 2"):
            self.verify_case()

    def test_input_manifest_and_frozen_counts_hold_full_pins(self):
        anchor = ROOT / "benchmarks/hsf_cap/records/inputs.json"
        with self.assertRaisesRegex(ValueError, "input manifest SHA-256 mismatch"):
            projection.verify(anchor, "0" * 64, self.bundle, "hs2-load01-seed00")
        actual, anchors = projection.frozen_inputs()
        self.assertEqual(actual[8, 1, 0]["offered"], 6937)
        self.assertEqual(actual[8, 25, 29]["offered"], 175483)
        self.assertEqual(set(anchors), {"hs2-load01-seed00", "hs2-load25-seed29"})

    def test_repinning_a_historical_case_fails_even_with_a_new_manifest_pin(self):
        manifest = self.bundle / "manifest.json"
        raw = projection.inputs.canonical({"schema_version": 1, "cases": [self.case]})
        manifest.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "historical H-S2 control differs from frozen inputs"):
            projection.verify(manifest, sha256(raw).hexdigest(), self.bundle, self.case["name"])

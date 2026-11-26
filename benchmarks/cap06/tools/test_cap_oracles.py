"""Tests of the independent CAP verifier using hand-built records only."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from preregistered_inputs import PROFILES, SplitMix64, canonical, connectivity, maps, offers
from result_oracle import check_artifact, compare, percentiles, read_trace


class GeneratorTests(unittest.TestCase):
    def test_splitmix_known_words_and_rejection(self):
        generator = SplitMix64(0)
        self.assertEqual(
            [generator.next() for _ in range(3)],
            [0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F],
        )
        draws = iter([(1 << 64) - 1, (1 << 64) - 16, 123])
        generator.next = lambda: next(draws)
        self.assertEqual(generator.below(100), 23)

    def test_h_p1_destinations_and_fault_maps_preserve_the_original_denominators(self):
        profile = PROFILES["hp1-seed0"]
        first = next(offers(profile, "uniform"))
        self.assertLess(first["source"] % 16, 8)
        self.assertGreaterEqual(first["destination"] % 16, 8)
        fault_maps = {fault_map["id"]: fault_map for fault_map in maps(profile)}
        dispersed = fault_maps["edge-dispersed-5"]
        concentrated = fault_maps["edge-concentrated-5"]
        self.assertEqual(len(dispersed["failed_edges"]), 24)
        self.assertEqual(len(concentrated["failed_edges"]), 24)
        self.assertEqual(connectivity(profile, dispersed)["reachable_pairs"], 128 * 128)
        self.assertEqual(connectivity(profile, concentrated)["reachable_pairs"], 0)
        self.assertEqual(connectivity(profile, concentrated)["total_pairs"], 128 * 128)

    def test_nearest_rank_boundaries(self):
        self.assertEqual(percentiles([]), {"p50": None, "p95": None, "p99": None})
        self.assertEqual(percentiles([1, 2, 3, 4, 99]), {"p50": 3, "p95": 99, "p99": 99})


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name)
        self.trace = self.path / "trace.jsonl"
        rows = [
            {"id": 0, "cycle": 999, "source": 0, "destination": 1, "bytes": 32},
            {"id": 1, "cycle": 1000, "source": 0, "destination": 1, "bytes": 48},
            {"id": 2, "cycle": 10999, "source": 0, "destination": 1, "bytes": 32},
            {"id": 3, "cycle": 10999, "source": 1, "destination": 0, "bytes": 32},
        ]
        contents = canonical({"record": "header", "schema_version": 1}) + b"".join(map(canonical, rows))
        self.trace.write_bytes(contents)
        self.summary = {
            "rows": 4, "measurement_rows": 3, "original_measurement_rows": 10,
            "status": "technical_prefix_only", "sha256": hashlib.sha256(contents).hexdigest(),
        }
        phases = [
            (999, 0, "ingress", {"type": "offered"}),
            (999, 0, "ingress", {"type": "admitted", "tile": 0}),
            (1000, 1, "ingress", {"type": "offered"}),
            (1000, 1, "ingress", {"type": "admitted", "tile": 0}),
            (1001, 0, "destination", {"type": "delivered", "tile": 1}),
            (10999, 2, "ingress", {"type": "offered"}),
            (10999, 2, "ingress", {"type": "refused", "reason": "no_route"}),
            (10999, 3, "ingress", {"type": "offered"}),
            (10999, 3, "ingress", {"type": "admitted", "tile": 1}),
            (11001, 1, "destination", {"type": "delivered", "tile": 1}),
        ]
        events = [
            {"cycle": cycle, "packet": packet, "phase": phase, "sequence": sequence, "kind": kind}
            for sequence, (cycle, packet, phase, kind) in enumerate(phases)
        ]
        states = [
            {"state": "delivered", "cycle": 1001, "tile": 1},
            {"state": "delivered", "cycle": 11001, "tile": 1},
            {"state": "refused", "cycle": 10999, "reason": "no_route"},
            {"state": "queued", "tile": 1, "port": "injection"},
        ]
        counts = {
            "offered": 4, "admitted": 3, "refused": 1, "pending_admission": 0,
            "delivered": 2, "dropped": 0, "in_flight": 1,
        }
        self.collected = self.path / "collected.json"
        self.collected.write_bytes(canonical({
            "events": events, "packets": states, "counts": counts,
            "last_progress_cycle": 11001, "horizon_cycles": 21000,
        }))
        self.streamed = self.path / "streamed.jsonl"
        self.records = [
            {"record": "header", "schema_version": 1, "trace_sha256": self.summary["sha256"]},
            *({"record": "event", "event": event} for event in events),
            *({"record": "terminal", "packet": index, "state": states[index]} for index in (0, 2, 1, 3)),
            {"record": "footer", "counts": counts, "event_count": len(events), "terminal_count": len(states),
             "last_progress_cycle": 11001, "horizon_cycles": 21000},
        ]
        self.write_records()

    def tearDown(self):
        self.temporary.cleanup()

    def write_records(self):
        self.streamed.write_bytes(b"".join(map(canonical, self.records)))

    def checked(self, path, kind):
        cycles, payloads = read_trace(self.trace, self.summary)
        return check_artifact(path, kind, self.summary, cycles, payloads)

    def test_warmup_and_drain_do_not_change_cohort_definition(self):
        report, _ = self.checked(self.streamed, "stream")
        self.assertEqual(report["cohort"]["offered"], 3)
        self.assertEqual(report["cohort"]["admitted"], 2)
        self.assertEqual(report["cohort_censored"], 1)
        self.assertEqual(report["throughput"]["payload_bytes_per_cycle"], {"numerator": 16, "denominator": 10000})
        self.assertEqual(report["cohort_metrics"]["payload_bytes_per_offer"], {"numerator": 32, "denominator": 3})
        self.assertEqual(report["cohort_metrics"]["latency_cycles"], {"p50": 10001, "p95": 10001, "p99": 10001})
        self.assertEqual(report["status"], "technical_only")

    def test_collected_and_streamed_are_equal_despite_terminal_order(self):
        expected = self.checked(self.collected, "collected")
        actual = self.checked(self.streamed, "stream")
        self.assertEqual(compare(self.collected, "collected", self.streamed, "stream", expected, actual), {})

    def test_duplicate_terminal_is_rejected(self):
        self.records.insert(-1, self.records[-2])
        self.write_records()
        with self.assertRaisesRegex(ValueError, "duplicate terminal"):
            self.checked(self.streamed, "stream")

    def test_comparison_reports_first_changed_observable(self):
        collected = json.loads(self.collected.read_bytes())
        collected["events"][4]["kind"]["tile"] = 9
        collected["packets"][0]["tile"] = 9
        self.collected.write_bytes(canonical(collected))
        expected = self.checked(self.collected, "collected")
        actual = self.checked(self.streamed, "stream")
        differences = compare(self.collected, "collected", self.streamed, "stream", expected, actual)
        self.assertEqual(differences["first_event"]["index"], 4)
        self.assertEqual(differences["first_terminal"]["packet"], 0)


if __name__ == "__main__":
    unittest.main()

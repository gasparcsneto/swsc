import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/evidence_selection.py"


class EvidenceSelectionTests(unittest.TestCase):
    def test_selection_matches_frozen_strata_and_candidate_vectors(self):
        first = subprocess.check_output([sys.executable, CLI])
        self.assertEqual(first, subprocess.check_output([sys.executable, CLI]))
        data = json.loads(first)
        self.assertEqual(data["status"], "retention_proposal")
        self.assertEqual(data["population"], 9600)
        self.assertEqual(data["strata"], 160)
        self.assertEqual(data["selected_raw_results_before_mandatory_additions"], 640)

        keys = ("geometry", "map", "pattern", "load_numerator", "packet_bytes")
        actual = {}
        base = "129a443f5a187552cb1b2405a9fa15253dab8e81"
        for row in data["selection"]:
            axes = tuple(row["condition"][key] for key in keys)
            self.assertNotIn(axes, actual)
            material = "|".join(["SWSC-P2-REGEN-v1", base, *map(str, axes)])
            ranked = sorted(
                (hashlib.sha256(f"{material}|{seed}".encode("ascii")).hexdigest(), seed)
                for seed in range(30)
            )
            self.assertEqual(
                [(pair["sha256"], pair["seed"]) for pair in row["pairs"]], ranked[:2]
            )
            self.assertTrue(all(pair["routing"] == ["xy", "up_down"] for pair in row["pairs"]))
            actual[axes] = [pair["seed"] for pair in row["pairs"]]
        expected = itertools.product(
            (8, 16), ("M0", "M1", "M2", "M3", "M4"), ("uniform", "hotspot"),
            (1, 5, 10, 25), (32, 128),
        )
        self.assertEqual(set(actual), set(expected))
        self.assertEqual(actual[8, "M0", "uniform", 1, 32], [17, 8])
        self.assertEqual(actual[16, "M4", "hotspot", 25, 128], [9, 12])


if __name__ == "__main__":
    unittest.main()

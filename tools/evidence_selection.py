#!/usr/bin/env python3
"""Materialize the proposed SWSC audit selection using only frozen factors."""

from hashlib import sha256
from itertools import product
import json


RULE_BASE = "129a443f5a187552cb1b2405a9fa15253dab8e81"
RULE = "SWSC-P2-REGEN-v1"
GEOMETRIES = (8, 16)
MAPS = ("M0", "M1", "M2", "M3", "M4")
PATTERNS = ("uniform", "hotspot")
LOADS = (1, 5, 10, 25)
PACKET_BYTES = (32, 128)
SEEDS = range(30)
ROUTES = ("xy", "up_down")


def key(axes, seed):
    material = "|".join(map(str, (RULE, RULE_BASE, *axes, seed)))
    return sha256(material.encode("ascii")).digest()


def audit_selection():
    selections = []
    strata = product(GEOMETRIES, MAPS, PATTERNS, LOADS, PACKET_BYTES)
    for n, fault_map, pattern, load, packet_bytes in strata:
        axes = n, fault_map, pattern, load, packet_bytes
        ranked = sorted((key(axes, seed), seed) for seed in SEEDS)
        selections.append(
            {
                "condition": {
                    "geometry": n,
                    "map": fault_map,
                    "pattern": pattern,
                    "load_numerator": load,
                    "load_denominator": 100,
                    "packet_bytes": packet_bytes,
                },
                "pairs": [
                    {"seed": seed, "sha256": digest.hex(), "routing": ROUTES}
                    for digest, seed in ranked[:2]
                ],
            }
        )
    return {
        "schema_version": 1,
        "status": "retention_proposal",
        "rule": RULE,
        "base_revision": RULE_BASE,
        "strata": len(selections),
        "population": len(selections) * len(SEEDS) * len(ROUTES),
        "selected_raw_results_before_mandatory_additions": sum(
            len(pair["routing"]) for row in selections for pair in row["pairs"]
        ),
        "selection": selections,
    }


if __name__ == "__main__":
    print(json.dumps(audit_selection(), sort_keys=True, separators=(",", ":")))

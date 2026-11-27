#!/usr/bin/env python3
"""Materialize deterministic H-P1 fault maps without generating traffic."""

import argparse
from itertools import product
import json
from pathlib import Path
import sys

from freeze import FREEZE_PATH, ROOT, SEEDS, canonical, digest, digest_bytes, inputs, require


ARTIFACT = Path(__file__).with_name("hp1-maps-v1.json")
GENERATOR = "benchmarks/cap06/tools/preregistered_inputs.py"
REFERENCE = "benchmarks/cap06/evidence/capacity-v1.json"
SIDE = 16
LEVELS = (1, 5, 10)
KINDS = ("tile", "edge")
ARMS = ("concentrated", "dispersed")
CARDINALITIES = {"tile": [0, 3, 13, 26], "edge": [0, 5, 24, 48]}
SEED_XOR = {"tile": inputs.MIX_SECOND, "edge": inputs.MIX_FIRST}


def ordered_concentrated(kind, resources):
    if kind == "tile":
        return sorted(resources, key=lambda tile: (abs(tile % SIDE - 7), tile))
    # Use twice the distance from the link midpoint to the x=7.5 boundary.
    return sorted(resources, key=lambda edge: (abs(edge[0] % SIDE + edge[1] % SIDE - 15), edge))


def map_row(seed, run_id, kind, arm, level, fault, profile):
    scenario = inputs.scenario_for(profile, "uniform", fault)
    return {
        "id": run_id,
        "traffic_seed": seed,
        "fault_seed": scenario["traffic"]["fault_seed"],
        "failure_type": kind,
        "arrangement": arm,
        "failure_percent": level,
        "permutation_seed_hex": f"{seed ^ SEED_XOR[kind]:016X}" if arm == "dispersed" else None,
        "failed_tiles": fault["failed_tiles"],
        "failed_edges": fault["failed_edges"],
        "scenario_faults_sha256": digest(scenario["faults"]),
    }


def check_anchor(seed_zero_maps):
    raw = (ROOT / REFERENCE).read_bytes()
    entries = {row["case"]: row["input"] for row in json.loads(raw)["cases"]}
    profile = inputs.PROFILES["hp1-seed0"]
    anchors = {}
    for key in ("hp1-seed0", "hp1-seed0-edge-concentrated"):
        reference = entries[key]
        scenario = inputs.scenario_for(profile, "uniform", seed_zero_maps[reference["map"]])
        expected = reference["scenario_sha256"]
        require(digest(scenario) == expected, f"historical scenario differs for {key}")
        anchors[key] = expected
    return {"source_sha256": digest_bytes(raw), "scenario_sha256": anchors}


def build():
    preregistration = FREEZE_PATH.read_bytes()
    freeze = json.loads(preregistration)
    generator_sha256 = digest_bytes((ROOT / GENERATOR).read_bytes())
    require(generator_sha256 == freeze["source_pins_sha256"][GENERATOR], "map generator pin differs")
    hp1 = freeze["h_p1"]
    require(hp1["matched_fault_cardinalities"] == CARDINALITIES, "H-P1 cardinality pin differs")
    universe = {"tile": list(range(SIDE * SIDE)), "edge": inputs.edges(SIDE)}
    edges = universe["edge"]
    require(len(universe["tile"]) == 256 and len(edges) == len(set(edges)) == 480 and all(
        0 <= a < b < SIDE * SIDE and abs(a % SIDE - b % SIDE) + abs(a // SIDE - b // SIDE) == 1
        for a, b in edges
    ),
            "H-P1 physical universe differs")
    concentrated = {kind: ordered_concentrated(kind, universe[kind]) for kind in KINDS}
    controls, positive, anchor = [], [], None
    for seed in SEEDS:
        profile = inputs.Profile(SIDE, seed, 5, 0, 0, h_p1=True)
        declarations = inputs.maps(profile)
        maps = {item["id"]: item for item in declarations}
        require(len(maps) == len(declarations) == 13, "H-P1 map coverage differs")
        empty = maps["control-0"]
        require(not empty["failed_tiles"] and not empty["failed_edges"], "zero control has faults")
        controls.append(map_row(seed, f"hp1-control-0-s{seed:02d}", None, "common", 0, empty, profile))
        for kind, arm in product(KINDS, ARMS):
            order = (concentrated[kind] if arm == "concentrated"
                     else inputs.shuffled(universe[kind], seed ^ SEED_XOR[kind]))
            previous = set()
            for level, cardinality in zip(LEVELS, CARDINALITIES[kind][1:], strict=True):
                fault = maps[f"{kind}-{arm}-{level}"]
                require(cardinality == (len(universe[kind]) * level + 50) // 100,
                        "half-up cardinality differs")
                if kind == "tile":
                    require(not fault["failed_edges"], "tile map also contains faulty edges")
                    selected = fault["failed_tiles"]
                else:
                    require(not fault["failed_tiles"], "edge map also contains faulty tiles")
                    selected = [tuple(edge) for edge in fault["failed_edges"]]
                require(selected == sorted(set(order[:cardinality])) and previous < set(selected),
                        "map differs from the ordered prefix or nesting rule")
                previous = set(selected)
                run_id = f"hp1-{kind}-l{level:02d}-{arm}-s{seed:02d}"
                positive.append(map_row(seed, run_id, kind, arm, level, fault, profile))
        if seed == 0:
            anchor = check_anchor(maps)

    ids = sorted(row["id"] for row in positive)
    require(len(ids) == len(set(ids)) == hp1["runs"] == 360 and digest(ids) == hp1["run_ids_sha256"],
            "positive map IDs differ from logical preregistration")
    require([row["id"] for row in controls] == hp1["control_run_ids"] and
            len(controls) == 30 and len({row["scenario_faults_sha256"] for row in controls}) == 1,
            "common controls differ from logical preregistration")
    return {
        "schema_version": 1,
        "scope": "h_p1_materialized_fault_maps",
        "logical_preregistration_sha256": digest_bytes(preregistration),
        "map_generator_sha256": generator_sha256,
        "geometry": {"width": SIDE, "height": SIDE},
        "physical_resource_counts": {kind: len(values) for kind, values in universe.items()},
        "historical_anchors": anchor,
        "runs": sorted(controls + positive, key=lambda row: row["id"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed materialization")
    args = parser.parse_args()
    try:
        payload = canonical(build())
        if args.check:
            require(ARTIFACT.read_bytes() == payload, "materialized H-P1 fault maps differ")
        else:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"H-P1 maps: {error}\n")


if __name__ == "__main__":
    main()

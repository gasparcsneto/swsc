#!/usr/bin/env python3
"""Derive C07 scenario pins from measured wire digests and frozen cases."""

import argparse
from functools import lru_cache
from itertools import chain, product
import json
from pathlib import Path
import re
import sys

import freeze
from freeze import ROOT, digest, digest_bytes, inputs, require

sys.path.insert(0, str(ROOT))
from benchmarks.hsf_cap.prepare import policy
from verification.cases import gathered


BASE = "787740ebe6dd2b03b870bc03944b0ae4eafd9740"
HERE = Path(__file__).parent
TRACE_PINS = HERE / "trace-pins-v1.tsv"
CATALOG = HERE / "input-pins-v1.json"
HSF_CONTROLS = HERE / "hs2-projection-controls.json"
H_P1 = HERE / "hp1-maps-v1.json"
CAP06 = ROOT / "benchmarks/cap06/evidence/capacity-v1.json"
DIRECTED = ROOT / freeze.DIRECTED
FULL_INPUTS = ROOT / "verification/records/frozen-full-inputs.json"
TRACE_EXAMPLE = ROOT / "examples/c07_trace_pins.rs"
SHA = re.compile(r"[0-9a-f]{64}")
INPUT_ROOTS = (freeze.FREEZE_PATH, H_P1, HSF_CONTROLS, CAP06, DIRECTED, FULL_INPUTS, TRACE_EXAMPLE)


def group(side, pattern, load, size, seed, family="mesh"):
    return f"{family}-n{side:02d}-{pattern}-l{load:02d}-b{size:03d}-s{seed:02d}"


def read_trace_pins(counts):
    expected = {
        group(side, pattern, load, size, seed): counts[side, load, seed]
        for side, pattern, load, size, seed in product(
            freeze.SIDES, freeze.PATTERNS, freeze.LOADS, freeze.SIZES, freeze.SEEDS,
        )
    }
    expected.update({
        group(8, "uniform", load, 32, seed, "hs2"): counts[8, load, seed]
        for load, seed in product(freeze.LOADS, freeze.SEEDS)
    })
    pins = {}
    for row in TRACE_PINS.read_text(encoding="ascii").splitlines():
        ident, offered, warmup, size, digest_value, projection = row.split("\t")
        require(ident not in pins and SHA.fullmatch(digest_value), "duplicate or malformed trace pin")
        offered, warmup, size = map(int, (offered, warmup, size))
        require(0 <= warmup <= offered and size > offered, "invalid trace size or counts")
        if ident in expected:
            counts_expected = expected[ident]
            require((offered, warmup) == (counts_expected["offered"], counts_expected["warmup_offered"]),
                    f"trace counts differ for {ident}")
        if ident.startswith("hs2-"):
            require(SHA.fullmatch(projection), "missing protected projection pin")
        else:
            require(projection == "-", "projection pin outside protected trace")
        pins[ident] = {
            "offered": offered,
            "warmup_offered": warmup,
            "cohort_offered": offered - warmup,
            "trace_bytes": size,
            "trace_sha256": digest_value,
        }
        if projection != "-":
            pins[ident]["projection_sha256"] = projection
    hp1 = {group(16, "uniform", 5, 32, seed, "hp1") for seed in freeze.SEEDS}
    require(set(pins) == set(expected) | hp1 and len(pins) == 1_110, "trace group set differs")
    return pins


@lru_cache(maxsize=None)
def faults(side, map_name):
    profile = inputs.Profile(side, 0, 1, 0, 0)
    return next(item for item in inputs.maps(profile) if item["id"] == map_name)


def scenario_pin(profile, trace, scenario, policy_sha256=None):
    raw = inputs.canonical(scenario)
    result = {
        "trace_group": trace,
        "traffic_seed": profile.seed,
        "fault_seed": scenario["traffic"]["fault_seed"],
        "scenario_sha256": digest_bytes(raw),
        "scenario_bytes": len(raw),
    }
    if policy_sha256 is not None:
        result["policy_sha256"] = policy_sha256
    return result, raw


def new_scenario(side, pattern, load, size, seed, fault_map, route, trace, pins):
    block = pins[trace]
    profile = inputs.Profile(side, seed, load, block["offered"], block["warmup_offered"], packet_bytes=size)
    scenario = inputs.scenario_for(profile, pattern, fault_map)
    scenario["routing"] = route
    return profile, scenario


def route_rows(pins, selection):
    configurations = (
        ("primary", freeze.SIDES, freeze.MAPS, freeze.SIZES),
        ("sensitivity", (8,), ("M0", "M3"), (32,)),
    )
    for family, sides, maps, sizes in configurations:
        for side, map_name, pattern, load, size, route, seed in product(
            sides, maps, freeze.PATTERNS, freeze.LOADS, sizes, freeze.ROUTES, freeze.SEEDS,
        ):
            name = f"{family}-n{side:02d}-{map_name}-{pattern}-l{load:02d}-b{size:03d}-{route}-s{seed:02d}"
            if selection is not None and name != selection:
                continue
            trace = group(side, pattern, load, size, seed)
            profile, scenario = new_scenario(side, pattern, load, size, seed, faults(side, map_name), route,
                                             trace, pins)
            if family == "sensitivity":
                scenario["queues"].update(injection=2, directional=2, reception=2)
                for link in scenario["links"]:
                    link["latency_cycles"] = 1
            yield family, name, scenario_pin(profile, trace, scenario)


def hp1_rows(pins, selection):
    document = json.loads(H_P1.read_bytes())
    require(document["logical_preregistration_sha256"] == digest_bytes(freeze.FREEZE_PATH.read_bytes()),
            "H-P1 catalogue differs from the frozen scope")
    for item in document["runs"]:
        name, seed = item["id"], item["traffic_seed"]
        if selection is not None and name != selection:
            continue
        trace = group(16, "uniform", 5, 32, seed, "hp1")
        block = pins[trace]
        profile = inputs.Profile(16, seed, 5, block["offered"], block["warmup_offered"], h_p1=True)
        scenario = inputs.scenario_for(profile, "uniform", item)
        require(digest(scenario["faults"]) == item["scenario_faults_sha256"], f"H-P1 map differs for {name}")
        yield "h_p1", name, scenario_pin(profile, trace, scenario)


def hs2_rows(pins, policy_sha256, selection):
    for load, seed in product(freeze.LOADS, freeze.SEEDS):
        trace = group(8, "uniform", load, 32, seed, "hs2")
        name = f"hs2-n08-M0-uniform-l{load:02d}-b032-hsf-s{seed:02d}"
        if selection is not None and name != selection:
            continue
        profile, scenario = new_scenario(8, "uniform", load, 32, seed, faults(8, "M0"), "xy", trace, pins)
        scenario["timing"].update(ingress_cycles=1, service_cycles=2)
        yield "h_s2", name, scenario_pin(profile, trace, scenario, policy_sha256)


def directed_pins():
    records = {entry["case"]: entry["input"] for entry in json.loads(DIRECTED.read_bytes())["cases"]}
    fixtures = list(gathered())
    pins = {name: digest(case) for name, case in fixtures}
    require(len(fixtures) == len(pins) == 177 and pins == records, "historical directed inputs differ")
    return pins


def validate_anchors(index, traces):
    for item in json.loads(FULL_INPUTS.read_bytes())["cases"]:
        map_name, route, _, _ = item["name"].split("-")
        load, seed = item["load_numerator"], item["seed"]
        name = f"primary-n08-{map_name}-uniform-l{load:02d}-b032-{route}-s{seed:02d}"
        require(index[name]["scenario_sha256"] == item["scenario_sha256"]
                and traces[index[name]["trace_group"]]["trace_sha256"] == item["trace_sha256"],
                f"historical 2.5 input differs for {name}")
    for item in json.loads(HSF_CONTROLS.read_bytes())["controls"]:
        profile = item["profile"]
        load, seed = profile["load"], profile["seed"]
        baseline = index[f"primary-n08-M0-uniform-l{load:02d}-b032-xy-s{seed:02d}"]
        protected = index[f"hs2-n08-M0-uniform-l{load:02d}-b032-hsf-s{seed:02d}"]
        wire_v1, wire_v2 = traces[baseline["trace_group"]], traces[protected["trace_group"]]
        require(baseline["scenario_sha256"] == item["scenario_sha256"]["baseline"]
                and protected["scenario_sha256"] == item["scenario_sha256"]["hsf"]
                and protected["policy_sha256"] == item["policy_sha256"]
                and wire_v1["trace_sha256"] == item["trace_sha256"]["baseline_v1"]
                and wire_v2["trace_sha256"] == item["trace_sha256"]["hsf_v2"]
                and wire_v2["projection_sha256"] == item["projection"]["sha256"],
                "historical H-S2 input differs")
    historical_hp1 = {record["case"]: record["input"] for record in json.loads(CAP06.read_bytes())["cases"]}
    for arm, serial in (("dispersed", "hp1-seed0"), ("concentrated", "hp1-seed0-edge-concentrated")):
        row = index[f"hp1-edge-l05-{arm}-s00"]
        known = historical_hp1[serial]
        require(row["scenario_sha256"] == known["scenario_sha256"]
                and traces[row["trace_group"]]["trace_sha256"] == known["trace_sha256"],
                "historical H-P1 input differs")


def build(selection):
    freeze_spec = json.loads(freeze.FREEZE_PATH.read_bytes())
    traces = read_trace_pins(freeze.count_table())
    policy_raw = inputs.canonical(policy(64))
    policy_sha256 = digest_bytes(policy_raw)
    families = {"primary": {}, "sensitivity": {}, "h_p1": {}, "h_s2": {}}
    for family, name, (row, raw) in chain(
        route_rows(traces, selection), hp1_rows(traces, selection), hs2_rows(traces, policy_sha256, selection),
    ):
        require(name not in families[family], f"duplicate scenario {name}")
        if selection == name:
            return raw, None
        families[family][name] = row
    require(selection is None, "unknown scenario")
    for family in ("primary", "sensitivity", "h_p1"):
        ids = set(families[family])
        frozen = freeze_spec[family]
        if family == "h_p1":
            ids -= set(frozen["control_run_ids"])
            require(len(families[family]) == frozen["total_runs"], "H-P1 control coverage differs")
        require(len(ids) == frozen["runs"] and digest(sorted(ids)) == frozen["run_ids_sha256"],
                f"logical scope differs for {family}")
    h_s2 = {item for pair in freeze.hs2_pairs() for item in pair["hsf_runs"]}
    require(set(families["h_s2"]) == h_s2, "H-S2 scope differs")
    index = {name: row for family in families.values() for name, row in family.items()}
    validate_anchors(index, traces)
    directed = directed_pins()
    root = {
        "schema_version": 1,
        "scope": "c07_materialized_input_digests",
        "source_base": BASE,
        "source_sha256": {str(path.relative_to(ROOT)): digest_bytes(path.read_bytes()) for path in INPUT_ROOTS},
        "trace_index": {"groups": len(traces), "sha256": digest_bytes(TRACE_PINS.read_bytes())},
        "hsf_policy_sha256": policy_sha256,
        "scenario_families": {name: {"count": len(rows), "sha256": digest(rows)}
                              for name, rows in families.items()},
        "directed_fixtures": {"count": len(directed), "sha256": digest(directed)},
        "selected_execution_binary_sha256": None,
        "c07_execution_ready": False,
    }
    return inputs.canonical(root), inputs.canonical({
        "schema_version": 1, "runs": index, "trace_groups": traces, "directed_fixtures": directed,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group()
    command.add_argument("--check", action="store_true", help="compare the committed input root")
    command.add_argument("--scenario", help="emit a single canonical scenario by ID")
    command.add_argument("--directed", help="emit a historical directed fixture by ID")
    command.add_argument("--hsf-policy", action="store_true", help="emit the common H-S2 policy")
    parser.add_argument("--index-out", type=Path, help="write the full input pin index to a new file")
    args = parser.parse_args()
    try:
        if args.directed is not None:
            require(args.index_out is None, "fixture cannot be combined with index output")
            pins = directed_pins()
            require(args.directed in pins, "unknown directed fixture")
            raw = inputs.canonical(dict(gathered())[args.directed])
            require(digest_bytes(raw) == pins[args.directed], "historical directed fixture differs")
            sys.stdout.buffer.write(raw)
            return
        if args.hsf_policy:
            require(args.index_out is None, "policy cannot be combined with index output")
            sys.stdout.buffer.write(inputs.canonical(policy(64)))
            return
        raw, index = build(args.scenario)
        if args.check:
            require(CATALOG.read_bytes() == raw, "committed input pins differ")
        if args.index_out is not None:
            require(index is not None, "single scenario cannot be combined with index output")
            with args.index_out.open("xb") as destination:
                destination.write(index)
        if not args.check:
            sys.stdout.buffer.write(raw)
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.exit(1, f"C07 input pins: {error}\n")


if __name__ == "__main__":
    main()

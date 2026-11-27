#!/usr/bin/env python3
"""Reproduce the logical C07 inventory without invoking the simulator."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks/cap06/tools"))
sys.path.insert(0, str(ROOT / "tools"))
import preregistered_inputs as inputs
from campaign import canonical
from scientific_statistics import BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED, SEEDS


BASE = "43313495ccdbd15b76a4f4db5381b7ef0980229b"
COUNTS = "benchmarks/preflight/counts.json"
DIRECTED = "verification/records/directed-index.json"
INPUT_PINS = (
    "Cargo.toml", "Cargo.lock", "rust-toolchain.toml",
    "docs/phase1/PROTOCOL.md", "docs/phase1/PHASE2_GATE.md",
    "docs/phase1/EVENTS.md", "docs/phase1/HSF.md", "docs/phase1/DEPENDENCIES.md",
    "docs/phase2/RESUME.md", "docs/phase2/SCIENTIFIC-STATISTICS.md",
    COUNTS, "examples/preregistered_counts.rs", DIRECTED,
    "verification/records/frozen-full-inputs.json", "verification/cases.py",
    "verification/full_traces.py",
    "benchmarks/cap06/tools/preregistered_inputs.py", "benchmarks/hsf_cap/prepare.py",
    "benchmarks/hsf_cap/records/inputs.json",
    "tools/campaign.py", "tools/regen.py", "tools/regen_observations.py",
    "tools/scientific_statistics.py",
)
SIDES = (8, 16)
MAPS = ("M0", "M1", "M2", "M3", "M4")
PATTERNS = ("uniform", "hotspot")
LOADS = (1, 5, 10, 25)
SIZES = (32, 128)
ROUTES = ("xy", "up_down")
CLAUSES = ("H-N1", "H-N2", "H-N3", "H-M1", "H-S1", "H-S2", "H-P1")
FREEZE_PATH = Path(__file__).with_name("freeze-v1.json")

REQUESTS = ("cohort", "requests")
DELIVERY = ("delivery-per-offer", REQUESTS + ("delivery_per_offer",))
PER_ADMISSION = ("delivery-per-admission", REQUESTS + ("delivery_per_admission",))
THROUGHPUT = (
    ("requests-per-cycle", ("throughput", "requests_per_cycle")),
    ("payload-bytes-per-cycle", ("throughput", "request_payload_bytes_per_cycle")),
)
PERCENTILES = tuple(
    (p, REQUESTS + ("latency_cycles", p)) for p in ("p50", "p95", "p99")
)
MEASURES = (DELIVERY, PER_ADMISSION, *THROUGHPUT, *PERCENTILES)
HP1_MEASURES = (
    ("connected-original-pairs", ("physical_connectivity", "connected_compute_memory_per_original_pair")),
    ("payload-bytes-per-offer", REQUESTS + ("delivered_payload_bytes_per_offer",)),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest_bytes(data):
    return sha256(data).hexdigest()


def digest(value):
    return digest_bytes(canonical(value))


def count_table():
    document = json.loads((ROOT / COUNTS).read_bytes())
    require(document["denominator"] == 100 and document["windows"] == {
        "warmup": [0, 1000], "cohort": [1000, 11000], "drain": [11000, 21000],
    }, "unexpected preflight units or windows")
    counts = {}
    for entry in document["regimes"]:
        key = (entry["n"], entry["load_numerator"], entry["seed"])
        actual = entry["actual"]
        require(key not in counts and entry["multiplicity"] == 40, "unexpected offer regime")
        require(actual["drain_offered"] == 0 and
                actual["warmup_offered"] + actual["cohort_offered"] == actual["offered"],
                "inconsistent counts")
        counts[key] = actual
    require(set(counts) == set(product(SIDES, LOADS, SEEDS)), "offer regime coverage differs")
    return counts


def fault_pins():
    pins = {}
    for side in SIDES:
        profile = inputs.Profile(side, 0, 1, 0, 0)
        for fault in inputs.maps(profile):
            scenario = inputs.scenario_for(profile, "uniform", fault)
            pins[side, fault["id"]] = digest(scenario["faults"])
    require(set(pins) == set(product(SIDES, MAPS)), "map coverage differs")
    return pins


def route_condition(side, pattern, load, size):
    return {
        "width": side, "height": side, "pattern": pattern,
        "load_numerator": load, "load_denominator": 100, "packet_bytes": size,
    }


def runs_for(stem, arm):
    return [f"{stem}-{arm}-s{seed:02d}" for seed in SEEDS]


def analysis(stem, condition, arms, routes, measures, primary):
    negative, positive = arms
    left, right = routes
    return {
        "schema_version": 1,
        "runs": negative + positive,
        "contrasts": [{
            "id": f"{stem}-{label}",
            "stratum": condition,
            "negative": negative,
            "positive": positive,
            "negative_route": left,
            "positive_route": right,
            "metric": list(path),
            "primary": label in primary,
        } for label, path in measures],
    }


def route_plans(family, strata, pins):
    for side, map_name, pattern, load, size in strata:
        stem = f"{family}-n{side:02d}-{map_name}-{pattern}-l{load:02d}-b{size:03d}"
        condition = route_condition(side, pattern, load, size)
        condition.update(profile="baseline", faults_sha256=pins[side, map_name])
        primary = (DELIVERY[0],) if (family, side, map_name, pattern, load, size) == (
            "primary", 8, "M3", "uniform", 1, 32,
        ) else ()
        yield stem, analysis(stem, condition, tuple(runs_for(stem, arm) for arm in ROUTES),
                             ROUTES, MEASURES, primary), (side, load)


def hp1_plans():
    condition = dict(route_condition(16, "uniform", 5, 32), profile="baseline")
    for failure_type, level in product(("tile", "edge"), (1, 5, 10)):
        stem = f"hp1-{failure_type}-l{level:02d}"
        primary = tuple(label for label, _ in HP1_MEASURES) if (failure_type, level) == ("edge", 5) else ()
        arms = tuple(runs_for(stem, arm) for arm in ("concentrated", "dispersed"))
        yield stem, analysis(stem, condition, arms, ("up_down", "up_down"), HP1_MEASURES, primary)


def hs2_pairs():
    for load in LOADS:
        baseline = f"primary-n08-M0-uniform-l{load:02d}-b032"
        protected = f"hs2-n08-M0-uniform-l{load:02d}-b032"
        yield {
            "load_numerator": load,
            "baseline_runs": runs_for(baseline, "xy"),
            "hsf_runs": runs_for(protected, "hsf"),
        }


def summarize_plans(plans):
    rows = []
    seen = set()
    for name, plan in plans.items():
        runs = plan["runs"]
        require(len(runs) == 60 and len(set(runs)) == 60 and seen.isdisjoint(runs),
                "analysis plans repeat a run or omit a seed")
        seen.update(runs)
        rows.append({
            "id": name,
            "sha256": digest(plan),
            "runs": len(runs),
            "contrasts": len(plan["contrasts"]),
        })
    return {
        "runs": len(seen),
        "contrasts": sum(row["contrasts"] for row in rows),
        "run_ids_sha256": digest(sorted(seen)),
        "subplans": rows,
    }


def route_inventory(records, counts):
    plans, rows = {}, []
    for name, plan, (side, load) in records:
        plans[name] = plan
        for route, seed in product(ROUTES, SEEDS):
            rows.append({
                "id": f"{name}-{route}-s{seed:02d}",
                "traffic_seed": seed,
                **counts[side, load, seed],
            })
    summary = summarize_plans(plans)
    summary.update(offer_index_sha256=digest(rows))
    summary["offer_counts"] = {name: sum(row[name] for row in rows)
                               for name in ("offered", "warmup_offered", "cohort_offered", "drain_offered")}
    return summary, plans


def build():
    counts, pins = count_table(), fault_pins()
    primary, primary_plans = route_inventory(
        route_plans("primary", product(SIDES, MAPS, PATTERNS, LOADS, SIZES), pins), counts,
    )
    observed = (primary["runs"], len(primary["subplans"]), primary["offer_counts"]["offered"])
    require(observed == (9_600, 160, 1_732_052_880), "main campaign scope differs")
    sensitivity, sensitivity_plans = route_inventory(
        route_plans("sensitivity", product((8,), ("M0", "M3"), PATTERNS, LOADS, (32,)), pins), counts,
    )
    require(sensitivity["runs"] == 960, "sensitivity scope differs")
    hp1_analysis = dict(hp1_plans())
    hp1 = summarize_plans(hp1_analysis)
    hp1_controls = runs_for("hp1", "control-0")
    hp1.update(
        control_run_ids=hp1_controls,
        total_runs=hp1["runs"] + len(hp1_controls),
        matched_fault_cardinalities={"tile": [0, 3, 13, 26], "edge": [0, 5, 24, 48]},
    )
    hs2 = list(hs2_pairs())
    baseline_ids = {run for plan in primary_plans.values() for run in plan["runs"]}
    require({run for pair in hs2 for run in pair["baseline_runs"]} <= baseline_ids,
            "HSF pair has no planned baseline")
    protected_ids = [run for pair in hs2 for run in pair["hsf_runs"]]
    require(len(protected_ids) == len(set(protected_ids)) == 120 and
            baseline_ids.isdisjoint(protected_ids), "HSF pair coverage differs")
    directed = json.loads((ROOT / DIRECTED).read_bytes())
    return {
        "schema_version": 1,
        "source_commit": BASE,
        "scope": "logical_c07_preregistration",
        "c07_execution_ready": False,
        "source_pins_sha256": {
            path: digest_bytes((ROOT / path).read_bytes()) for path in INPUT_PINS
        },
        "seed_order": list(SEEDS),
        "hypotheses": list(CLAUSES),
        "windows": {"warmup": [0, 1000], "cohort": [1000, 11000], "drain": [11000, 21000]},
        "bootstrap": {
            "method": "paired_seed_percentile_exact_rational",
            "generator": "splitmix64_rejection_upper_tail",
            "initial_state_hex": f"{BOOTSTRAP_SEED:016X}",
            "replicates": BOOTSTRAP_REPLICATES,
            "nearest_ranks_one_based": [250, 9750],
        },
        "primary": primary,
        "sensitivity": sensitivity,
        "h_p1": hp1,
        "h_s2": {
            "pairs_sha256": digest(hs2),
            "new_hsf_runs": len(protected_ids),
            "baseline_runs_already_in_primary": len(protected_ids),
            "loads": list(LOADS),
            "contrast_metrics": [list(path) for _, path in (*THROUGHPUT, *PERCENTILES)],
            "h_sf_ingress_destination_delays": [1, 2],
            "paired_wire_projection_required_before_aggregation": True,
        },
        "directed": {"historical_case_entries": len(directed["cases"])},
        "materialized_campaign_input_manifest": None,
        "selected_execution_binary_sha256": None,
    }, {**primary_plans, **sensitivity_plans, **hp1_analysis}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed inventory")
    parser.add_argument("--analysis-out", type=Path, help="write all statistics subplans to a new directory")
    args = parser.parse_args()
    try:
        inventory, plans = build()
        payload = canonical(inventory)
        if args.check:
            require(FREEZE_PATH.read_bytes() == payload, "logical C07 inventory differs")
        if args.analysis_out is not None:
            args.analysis_out.mkdir()
            for name, plan in plans.items():
                with (args.analysis_out / f"{name}.json").open("xb") as output:
                    output.write(canonical(plan))
        if not args.check:
            sys.stdout.buffer.write(payload)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"C07: {error}\n")


if __name__ == "__main__":
    main()

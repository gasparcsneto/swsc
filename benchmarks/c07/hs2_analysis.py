#!/usr/bin/env python3
"""Pair qualified H-S2 observations without replacing either trace pin."""

import argparse
from fractions import Fraction
from pathlib import Path
import sys

from hs2_projection import FREEZE_PATH, FREEZE_SHA256, LOADS, ROOT, SEEDS, pinned_raw, require, verify
import evidence_index
import regen
import regen_observations
import scientific_statistics as stats


HISTORICAL_RESULTS = ROOT / "benchmarks/hsf_cap/records/results.json"
HISTORICAL_RESULTS_SHA256 = "ed1d89e25e262e1a19e888b8b18afb83b8098fce0ef5cea1d2f972cf4c0522c7"
PROJECTION_CONTROL_SHA256 = "d0238d3df968f933caaa71709f684d07a3efe7835c51d19c12dc2df21480ee80"
EXTRA_PINS = {
    "tools/hsf_result.py": "72c5e56e83348aa59189d4e38b10005dcd27ba49f2193308663e6fab9cf54dfc",
    "tools/evidence_index.py": "20d3075dd2d813e977438fa1c821e0d8462f0e69611c7d24a8dc0873346ebbb8",
    "benchmarks/c07/hs2_projection.py": "94b481c94d5a4c29caedcec16e444acacc9e786e611c9d46de7080b3acda7d0d",
}
SCOPES = ("historical_controls", "campaign")
ARMS = ("baseline", "hsf")
METRICS = {
    "requests_per_cycle": ("throughput", "requests_per_cycle"),
    "request_payload_bytes_per_cycle": ("throughput", "request_payload_bytes_per_cycle"),
    **{p: ("cohort", "requests", "latency_cycles", p) for p in ("p50", "p95", "p99")},
}
MEASUREMENT = (1000, 11000)
HORIZON = 21000
HEADER_BYTES = 16


def version_one(document, fields, label):
    regen.shape(document, {"schema_version", *fields}, label)
    require(type(document["schema_version"]) is int and document["schema_version"] == 1,
            f"unsupported {label} schema")


def reference(root, entry, label):
    regen.shape(entry, {"path", "sha256"}, label)
    require(regen.hex_value(entry["sha256"]), f"invalid {label} SHA-256")
    return regen.child(root, entry["path"]), entry["sha256"]


def check_tools():
    freeze = regen.json_object(pinned_raw(FREEZE_PATH, FREEZE_SHA256, "C07 freeze"))
    old = freeze["source_pins_sha256"]
    for tool in ("tools/scientific_statistics.py", "tools/regen_observations.py", "tools/campaign.py"):
        regen.match_file(ROOT / tool, old[tool], tool)
    for tool, expected in EXTRA_PINS.items():
        regen.match_file(ROOT / tool, expected, tool)
    pairs = [{
        "load_numerator": load,
        "baseline_runs": [logical_ids(load, seed)["baseline"] for seed in SEEDS],
        "hsf_runs": [logical_ids(load, seed)["hsf"] for seed in SEEDS],
    } for load in LOADS]
    require(regen.hash_bytes(regen.canonical(pairs)) == freeze["h_s2"]["pairs_sha256"]
            and [list(path) for path in METRICS.values()] == freeze["h_s2"]["contrast_metrics"],
            "H-S2 logical arms or metrics differ from the C07 freeze")
    return freeze


def history():
    raw = pinned_raw(HISTORICAL_RESULTS, HISTORICAL_RESULTS_SHA256, "historical H-S2 results")
    historical = regen.json_object(raw)
    cases = {row["input"]["name"]: row for row in historical["cases"]
             if row["input"]["status"] == "pre_registered_m0_xy"}
    return historical["executed_commit"], cases


def logical_ids(load, seed):
    stratum = f"n08-M0-uniform-l{load:02d}-b032"
    return {
        "baseline": f"primary-{stratum}-xy-s{seed:02d}",
        "hsf": f"hs2-{stratum}-hsf-s{seed:02d}",
    }


def check_identity(plan, run_id, arm, proof):
    require(run_id in plan, f"missing H-S2 execution-plan arm: {run_id}")
    identity = plan[run_id]
    seed = proof["profile"]["seed"]
    hsf = arm == "hsf"
    expected = {
        "profile": arm,
        "scenario_sha256": proof["scenario_sha256"][arm],
        "trace_sha256": proof["trace_sha256"]["hsf_v2" if hsf else "baseline_v1"],
        "policy_sha256": proof["policy_sha256"] if hsf else None,
        "traffic_seed": seed, "fault_seed": seed,
        "offered": proof["projection"]["offers"],
    }
    require(all(identity[key] == value for key, value in expected.items()),
            f"H-S2 proof differs from execution-plan arm: {run_id}")
    return identity


def read_pair(binding, metadata_root, bundle, scope):
    regen.shape(binding, {"case", "inputs", "projection"}, "H-S2 pair binding")
    name = binding["case"]
    require(isinstance(name, str), "invalid H-S2 case name")
    input_path, input_sha = reference(metadata_root, binding["inputs"], "H-S2 inputs")
    proof_path, proof_sha = reference(metadata_root, binding["projection"], "H-S2 projection")
    expected = regen.json_object(pinned_raw(proof_path, proof_sha, "H-S2 projection"))
    if scope == "historical_controls":
        require(proof_sha == PROJECTION_CONTROL_SHA256, "historical projection control pin differs")
        expected = next((row for row in expected["controls"] if row["name"] == name), None)
        require(expected is not None, "missing historical H-S2 projection")
    proof = verify(input_path, input_sha, bundle, name)
    require(regen.canonical(proof) == regen.canonical(expected), "H-S2 proof differs from recomputed inputs")
    manifest = regen.json_object(pinned_raw(input_path, input_sha, "H-S2 inputs"))
    case = next(row for row in manifest["cases"] if row["name"] == name)
    return proof, proof_sha, case


def raw_result(receipt, artifacts):
    matches = [entry for entry in receipt["artifacts"] if entry["kind"] == "raw"]
    require(len(matches) == 1, "H-S2 analysis requires a materialized original raw result")
    return regen.child(artifacts, matches[0]["path"])


def observe_arm(receipt, identity, case, arm, bundle, artifacts):
    hsf = arm == "hsf"
    result = raw_result(receipt, artifacts)
    trace = regen.child(bundle, case["wire" if hsf else "original"]["path"])
    header = {
        "schema_version": 2 if hsf else 1,
        "commit": identity["simulator_commit"],
        "scenario_sha256": identity["scenario_sha256"],
        "trace_sha256": identity["trace_sha256"],
    }
    if hsf:
        header["policy_sha256"] = identity["policy_sha256"]
    with regen.regular(result), regen.regular(trace):
        observed = regen_observations.observe(
            result, trace, header, HORIZON, identity["offered"], [] if hsf else None,
            measurement=MEASUREMENT, header_bytes=HEADER_BYTES,
        )
    require(observed["sha256"] == receipt["original"]["sha256"]
            and observed["bytes"] == receipt["original"]["bytes"], "H-S2 observed result pin changed")
    require(observed["cohort"]["requests"]["counts"]["offered"] == case["measurement_offers"],
            "H-S2 observed cohort size differs from the projected offers")
    return observed


def verify_historical_metrics(observation, expected):
    measurement, cohort = expected["measurement"], expected["cohort"]
    values = {"requests_per_cycle": Fraction(measurement["deliveries"], measurement["cycles"]),
              "request_payload_bytes_per_cycle": Fraction(measurement["served_payload_bytes"], measurement["cycles"]),
              **cohort["latency_cycles"]}
    require(all(stats.metric({"observations": observation}, path) == values[key]
                for key, path in METRICS.items()), "historical H-S2 observations disagree with published metrics")
    requests = observation["cohort"]["requests"]
    require(requests["counts"]["delivered"] == cohort["delivered"]
            and requests["censored"]["count"] == cohort["censored"],
            "historical H-S2 cohort disagrees with published result")


def analyze_condition(load, available, scope):
    metrics = {}
    for metric, path in METRICS.items():
        rows, differences = [], []
        for seed in SEEDS:
            ids = logical_ids(load, seed)
            values = [stats.metric({"observations": available[ids[arm]]}, path) if ids[arm] in available else None
                      for arm in ARMS]
            difference = values[1] - values[0] if all(value is not None for value in values) else None
            if difference is not None:
                differences.append(difference)
            rows.append({
                "seed": seed,
                **{arm: {"id": ids[arm], "available": ids[arm] in available,
                         "value": stats.ratio(value) if value is not None else None}
                   for arm, value in zip(ARMS, values, strict=True)},
                "hsf_minus_baseline": stats.ratio(difference) if difference is not None else None,
            })
        complete = all(row[arm]["available"] for row in rows for arm in ARMS)
        count = len(differences)
        status, interval_scope, estimate, interval = "incomplete_runs", None, None, None
        if scope == "historical_controls":
            status = "historical_controls_only"
        elif complete and count >= 2:
            status = interval_scope = "complete" if count == len(SEEDS) else "secondary"
            center, bounds = stats.bootstrap(differences)
            estimate, interval = stats.ratio(center), [stats.ratio(bound) for bound in bounds]
        elif complete:
            status = "inconclusive"
        metrics[metric] = {
            "status": status, "interval_scope": interval_scope, "defined_pairs": count,
            "mean_difference": estimate, "interval_95": interval, "pairs": rows,
        }
    return {"load_numerator": load, "load_denominator": 100, "metrics": metrics}


def analyze(bindings_path, bindings_sha, bundle, artifacts):
    freeze = check_tools()
    metadata_root = regen.safe_path(bindings_path.absolute().parent, directory=True)
    bundle = regen.safe_path(bundle, directory=True)
    artifacts = evidence_index.ordinary_directory(artifacts)
    raw = pinned_raw(bindings_path, bindings_sha, "H-S2 bindings")
    bindings = regen.json_object(raw)
    version_one(bindings, {"scope", "freeze_sha256", "execution_plan", "pairs", "receipts"}, "H-S2 bindings")
    scope = bindings["scope"]
    require(scope in SCOPES and bindings["freeze_sha256"] == FREEZE_SHA256,
            "H-S2 bindings have the wrong scope or freeze pin")
    require(isinstance(bindings["pairs"], list) and isinstance(bindings["receipts"], list),
            "expected H-S2 pair and receipt lists")
    require(len(bindings["pairs"]) <= len(LOADS) * len(SEEDS)
            and len(bindings["receipts"]) <= len(LOADS) * len(SEEDS) * len(ARMS),
            "H-S2 binding count exceeds the preregistered matrix")
    plan_path, plan_sha = reference(metadata_root, bindings["execution_plan"], "H-S2 execution plan")
    plan = dict(evidence_index.read_plan(plan_path, plan_sha))
    historical_commit, historical = history() if scope == "historical_controls" else (None, {})
    qualified, by_run = {}, {}
    for binding in bindings["pairs"]:
        proof, projection_pin, case = read_pair(binding, metadata_root, bundle, scope)
        name, profile = proof["name"], proof["profile"]
        seed, load = profile["seed"], profile["load"]
        require((load, seed) not in qualified, "duplicate H-S2 pair")
        ids = logical_ids(load, seed)
        for arm, run_id in ids.items():
            identity = check_identity(plan, run_id, arm, proof)
            if scope == "historical_controls":
                require(name in historical and identity["simulator_commit"] == historical_commit
                        and identity["binary_sha256"] == historical[name]["binary_sha256"],
                        "historical H-S2 executor differs from published results")
            by_run[run_id] = (name, arm, case, identity)
        qualified[load, seed] = {
            "case": name, "seed": seed, "load_numerator": load, "run_ids": ids,
            "projection_receipt_sha256": projection_pin, "projection_sha256": proof["projection"]["sha256"],
            "trace_sha256": proof["trace_sha256"], "scenario_sha256": proof["scenario_sha256"],
            "policy_sha256": proof["policy_sha256"],
        }
    require(qualified, "no qualified H-S2 input pairs")
    if scope == "campaign":
        require(len(qualified) == len(LOADS) * len(SEEDS), "campaign H-S2 input matrix is incomplete")
    available, verified = {}, {}
    for binding in bindings["receipts"]:
        regen.shape(binding, {"id", "receipt"}, "H-S2 receipt binding")
        ident = binding["id"]
        require(isinstance(ident, str) and ident in by_run and ident not in available,
                "receipt refers to a duplicate or unqualified H-S2 arm")
        path, expected = reference(metadata_root, binding["receipt"], "H-S2 execution receipt")
        value = regen.json_object(pinned_raw(path, expected, "H-S2 execution receipt"))
        name, arm, case, identity = by_run[ident]
        evidence_index.validate_receipt(value, ident, identity, plan_sha, artifacts,
                                        evidence_index.receipt_metrics())
        if scope == "historical_controls":
            old = historical[name][arm]
            require(value["original"] == {key: old[key] for key in ("sha256", "bytes")},
                    "historical H-S2 receipt differs from the published raw result")
        observed = observe_arm(value, identity, case, arm, bundle, artifacts)
        if scope == "historical_controls":
            verify_historical_metrics(observed, old)
        available[ident] = observed
        verified[ident] = {"receipt_sha256": expected, "original": value["original"], "identity": identity}
    return {
        "schema_version": 1, "scope": scope, "freeze_sha256": FREEZE_SHA256,
        "bindings_sha256": bindings_sha, "execution_plan_sha256": plan_sha,
        "historical_results_sha256": HISTORICAL_RESULTS_SHA256 if historical else None,
        "bootstrap": freeze["bootstrap"],
        "qualified_input_pairs": [qualified[key] for key in sorted(qualified)],
        "verified_result_receipts": verified,
        "conditions": [analyze_condition(load, available, scope) for load in LOADS],
        "campaign_gate_closed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--bindings-sha256", required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = analyze(args.bindings, args.bindings_sha256, args.bundle, args.artifacts)
        payload = regen.canonical(report)
        if args.output is None:
            sys.stdout.buffer.write(payload)
        else:
            stats.publish(args.output, payload)
    except (KeyError, OSError, ValueError) as error:
        print(f"H-S2 analysis failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

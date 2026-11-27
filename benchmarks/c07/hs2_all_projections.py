#!/usr/bin/env python3
"""Verify all H-S2 input pairs against the pinned C07 candidate plan."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import freeze
import campaign
import evidence_index
import hs2_projection
import input_pins
import plan_candidate
import regen


HERE = Path(__file__).resolve().parent
CAP = 90 << 20
RECEIPTS = HERE / "hs2-all-projections-v1.json"
PIN_FILE = plan_candidate.CANDIDATE
PIN_SHA = "bcdf7288e873eb0191188844aa18bc199ac5c4c2df2e0ed4445ef19b9c555b42"
HISTORICAL_PROJECTIONS = HERE / "hs2-projection-controls.json"


def stage_file(path, raw, expected):
    freeze.require(freeze.digest_bytes(raw) == expected, f"entry pin differs for {path.name}")
    with path.open("xb") as output:
        output.write(raw)
    return {"path": path.name, "sha256": expected}


def stage_trace(binary, group, path, pin):
    count = 0
    with path.open("xb") as output, subprocess.Popen(
        [binary, "--trace", group], stdout=subprocess.PIPE,
    ) as process:
        try:
            while block := process.stdout.read(256 << 10):
                count += len(block)
                freeze.require(count <= pin["trace_bytes"], f"trace exceeded its size pin for {group}")
                output.write(block)
            freeze.require(process.wait() == 0, f"trace generator failed for {group}")
            freeze.require(count == pin["trace_bytes"], f"trace ended early for {group}")
        finally:
            if process.poll() is None:
                process.kill()
    return {"path": path.name, "sha256": pin["trace_sha256"]}


def load_plan(scratch):
    pin_raw = PIN_FILE.read_bytes()
    freeze.require(freeze.digest_bytes(pin_raw) == PIN_SHA, "candidate pin document differs")
    pinned = json.loads(pin_raw)
    plan, catalogue_sha256 = plan_candidate.derive_plan()
    raw = campaign.canonical(plan)
    plan_sha256 = freeze.digest_bytes(raw)
    freeze.require(pinned["plan_bytes"] == len(raw) and pinned["plan_sha256"] == plan_sha256
                   and pinned["input_catalog_sha256"] == catalogue_sha256
                   and pinned["binary_sha256"] == plan["binary_sha256"]
                   and pinned["source_commit"] == plan["commit"]
                   and pinned["indexed_campaign_receipts"] == 0
                   and not pinned["campaign_started"] and not pinned["c07_execution_ready"],
                   "candidate plan differs from its pinned identity or state")
    with tempfile.TemporaryDirectory(dir=scratch, prefix="candidate-plan-") as temp:
        path = Path(temp) / "plan.json"
        stage_file(path, raw, plan_sha256)
        entries = evidence_index.read_plan(path, plan_sha256)
    root, _ = evidence_index.plan_tree(entries)
    genesis = evidence_index.checkpoint(plan_sha256, root, len(entries), 0,
                                        evidence_index.genesis(plan_sha256, root, len(entries)))
    freeze.require(len(entries) == pinned["campaign_runs"]
                   and root == pinned["genesis_plan_root_sha256"]
                   and evidence_index.checkpoint_digest(genesis) == pinned["genesis_checkpoint_sha256"],
                   "candidate Merkle root or empty checkpoint differs")
    return pinned, {row["id"]: row for row in plan["runs"]}


def trace_group(row, expected_sha256):
    trace = row["trace"]
    relative = Path(trace)
    group = relative.stem
    freeze.require(trace == f"inputs/traces/{group}.jsonl" and row["trace_sha256"] == expected_sha256,
                   "candidate trace path or pin differs")
    return group


def verify_pair(binary, scratch, run_a, run_b, load, seed, counts, traces, anchors, historical_proofs,
                policy_raw):
    baseline_group = input_pins.group(8, "uniform", load, 32, seed)
    hsf_group = input_pins.group(8, "uniform", load, 32, seed, "hs2")
    pins_a, pins_b = traces[baseline_group], traces[hsf_group]
    expected = counts[8, load, seed]
    freeze.require(trace_group(run_a, pins_a["trace_sha256"]) == baseline_group
                   and trace_group(run_b, pins_b["trace_sha256"]) == hsf_group
                   and run_a["profile"] == "baseline" and "policy_sha256" not in run_a
                   and run_b["profile"] == "hsf"
                   and run_a["traffic_seed"] == run_b["traffic_seed"] == seed
                   and run_a["fault_seed"] == run_b["fault_seed"] == seed
                   and run_a["offered"] == run_b["offered"] == expected["offered"]
                   and run_b["policy"] == "inputs/policies/hs2.json",
                   "candidate H-S2 pair identity differs")
    freeze.require(run_a["scenario"] == f"inputs/scenarios/{run_a['id']}.json"
                   and run_b["scenario"] == f"inputs/scenarios/{run_b['id']}.json",
                   "candidate H-S2 scenario path differs")

    name = f"hs2-load{load:02d}-seed{seed:02d}"
    baseline_raw, _ = input_pins.build(run_a["id"])
    hsf_raw, _ = input_pins.build(run_b["id"])
    budget = (pins_a["trace_bytes"] + pins_b["trace_bytes"]
              + len(baseline_raw) + len(hsf_raw) + len(policy_raw) + 128 * 1024)
    free = os.statvfs(scratch)
    freeze.require(budget <= CAP and free.f_bavail * free.f_frsize >= budget,
                   "insufficient bounded scratch for the H-S2 pair")
    with tempfile.TemporaryDirectory(dir=scratch, prefix="hs2-pair-") as temp:
        bundle = Path(temp)
        case = {
            "name": name,
            "status": "pre_registered_m0_xy",
            "profile": {
                "n": 8, "seed": seed, "load": load, "expected_offered": expected["offered"],
                "expected_warmup": expected["warmup_offered"], "h_p1": False, "packet_bytes": 32,
            },
            "map": "M0", "routing": "xy", "offers": expected["offered"],
            "warmup_offers": expected["warmup_offered"], "measurement_offers": expected["cohort_offered"],
            "window": {"warmup_end": 1000, "offers_end": 11000, "horizon": 21000},
            "original": stage_trace(binary, baseline_group, bundle / f"{name}.offers-v1.jsonl", pins_a),
            "wire": stage_trace(binary, hsf_group, bundle / f"{name}.offers-v2.jsonl", pins_b),
            "baseline": stage_file(bundle / f"{name}.baseline.json", baseline_raw, run_a["scenario_sha256"]),
            "scenario": stage_file(bundle / f"{name}.hsf.json", hsf_raw, run_b["scenario_sha256"]),
            "policy": stage_file(bundle / f"{name}.policy.json", policy_raw, run_b["policy_sha256"]),
        }
        size = sum(path.stat().st_size for path in bundle.iterdir())
        allocated = sum(path.stat().st_blocks * 512 for path in bundle.iterdir())
        freeze.require(max(size, allocated) <= CAP, "scratch cap exceeded")
        if name in anchors:
            freeze.require(freeze.inputs.canonical(case) == freeze.inputs.canonical(anchors[name]),
                           "historical H-S2 input anchor differs")
        proof = hs2_projection.verify_case(case, bundle, counts)
        if name in historical_proofs:
            expected_fields = {key: historical_proofs[name][key] for key in proof}
            freeze.require(expected_fields == proof, "historical H-S2 proof differs")

    freeze.require(proof["projection"]["sha256"] == pins_b["projection_sha256"],
                   "independently verified H-S2 projection differs from the generated pin")
    return {
        "name": name, "load_numerator": load, "traffic_seed": seed,
        "baseline_run_id": run_a["id"], "hsf_run_id": run_b["id"],
        "scenario_sha256": proof["scenario_sha256"], "trace_sha256": proof["trace_sha256"],
        "policy_sha256": proof["policy_sha256"], "projection": proof["projection"],
        "input_case_sha256": freeze.digest(case), "proof_sha256": freeze.digest(proof),
    }, (size, allocated)


def qualify(binary, scratch):
    scratch = regen.safe_path(scratch, directory=True)
    binary = regen.safe_path(binary)
    pinned, runs = load_plan(scratch)
    counts, anchors = hs2_projection.frozen_inputs()
    historical_raw = HISTORICAL_PROJECTIONS.read_bytes()
    historical = {row["name"]: row for row in json.loads(historical_raw)["controls"]}
    traces = input_pins.read_trace_pins(counts)
    policy_raw = freeze.inputs.canonical(input_pins.policy(64))
    pairs, peak_bytes, peak_allocated = [], 0, 0
    for condition in freeze.hs2_pairs():
        load = condition["load_numerator"]
        for seed, baseline, protected in zip(freeze.SEEDS, condition["baseline_runs"], condition["hsf_runs"],
                                             strict=True):
            entry, (size, allocated) = verify_pair(
                binary, scratch, runs[baseline], runs[protected], load, seed, counts, traces, anchors, historical,
                policy_raw,
            )
            entry["candidate_binding_sha256"] = freeze.digest({
                "candidate_plan_sha256": pinned["plan_sha256"],
                "candidate_plan_root_sha256": pinned["genesis_plan_root_sha256"],
                "pair": entry,
            })
            pairs.append(entry)
            peak_bytes, peak_allocated = max(peak_bytes, size), max(peak_allocated, allocated)
        print(f"verified {len(pairs)} H-S2 input pairs", file=sys.stderr, flush=True)
    names = {pair["name"] for pair in pairs}
    freeze.require(len(pairs) == len(names) == 120 and set(anchors) <= names and set(historical) == set(anchors),
                   "H-S2 pair coverage differs")
    return {
        "schema_version": 1, "qualification": "local_full_hs2_input_projection",
        "candidate_plan_sha256": pinned["plan_sha256"],
        "candidate_plan_root_sha256": pinned["genesis_plan_root_sha256"],
        "candidate_genesis_checkpoint_sha256": pinned["genesis_checkpoint_sha256"],
        "candidate_identity_sha256": PIN_SHA, "input_catalog_sha256": pinned["input_catalog_sha256"],
        "complete_input_index_sha256": pinned["complete_input_index_sha256"],
        "trace_pins_sha256": freeze.digest_bytes(input_pins.TRACE_PINS.read_bytes()),
        "c07_execution_ready": False, "campaign_started": False,
        "historical_controls_matched": len(anchors),
        "historical_control_receipts_sha256": freeze.digest_bytes(historical_raw), "pairs": pairs,
    }, {"peak_staged_bytes": peak_bytes, "peak_allocated_bytes": peak_allocated}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace-generator", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="recompute and compare all receipts")
    args = parser.parse_args()
    try:
        report, observations = qualify(args.trace_generator, args.scratch)
        raw = freeze.inputs.canonical(report)
        if args.check:
            freeze.require(RECEIPTS.read_bytes() == raw, "H-S2 projection receipts differ")
        else:
            sys.stdout.buffer.write(raw)
        print(json.dumps(observations, sort_keys=True, separators=(",", ":")), file=sys.stderr)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"H-S2 full projections: {error}\n")


if __name__ == "__main__":
    main()

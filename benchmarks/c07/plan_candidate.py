#!/usr/bin/env python3
"""Pin a C07 candidate plan and test receipt linkage without executing it."""

import argparse
import copy
from pathlib import Path
import json
import sys
import tempfile

import input_pins

from freeze import ROOT, digest_bytes, inputs, require
import campaign
import evidence_index
from sces_receipts import exclusive_json


HERE = Path(__file__).resolve().parent
BUILD = HERE / "binary-candidate"
CANDIDATE = HERE / "execution-candidate-v1.json"
INDEX_SHA = "91553dc715c0f14caabaa8367ff75d0cfca30352e88aa47839bb02aae7f5b98d"
BUILD_QA_SHA = "81c57e3695d476e4d736abc27a8ac2233f9db115bc8c5bbfff5b8059a9052140"


def same_pin(path, expected):
    raw = path.read_bytes()
    require(digest_bytes(raw) == expected, f"{path.name} differs from its frozen pin")
    return raw


def build_binary_identity():
    qa = json.loads(same_pin(BUILD / "candidate-qa.json", BUILD_QA_SHA))
    manifest = json.loads(same_pin(BUILD / "manifest.json", qa["build_manifest_sha256"]))
    same_pin(BUILD / "sbom.json", qa["sbom_sha256"])
    same_pin(BUILD / "source-receipt.json", qa["source_receipt_sha256"])
    same_pin(BUILD / "output-parity.json", qa["wire_output_parity_sha256"])
    require(qa["source_commit"] == manifest["source_commit"] == input_pins.BASE,
            "build candidate must use the input source base")
    require(qa["binary"] == manifest["binary"] and qa["binary_manifest_and_sbom_cmp_exact"],
            "build candidate identity differs")
    require(
        not qa["c07_selected"] and not qa["campaign_started"] and qa["custody"]["local_only"],
        "build evidence must remain classified as a local candidate",
    )
    return qa["source_commit"], qa["binary"]["sha256"]


def derive_plan():
    catalog_bytes, index_bytes = input_pins.build(None)
    require(catalog_bytes == input_pins.CATALOG.read_bytes(), "input catalogue differs from its pin")
    require(digest_bytes(index_bytes) == INDEX_SHA, "complete input index differs from its pin")
    frozen = json.loads(index_bytes)
    commit, binary = build_binary_identity()
    runs = []
    for case, pin in sorted(frozen["runs"].items()):
        group = pin["trace_group"]
        trace = frozen["trace_groups"][group]
        protected = "policy_sha256" in pin
        require(evidence_index.RUN_ID.fullmatch(case) and evidence_index.RUN_ID.fullmatch(group),
                "unsafe identifier in compiled input index")
        row = {
            "id": case,
            "profile": "hsf" if protected else "baseline",
            "scenario": f"inputs/scenarios/{case}.json",
            "scenario_sha256": pin["scenario_sha256"],
            "trace": f"inputs/traces/{group}.jsonl",
            "trace_sha256": trace["trace_sha256"],
            "traffic_seed": pin["traffic_seed"],
            "fault_seed": pin["fault_seed"],
            "offered": trace["offered"],
        }
        if protected:
            row.update(policy="inputs/policies/hs2.json", policy_sha256=pin["policy_sha256"])
        runs.append(row)
    require(len(runs) == 11_070, "candidate plan must cover all 11.070 campaign identities")
    plan = {
        "schema_version": 2,
        "commit": commit,
        "binary_sha256": binary,
        "input_index_sha256": INDEX_SHA,
        "directed_fixtures_sha256": json.loads(catalog_bytes)["directed_fixtures"]["sha256"],
        "runs": runs,
    }
    return plan, digest_bytes(catalog_bytes)


def check_fixture_linkage(directory, entries, plan_digest):
    # Deliberately synthetic bytes used only to exercise the receipt identity gate.
    fixture = b"receipt identity fixture, never a simulator result\n"
    (directory / "link-fixture.bin").write_bytes(fixture)
    original = {"sha256": digest_bytes(fixture), "bytes": len(fixture)}
    ident, identity = next((name, row) for name, row in entries if row["profile"] == "hsf")
    receipt = {
        "schema_version": 1,
        "id": ident,
        "plan_sha256": plan_digest,
        "identity": identity,
        "original": original,
        "artifacts": [{"kind": "raw", "path": "link-fixture.bin", **original}],
    }
    evidence_index.validate_receipt(receipt, ident, identity, plan_digest, directory,
                                    evidence_index.receipt_metrics())
    wrong = (
        ("plan_sha256",),
        ("id",),
        ("identity", "scenario_sha256"),
        ("identity", "trace_sha256"),
        ("identity", "policy_sha256"),
        ("identity", "binary_sha256"),
    )
    for path in wrong:
        mutated = copy.deepcopy(receipt)
        target = mutated if len(path) == 1 else mutated[path[0]]
        key = path[-1]
        target[key] = "invalid-candidate-pin" if key == "id" else "0" * 64
        try:
            evidence_index.validate_receipt(mutated, ident, identity, plan_digest, directory,
                                            evidence_index.receipt_metrics())
        except ValueError:
            continue
        raise ValueError(f"invalid receipt binding was accepted: {key}")
    return len(wrong)


def build_snapshot(plan, catalog_digest):
    plan_bytes = campaign.canonical(plan)
    plan_digest = digest_bytes(plan_bytes)
    with tempfile.TemporaryDirectory(prefix="c07-candidate-") as scratch:
        directory = Path(scratch)
        plan_path = directory / "plan.json"
        plan_path.write_bytes(plan_bytes)
        checked, digest = campaign.plan_read(plan_path)
        require(checked == plan and digest == plan_digest, "candidate plan cannot be read")
        entries = evidence_index.read_plan(plan_path, plan_digest)
        genesis = evidence_index.init(directory / "empty.sqlite", plan_path, plan_digest)
        checkpoint = genesis["checkpoint"]
        require(checkpoint["indexed"] == 0 and checkpoint["total"] == len(entries),
                "initial receipt index is not empty")
        rejected = check_fixture_linkage(directory, entries, plan_digest)
    return {
        "schema_version": 1,
        "classification": "candidate_plan_and_local_binding_validation",
        "input_catalog_sha256": catalog_digest,
        "complete_input_index_sha256": INDEX_SHA,
        "binary_qa_sha256": BUILD_QA_SHA,
        "binary_sha256": plan["binary_sha256"],
        "source_commit": plan["commit"],
        "plan_sha256": plan_digest,
        "plan_bytes": len(plan_bytes),
        "campaign_runs": len(entries),
        "genesis_plan_root_sha256": checkpoint["plan_root_sha256"],
        "genesis_checkpoint_sha256": genesis["checkpoint_sha256"],
        "indexed_campaign_receipts": 0,
        "synthetic_binding_rejections": rejected,
        "independent_custody_verified": False,
        "campaign_started": False,
        "c07_execution_ready": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the pinned candidate snapshot")
    parser.add_argument("--plan-out", type=Path, help="write the candidate v2 plan to an unused path")
    args = parser.parse_args()
    plan, catalog_digest = derive_plan()
    summary = inputs.canonical(build_snapshot(plan, catalog_digest))
    if args.check:
        require(CANDIDATE.read_bytes() == summary, "candidate snapshot differs")
    if args.plan_out is not None:
        exclusive_json(args.plan_out, plan)
    sys.stdout.buffer.write(summary)


if __name__ == "__main__":
    main()

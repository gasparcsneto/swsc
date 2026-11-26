#!/usr/bin/env python3
"""Compute sensitivity arithmetic for a hypothetical hybrid retention policy."""

import argparse
import json
from pathlib import Path

BANDS = ("low", "central", "high")
GIB = 1 << 30


def read_json(path):
    return json.loads(path.read_bytes())


def compute(preflight, audit, free_bytes, retained_evidence_bytes):
    campaign = preflight["campaign_main"]
    jobs = campaign["jobs"]
    retention_divisor = 15  # two out of 30 seeds, paired XY/up_down in each stratum
    serial = campaign["sequential_timing"]["subtotal_sequential_seconds"]
    raw = campaign["bands"]["raw_bytes"]
    stored = campaign["bands"]["level1_bytes"]
    result = audit["summary"]
    audit_rate = audit["measurement"]["wall_ns"] / 1e9 / result["bytes"]
    batch_size = 8
    full_batches, tail = divmod(jobs, batch_size)
    historical_checks = batch_size * full_batches * (full_batches - 1) // 2
    if tail:
        historical_checks += full_batches * batch_size

    # Observed HSF exploratory spool logical footprint, deliberately distinct
    # from the largest raw result. Includes 16 byte index and 57 byte stamp.
    spool_observed = 187_105_105
    base_stage = preflight["caps"]["largest_observed_baseline_stage_raw_bytes"]
    hsf_stage = preflight["caps"]["largest_observed_hsf_stage_raw_bytes"]
    exploratory_archive = preflight["data"]["hsf_supplementary"]["16x16_exploratory"]["level1_bytes"]
    receipt_model = 8 << 10
    retained = {
        key: (stored[key] + retention_divisor - 1) // retention_divisor for key in BANDS
    }
    audit_pass = {key: round(audit_rate * raw[key]) for key in BANDS}
    return {
        "scope": "main campaign only, sensitivity arithmetic, estimates not guarantees",
        "jobs": jobs,
        "offers": campaign["offers"],
        "receipt_bytes_if_sample_means_2_8_16_KiB": {
            str(kib): jobs * kib * 1024 for kib in (2, 8, 16)
        },
        "retention_scenario": {
            "raw_results_retained_as_lossless_zstd": jobs // retention_divisor,
            "deterministic_recipe_results": jobs - jobs // retention_divisor,
            "zstd_bytes_by_equal_per_stratum_fraction": retained,
            "headroom_after_new_Zstd_and_8_KiB_receipts": {
                key: free_bytes - retained[key] - receipt_model * jobs
                for key in BANDS
            },
            "headroom_if_also_copy_controls_locally": {
                key: free_bytes - retained[key] - retained_evidence_bytes - receipt_model * jobs
                for key in BANDS
            },
            "retained_existing_control_archives_bytes": retained_evidence_bytes,
            "assumed_receipt_mean_bytes": receipt_model,
            "notes": "The equal fraction does not guarantee real selected seed sizes. "
                     "Mandatory exceptions, durable replication, manifests, executable, dependencies, "
                     "inputs and staging are separate terms.",
        },
        "staging_anchors": {
            "baseline_raw": base_stage,
            "hsf_raw": hsf_stage,
            "hsf_exploratory_spool_bytes": spool_observed,
            "hsf_exploratory_archive_bytes": exploratory_archive,
            "hsf_additive_upper_illustration_bytes": hsf_stage + spool_observed + exploratory_archive,
            "two_raw_comparison_plus_hsf_spool_and_archive_illustration_bytes":
                2 * hsf_stage + spool_observed + exploratory_archive,
            "resume_v2_documented_floor_bytes": 4 * GIB,
            "free_bytes_on_shared_overlay": free_bytes,
        },
        "reaudit_seconds": {
            "primary_observed_baseline_audit_seconds_per_raw_byte": audit_rate,
            "single_raw_audit_pass": audit_pass,
            "single_regeneration_and_raw_audit_bracket": {
                key: serial[key] + audit_pass[key] for key in BANDS
            },
            "bracket_note": "Upper-cost proxy adds the preflight simulator/codec subtotal "
                            "to the raw audit. Counts one reconstruction, one audit and codec passes. "
                            "Excludes generation, additional hashing, media, writes, retries and queue time.",
        },
        "resume_v2_batch8": {
            "prior_checks": historical_checks,
            "times_campaign_jobs": historical_checks / jobs,
            "prior_receipt_bytes_if_8_KiB_each": historical_checks * receipt_model,
            "full_raw_audit_central_hours_if_uniform_batch_cost":
                historical_checks / jobs * audit_pass["central"] / 3600,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument("--preflight", type=Path, default=root / "preflight/measured-envelope.json")
    parser.add_argument("--audit", type=Path, default=root / "preflight/baseline-verification.json")
    parser.add_argument("--free-bytes", type=int, required=True)
    parser.add_argument("--control-archive-bytes", type=int, default=315_210_796)
    args = parser.parse_args()
    if args.free_bytes < 0 or args.control_archive_bytes < 0:
        parser.error("byte counts must be nonnegative")
    print(json.dumps(compute(read_json(args.preflight), read_json(args.audit),
                             args.free_bytes, args.control_archive_bytes),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

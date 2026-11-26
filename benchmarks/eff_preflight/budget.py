#!/usr/bin/env python3
"""Project P2-EFF bands from measured byte ratios, keeping unmeasured terms explicit."""

import argparse
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
BANDS = ("low", "central", "high")


def read(path):
    return json.loads((ROOT / path).read_bytes())


def band(values):
    return dict(zip(BANDS, (min(values), median(values), max(values)), strict=True))


def metrics(row):
    direct = row["variants"]["jsonl_zstd_1"]
    codec = row["variants"]["wire_zstd_1"]
    return {
        "ratio_to_ndjson_zstd": codec["archive_bytes"] / direct["archive_bytes"],
        "encode_ns_per_raw_byte": codec["encode"]["wall_ns"] / row["input_bytes"],
        "decode_and_sha_ns_per_raw_byte":
            codec["decode_with_sha256"]["wall_ns"] / row["input_bytes"],
    }


def estimate(free_bytes, toolchain_bytes):
    original = read("benchmarks/preflight/measured-envelope.json")
    pilots = read("benchmarks/eff_codec/regen-results.json")["cases"]
    regular = [row for row in pilots if row["id"] in ("mesh8-seed29", "mesh16-seed29")]
    if len(regular) != 2:
        raise ValueError("expected two full regular baseline anchors")
    anchor = [metrics(row) for row in regular]
    ratio = band([row["ratio_to_ndjson_zstd"] for row in anchor])
    encode = band([row["encode_ns_per_raw_byte"] for row in anchor])
    decode = band([row["decode_and_sha_ns_per_raw_byte"] for row in anchor])
    campaign = original["campaign_main"]
    jobs = campaign["jobs"]
    if jobs != 9_600:
        raise ValueError("input projection is for the fixed 9600-run campaign")
    raw = campaign["bands"]["raw_bytes"]
    stored = campaign["bands"]["level1_bytes"]
    simulation = campaign["bands"]["simulator_seconds"]
    index = read("evidence/phase2-eff-index-batch8.json")
    sbom = read("benchmarks/eff_build/sbom.json")
    build = read("benchmarks/eff_build/build-manifest.json")
    integrated = read("benchmarks/eff_preflight/pilot-results.json")
    objects_e = [entry["bytes"] for row in integrated["cases"] if row["profile"] == "baseline"
                 for entry in row["artefacts"] if entry["path"].endswith(".object-e.json")]
    objects_e.append(30_440)  # Measured CAP-06 prefix in the P2-STAT evidence.
    case_manifest_bytes = [entry["bytes"] for row in integrated["cases"] if row["profile"] == "baseline"
                           for entry in row["artefacts"] if entry["kind"] == "regeneration_manifest"]
    candidate = {
        key: round(stored[key] * ratio[key] / 15) for key in BANDS
    }
    input_archives = {"low": 1_020_000_000, "central": 1_225_000_000, "high": 1_430_000_000}
    selected_brutos = {key: round(stored[key] * ratio[key]) for key in BANDS}
    counts = {key: round(band(objects_e)[key] * jobs) for key in BANDS}
    manifest_band_bytes = {key: round(band([*case_manifest_bytes, 80_030])[key] * jobs)
                           for key in BANDS}
    index_bytes = index["limits_observed"]["index_bytes"]
    receipts_bytes = index["measured_work"]["append_totals"]["receipt_bytes_read"]
    archives_bytes = sum(component.get("archive_bytes", 0) for component in sbom["components"])
    build_bytes = build["binary"]["bytes"]
    output = {
        "schema_version": 1,
        "scope": "provisional_technical_sensitivity_no_durable_target",
        "population": {"jobs": jobs, "offers": campaign["offers"], "strata": 160, "seeds": 30,
                       "candidate_raw_selection": 640},
        "anchors": {row["id"]: value for row, value in zip(regular, anchor, strict=True)},
        "baseline_results_bytes_if_all_retained": selected_brutos,
        "baseline_selected_result_bytes_candidate_only": candidate,
        "material_input_archives_sensitivity_bytes": input_archives,
        "run_manifests_raw_bytes_sensitivity": manifest_band_bytes,
        "scientific_e_objects_raw_bytes_sensitivity": counts,
        "index_fixture_bytes": index_bytes,
        "synthetic_receipt_payload_bytes": receipts_bytes,
        "observed_build_binary_bytes": build_bytes,
        "cargo_archives_bytes": archives_bytes,
        "observed_installed_toolchain_tree_apparent_bytes": toolchain_bytes,
        "local_free_bytes": free_bytes,
        "one_observed_hsf_staging_bytes": 1_326_510_080,
        "v2_example_free_space_guard_bytes": 4 << 30,
        "remaining_unpriced_terms": [
            "obligatory raw directed controls and auxiliary hypotheses", "contingency for D records",
            "canonical material input metadata and catalog", "native build closure and target replicas",
            "durable transfers, recovery, retention, and extra audits", "simultaneous and orphan staging",
            "final scientific and independent review objects", "candidate B reconstructed before promotion",
        ],
        "estimated_sequential_hours_excluding_generation_and_durable_io": {
            key: (simulation[key] + raw[key] * (encode[key] + decode[key]) / 1e9) / 3600
            for key in BANDS
        },
        "method": "Apply observed 8x8/16x16 regular baseline ratios to preflight bands. Use equal "
                  "1/15 byte-fraction only to approximate the paired stratified selection. "
                  "This sensitivity does not extrapolate HSF or technical short-control timing.",
        "notes": "Index and receipt bytes correspond to the closed synthetic fixture only. "
                 "Temporary HSF footprint and v2 guard are distinct from permanent retained bytes. "
                 "Auxiliary and contingency terms are unknown and excluded from every subtotal.",
    }
    output["partial_permanent_bytes_candidate"] = {
        key: candidate[key] + input_archives[key] + manifest_band_bytes[key] + counts[key]
             + index_bytes + receipts_bytes + archives_bytes + build_bytes
        for key in BANDS
    }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--free-bytes", required=True, type=int)
    parser.add_argument("--toolchain-bytes", required=True, type=int)
    args = parser.parse_args()
    if min(args.free_bytes, args.toolchain_bytes) < 0:
        parser.error("byte counts must be nonnegative")
    value = estimate(args.free_bytes, args.toolchain_bytes)
    print(json.dumps(value, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

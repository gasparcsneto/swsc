#!/usr/bin/env python3
"""Estimate the Phase 2 main campaign from verifiable, bounded pilot samples."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean, median
import subprocess

GEOMETRIES = (8, 16)
LOADS = (1, 5, 10, 25)
MODES = ("xy", "up_down")
MAPS = tuple(f"M{i}" for i in range(5))
OFFER_CYCLES = 11_000
SEEDS = 30
BAND_FACTORS = (0.5, 2.0)
MEASURES = ("raw_bytes", "level1_bytes", "simulator_seconds")


def read_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_zstd(path, expected_sha, expected_size):
    checksum = hashlib.sha256()
    length = 0
    command = ["zstd", "-q", "-d", "--check", "-c", "--", str(path)]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        if process.stdout is None:
            raise RuntimeError("no zstd output stream")
        while block := process.stdout.read(1 << 20):
            length += len(block)
            if length > expected_size:
                process.kill()
                raise ValueError(f"decoded data exceed the pinned size: {path}")
            checksum.update(block)
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    if (checksum.hexdigest(), length) != (expected_sha, expected_size):
        raise ValueError(f"decoded SHA-256 or size mismatch: {path}")
    return path.stat().st_size


def observations(directories):
    result = {}
    for directory in directories:
        for path in sorted(directory.glob("*.compare.json")):
            record = read_json(path)
            match = re.fullmatch(r"(M[0-4])-(xy|up_down)-load(01|25)-seed(00|29)",
                                 record["name"])
            if match is None or not record["equal"]:
                raise ValueError(f"invalid P2-5 sample: {path}")
            fault, mode, load, seed = match.groups()
            key = (fault, mode, int(load))
            if key in result or (int(load), int(seed)) not in {(1, 0), (25, 29)}:
                raise ValueError(f"duplicate or non-preregistered P2-5 sample: {path}")
            archive = directory / f"{record['name']}.primary.jsonl.zst"
            raw = record["primary_bytes"]
            stored = verify_zstd(archive, record["primary_sha256"], raw)
            result[key] = {
                "name": record["name"], "offers": record["offers"], "raw_bytes": raw,
                "level1_bytes": stored, "simulator_seconds": record["primary_wall_ns"] / 1e9,
                "raw_sha256": record["primary_sha256"], "match_after_decode": True,
                "archive_sha256": digest(archive), "artifact_counts": record["counts"],
                "source_comparison": str(path), "trace_sha256": record["trace_sha256"],
            }
    expected = {(fault, mode, load) for fault in MAPS for mode in MODES for load in (1, 25)}
    if result.keys() != expected:
        raise ValueError("P2-5 data must cover the 20 distinct frozen cases")
    return result


def projected_level(row, level=1):
    return next(item for item in row["levels"] if item["level"] == level)


def pair_trial_metrics(row, trials):
    return {
        "offers": row["counts"]["offered"], "raw_bytes": row["bytes"],
        "raw_sha256": row["sha256"], "artifact_counts": row["counts"],
        "simulator_wall_ns": [item["wall_ns"] for item in trials],
        "simulator_seconds": mean(item["wall_ns"] for item in trials) / 1e9,
        "max_simulator_rss_kib": max(item["peak_rss_kib_linux"] for item in trials),
    }


def hsf_observation(directory, profile):
    record = read_json(directory / f"{profile}-result.json")
    trials = [read_json(directory / f"{profile}-{index}.measurement.log") for index in (1, 2)]
    if any(item["status"] != 0 for item in trials):
        raise ValueError(f"nonzero HSF-pilot status: {directory}")
    return pair_trial_metrics(record, trials)


def geometry_anchors(cap, storage, supplemental, exploratory, eight):
    cap16 = next(case for case in cap["cases"] if case["case"] == "mesh16-seed29")
    compressed16 = next(case for case in storage["cases"] if case["name"] == "mesh16-seed29")
    if (cap16["result"]["bytes"], cap16["result"]["sha256"]) != (
        compressed16["original_bytes"], compressed16["original_sha256"]
    ):
        raise ValueError("16×16 up/down CAP-06 and compression inputs differ")
    up = pair_trial_metrics(
        {"counts": cap16["result"]["metrics"]["counts"], "bytes": cap16["result"]["bytes"],
         "sha256": cap16["result"]["sha256"]},
        cap16["process_observations"],
    )
    up["level1_bytes"] = projected_level(compressed16)["compressed_bytes"]
    xy = hsf_observation(exploratory, "baseline")
    large_hsf = hsf_observation(exploratory, "hsf")
    for measure, key in ((xy, "baseline"), (large_hsf, "hsf")):
        codec = next(row for row in supplemental if row["group"] == key)
        level = projected_level(codec)
        if (measure["raw_bytes"], measure["raw_sha256"]) != (codec["original_bytes"], codec["original_sha256"]):
            raise ValueError("16×16 XY measurement and compression source differ")
        if any(trial["restored_sha256"] != measure["raw_sha256"] for trial in level["trials"]):
            raise ValueError("16×16 XY restoration did not match")
        measure["level1_bytes"] = level["compressed_bytes"]
    anchors = {"xy": xy, "up_down": up}
    ratios = {}
    for mode in MODES:
        low = eight["M0", mode, 25]
        high = anchors[mode]
        ratios[mode] = {
            metric: (high[metric] / high["offers"]) / (low[metric] / low["offers"])
            for metric in MEASURES
        }
    return anchors, ratios, large_hsf


def load_exact(path):
    if path is None:
        return None
    ledger = read_json(path)
    entries = {
        (record["n"], record["load_numerator"]): record["counts_across_seeds"]["actual"]["offered"]
        for record in ledger["groups"]
    }
    expected = {(side, load) for side in GEOMETRIES for load in LOADS}
    if (entries.keys() != expected or len(ledger["groups"]) != len(expected)
        or sum(entries.values()) * 40 != ledger["totals_across_campaign"]["actual"]["offered"]):
        raise ValueError("exact offer ledger must reconcile by geometry and load")
    return entries


def per_offer(low, high, weight):
    return low ** (1 - weight) * high ** weight


def envelope(eight, ratios, exact):
    output = []
    # A 6-record base is 5 packet events and an externally reported terminal.
    # An intact minimum path has 2*n/3 expected links for uniform non-local pairs.
    # Each link adds a grant and an arrival.
    low_geometry_scale = (6 + 4 * 16 / 3) / (6 + 4 * 8 / 3)
    for side in GEOMETRIES:
        for load in LOADS:
            for mode in MODES:
                w = math.log(load) / math.log(25)
                seed_offers = (exact[side, load] if exact is not None
                               else SEEDS * side**2 * OFFER_CYCLES * load // 100)
                offers_per_map = seed_offers * 4  # two traffic patterns and two packet sizes
                cell = {
                    "side": side, "load_numerator_per_100": load, "routing": mode,
                    "jobs": len(MAPS) * SEEDS * 4, "offers": offers_per_map * len(MAPS),
                    "offer_basis": "exact_seed_ledger" if exact is not None else "bernoulli_expectation",
                    "conditions": {"traffic_patterns": 2, "packet_sizes": 2, "fault_maps": 5, "seeds": SEEDS},
                }
                bounds = defaultdict(lambda: [0.0, 0.0, 0.0])
                for fault in MAPS:
                    a, b = eight[fault, mode, 1], eight[fault, mode, 25]
                    for metric in MEASURES:
                        low_endpoint = a[metric] / a["offers"]
                        high_endpoint = b[metric] / b["offers"]
                        if side == 16:
                            measured_scale = ratios[mode][metric]
                            low_scale = low_geometry_scale if metric != "simulator_seconds" else max(1, measured_scale)
                            low_endpoint *= low_scale
                            high_endpoint *= measured_scale
                        central = per_offer(low_endpoint, high_endpoint, w)
                        interval = (min(low_endpoint, high_endpoint) * BAND_FACTORS[0],
                                    central, max(low_endpoint, high_endpoint) * BAND_FACTORS[1])
                        for index, value in enumerate(interval):
                            bounds[metric][index] += offers_per_map * value
                cell["bands"] = {
                    metric: dict(zip(("low", "central", "high"), (
                        math.floor(triple[0]), round(triple[1]), math.ceil(triple[2])
                    ), strict=True))
                    for metric, triple in bounds.items()
                }
                output.append(cell)
    return output


def codec_rates(storage, supplemental):
    rows = [case for case in storage["cases"] if case["group"] == "cap06_baseline"]
    rows.extend(case for case in supplemental if case["group"] == "baseline")
    for key in ("compression", "decompression"):
        rates = [trial[key]["wall_ns"] / case["original_bytes"] for case in rows
                 for trial in projected_level(case)["trials"]]
        yield key, {"low": min(rates), "central": median(rates), "high": max(rates)}


def host(path):
    storage = subprocess.check_output(["df", "-B1", "--output=size,avail", "--", str(path)],
                                      text=True).splitlines()[-1].split()
    entries = {}
    for name in ("cpu.max", "memory.max", "memory.current"):
        proc = Path("/sys/fs/cgroup") / name
        entries[name] = proc.read_text().strip() if proc.is_file() else None
    return {
        "overlay_total_bytes": int(storage[0]), "overlay_available_bytes": int(storage[1]),
        "overlay_shared": ["/workspace", "/tmp"], "cgroup": entries,
        "vm_availability": "The current VM has no confirmed runtime or persistence guarantee for this campaign.",
        "published_vm_recovery": "Saved VM state is recoverable by default for up to seven days after last turn start or task resume. This is a recovery window, not a guarantee of active runtime or a durable archive.",
        "provider_evidence": "https://help.openai.com/en/articles/20001545-using-codex-cloud",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p25", type=Path, nargs=4, required=True)
    parser.add_argument("--cap06", type=Path, required=True)
    parser.add_argument("--zstd", type=Path, required=True)
    parser.add_argument("--extra-zstd", type=Path, required=True, help="two measured 16×16 XY artifacts")
    parser.add_argument("--hsf-high", type=Path, required=True)
    parser.add_argument("--hsf-exploratory", type=Path, required=True)
    parser.add_argument("--exact-counts", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    cap = read_json(args.cap06)
    storage = read_json(args.zstd)
    supplemental = read_json(args.extra_zstd)
    eight = observations(args.p25)
    anchors, ratios, large_hsf = geometry_anchors(cap, storage, supplemental, args.hsf_exploratory, eight)
    small_hsf = hsf_observation(args.hsf_high, "hsf")
    saved_hsf = next(case for case in storage["cases"] if case["group"] == "hsf_supplementary")
    if (small_hsf["raw_bytes"], small_hsf["raw_sha256"]) != (saved_hsf["original_bytes"], saved_hsf["original_sha256"]):
        raise ValueError("8×8 HSF measurement and compression source differ")
    small_hsf["level1_bytes"] = projected_level(saved_hsf)["compressed_bytes"]
    rows = envelope(eight, ratios, load_exact(args.exact_counts))
    totals = {
        metric: {bound: sum(row["bands"][metric][bound] for row in rows)
                 for bound in ("low", "central", "high")}
        for metric in MEASURES
    }
    rates = dict(codec_rates(storage, supplemental))
    timing = {
        f"{key}_seconds": {bound: round(rate[bound] * totals["raw_bytes"][bound] / 1e9)
                          for bound in ("low", "central", "high")}
        for key, rate in rates.items()
    }
    timing["subtotal_sequential_seconds"] = {
        bound: (totals["simulator_seconds"][bound] + timing["compression_seconds"][bound]
                + timing["decompression_seconds"][bound])
        for bound in ("low", "central", "high")
    }
    environment = host(args.output.parent)
    document = {
        "schema_version": 1, "status": "feasibility_estimate_not_campaign_execution",
        "environment": environment,
        "campaign_main": {"jobs": sum(row["jobs"] for row in rows),
                          "offers": sum(row["offers"] for row in rows),
                          "offer_basis": rows[0]["offer_basis"], "bands": totals,
                          "bands_by_cell": rows, "sequential_timing": timing},
        "caps": {
            "stored_low_exceeds_current_available": totals["level1_bytes"]["low"] > environment["overlay_available_bytes"],
            "stored_low_exceeds_total_overlay": totals["level1_bytes"]["low"] > environment["overlay_total_bytes"],
            "largest_observed_baseline_stage_raw_bytes": max(a["raw_bytes"] for a in anchors.values()),
            "largest_observed_hsf_stage_raw_bytes": large_hsf["raw_bytes"],
        },
        "data": {"p25_verified_8x8": list(eight.values()), "baseline_16x16": anchors,
                 "hsf_supplementary": {"8x8_high": small_hsf, "16x16_exploratory": large_hsf},
                 "codec_l1_nanoseconds_per_raw_byte": rates, "codec_16x16_xy": supplemental,
                 "simulator_rss_source_cap06_kib": max(
                     run["peak_rss_kib_linux"] for case in cap["cases"] for run in case["process_observations"]),
                 "four_job_simulator_rss_at_observed_baseline_pilot_peak_kib": 4 * max(
                     [a["max_simulator_rss_kib"] for a in anchors.values()] +
                     [run["peak_rss_kib_linux"] for case in cap["cases"] for run in case["process_observations"]]),
                 "hashes": {"cap06": digest(args.cap06), "zstd": digest(args.zstd),
                            "extra_zstd": digest(args.extra_zstd),
                            "exact_counts": digest(args.exact_counts) if args.exact_counts else None}},
        "method": {
            "unit": "bytes; host seconds; counts. No device timing or physical resource inference.",
            "population": "Main protocol factorial only. Sensitivity, H-P1, H-S2 and differential repetitions excluded.",
            "anchors": "Five observed 8×8 maps per routing × endpoint load, all 32-byte uniform. "
                       "For 16×16 high load each mode is calibrated to its M0 observation. "
                       "Low-load bytes use the analytical relative hop/event count of the intact mesh, "
                       "while low-load time uses the maximum of 1 and the high-load per-offer timing scale.",
            "point": "Log-load interpolation of per-offer coefficients per map and route; equal workload "
                     "multiplicity across maps. Apply inferred 16×16 scales to the 8×8 map effects.",
            "bands": "Sensitivity envelope, not confidence intervals or guaranteed bounds. For each map "
                     "and mode, low=0.5×min(endpoint coefficients), high=2×max(endpoint coefficients). "
                     "Factors are explicit unmanaged stress assumptions for unmeasured packet sizes, "
                     "hotspot, seeds, intermediate queues and host variation. Factors are not fitted.",
            "compression": "L1 input-file Zstd 1.5.7 for storage samples; archived P2-5 raw SHA verified "
                           "by streaming decode. Production stdin streaming, hashing, fsync and manifests "
                           "need a separate end-to-end cost check.",
            "runtime": "Sequential simulator time plus L1 compression and one decode from per-byte rates. "
                       "Excludes generation, storage audit/hash, summaries, retry, scheduling, fsync and "
                       "retention jobs. Runtime under concurrent I/O is unknown; CPU quota does not imply 4× speedup.",
            "transient": "Process RSS peaks observed in a few pilots; no resource upper bound. Account for "
                         "Python/stager, filesystem cache and buffers independently. Keep one writer until "
                         "real integrated staging headroom is measured. Keep originals when validation fails.",
            "decision": "Do not authorize full retention on this overlay from these estimates. Require an "
                        "external durable, authorized, demonstrated zero-cost destination or a protocol/retention "
                        "decision signed before generation. VM recovery alone is not an archival strategy.",
        },
    }
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()

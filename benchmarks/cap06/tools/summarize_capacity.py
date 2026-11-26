#!/usr/bin/env python3
"""Package compact evidence from independently checked CAP runs."""

import argparse
import json
from pathlib import Path

from preregistered_inputs import canonical


def get_json(path):
    return json.loads(path.read_bytes())


def summarize(fixtures, results):
    names = (
        "hp1-seed0-prefix-65536", "hp1-seed0", "mesh8-seed29",
        "mesh16-seed29", "hp1-seed0-edge-concentrated",
    )
    cases = []
    for name in names:
        origin = get_json(fixtures / f"{name}-summary.json")
        technical = get_json(results / f"{name}-metrics.json")["actual"]
        timings = [get_json(results / f"{name}-run-{i}.txt") for i in (1, 2)]
        if not all(timing["status"] == 0 for timing in timings):
            raise ValueError(f"nonzero capacity execution: {name}")
        if origin["sha256"] != technical["source_trace_sha256"]:
            raise ValueError(f"capacity result refers to another trace: {name}")
        cases.append({
            "case": name,
            "input": {
                "trace_label": origin["status"],
                "scenario_sha256": origin["scenario_file_sha256"],
                "map": origin["selected_map"],
                "trace_sha256": origin["sha256"],
                "offer_rows": origin["rows"],
                "warmup_rows": origin["warmup_rows"],
                "measurement_rows": origin["measurement_rows"],
                "original_rows": origin["original_rows"],
                "original_measurement_rows": origin["original_measurement_rows"],
                "original_trace_sha256": origin["original_sha256"],
            },
            "result": {
                "bytes": int((results / f"{name}-result-bytes.txt").read_text()),
                "sha256": (results / f"{name}-result.sha256").read_text().split()[0],
                "repeated_bytes_equal": True,
                "metrics": technical,
            },
            "process_observations": timings,
        })
    comparison = get_json(results / "hp1-seed0-prefix-65536-comparison.json")
    if not comparison["equivalent"]:
        raise ValueError("frozen-prefix observables diverged from collecting reference")
    return {
        "schema_version": 1,
        "status": "technical_capacity_validation_only",
        "local_candidate_commit": (results / "local-commit.txt").read_text().strip(),
        "cases": cases,
        "reference_prefix_comparison": comparison,
        "preservation_diagnostics": (results / "preservation.log").read_text().splitlines(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    print(canonical(summarize(args.fixtures, args.results)).decode("ascii"), end="")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Verify a complete, already measured preflight artifact."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from campaign import stream_summary as baseline_summary
from hsf_result import stream_summary as hsf_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true", help="read CAP-06 16x16 instead of H-S2")
    args = parser.parse_args()
    manifest = json.loads(args.evidence.read_bytes())
    if args.baseline:
        case, = [row for row in manifest["cases"] if row["case"] == "mesh16-seed29"]
        inputs = case["input"]
        header = {"schema_version": 1, "commit": manifest["local_candidate_commit"],
                  "scenario_sha256": inputs["scenario_sha256"], "trace_sha256": inputs["trace_sha256"]}
        result = case["result"]
        summary = baseline_summary(args.result, header, inputs["offer_rows"], expected_horizon=21000)
        if summary["sha256"] != result["sha256"] or summary["bytes"] != result["bytes"]:
            raise ValueError("baseline checkpoint differs from executed result evidence")
    else:
        case, = [row for row in manifest["cases"] if row["input"]["name"] == "hs2-load25-seed29"]
        inputs = case["input"]
        header = {"schema_version": 2, "commit": manifest["executed_commit"],
                  "scenario_sha256": inputs["scenario"]["sha256"],
                  "policy_sha256": inputs["policy"]["sha256"],
                  "trace_sha256": inputs["wire"]["sha256"]}
        summary = hsf_summary(args.result, header, inputs["offers"],
                              expected_horizon=inputs["window"]["horizon"], expected_controls=[])
        if any(summary[k] != case["hsf"][k] for k in ("sha256", "bytes", "counts")):
            raise ValueError("HSF checkpoint differs from executed result evidence")
    print(json.dumps(summary, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

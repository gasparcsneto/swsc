#!/usr/bin/env python3
"""Compare the entire low-load H-S2 trace with the pre-existing API."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from parity import ROOT, canonical, collect_wire, digest_file, first_difference
from full_traces import as_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--streamed", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    prefix = "hs2-load01-seed00"
    args.out.mkdir()
    scenario = args.inputs / f"{prefix}.hsf.json"
    policy = args.inputs / f"{prefix}.policy.json"
    original = args.inputs / f"{prefix}.offers-v1.jsonl"
    trace = args.inputs / f"{prefix}.offers-v2.jsonl"
    wire = json.loads(policy.read_bytes())
    settings = wire["hsf"]
    case = as_case(json.loads(scenario.read_bytes()), original)
    del case["offer_mode"]
    case.update(profile="hsf", objects=wire["objects"],
                controls=settings["controls"], response_slots=settings["response_slots"],
                hsf={k: v for k, v in settings.items() if k not in {"controls", "response_slots"}})
    with trace.open("rb") as source:
        assert json.loads(source.readline()) == {"record": "header", "schema_version": 2}
        offers = []
        for i, line in enumerate(source):
            offer = json.loads(line)
            if offer.pop("id") != i:
                raise ValueError(f"noncontiguous trace at {i}")
            offers.append(offer)
    assert len(offers) == len(case["offers"]) == 6937
    assert all(all(b[k] == a[k] for k in ("cycle", "source", "destination", "bytes"))
               for a, b in zip(case["offers"], offers))
    case["offers"] = offers
    fixture = args.out / "collector-input.json"
    fixture.write_bytes(canonical(case))
    collected = args.out / "collector-output.json"
    measurement = args.out / "collector-measurement.json"
    measure = ROOT / "benchmarks/cap06/tools/measure_run.py"
    with fixture.open("rb") as source, collected.open("wb") as target, measurement.open("wb") as log:
        subprocess.run([sys.executable, measure, args.adapter.resolve()], check=True,
                       stdin=source, stdout=target, stderr=log)
    primary = json.loads(collected.read_bytes())
    candidate = collect_wire(args.streamed, (scenario, policy, trace), case, args.revision)
    if primary != candidate:
        mismatch = first_difference(primary, candidate)
        (args.out / "difference.json").write_bytes(canonical(mismatch))
        raise ValueError(f"collector and streaming traces differ: {mismatch}")
    result = {"schema_version": 1, "profile": prefix, "offers": len(offers),
              "events": len(primary["engine"]["events"]), "commits": len(primary["commits"]),
              "collector_output_sha256": digest_file(collected),
              "collector_output_bytes": collected.stat().st_size,
              "streamed_output_sha256": digest_file(args.streamed),
              "streamed_output_bytes": args.streamed.stat().st_size,
              "source_trace_sha256": digest_file(original),
              "wire_trace_sha256": digest_file(trace),
              "collector_process": json.loads(measurement.read_bytes())}
    (args.out / "parity.json").write_bytes(canonical(result))
    print(f"Low load: {result['offers']} exact IDs, {result['events']} exact events, "
          f"{result['commits']} exact commits.")


if __name__ == "__main__":
    main()

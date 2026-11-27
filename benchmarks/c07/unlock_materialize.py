#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

repo, inputs_path, scratch, generator, executable = map(Path, sys.argv[1:])
repo, scratch = repo.resolve(), scratch.resolve()
sys.path.insert(0, str(repo / "benchmarks/c07"))
import hs2_all_projections as h
import hs2_projection as verify
import input_pins as pins

def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

start = time.monotonic()
catalogue = json.loads(inputs_path.read_bytes())
traces = catalogue["trace_groups"]
assert len(traces) == 1110
name, pin = max(((k, v) for k, v in traces.items() if k.startswith("mesh-")),
                key=lambda item: item[1]["trace_bytes"])
representative = next(k for k, v in sorted(catalogue["runs"].items()) if k.startswith("primary-")
                      and v["trace_group"] == name)
with tempfile.TemporaryDirectory(dir=scratch, prefix="c07-bounded-trace-") as path:
    work = Path(path)
    trace = work / "max-frozen-input.jsonl"
    h.stage_trace(str(generator), name, trace, pin)
    assert file_hash(trace) == pin["trace_sha256"]
    scenario = work / "scenario.json"
    h.stage_file(scenario, pins.build(representative)[0], catalogue["runs"][representative]["scenario_sha256"])
    subprocess.run([str(executable), "validate", "--scenario", str(scenario)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    result = {
        "trace_group": name, "trace_bytes": trace.stat().st_size,
        "trace_offers": pin["offered"], "trace_sha256": pin["trace_sha256"],
        "scenario": representative, "scenario_sha256": file_hash(scenario),
        "allocated_workspace_bytes": sum(p.stat().st_blocks * 512 for p in work.iterdir()),
        "scenario_validation_only": True,
    }

control = "hs2-load25-seed29"
expected = json.loads((repo / "benchmarks/c07/hs2-all-projections-v1.json").read_bytes())
pair = next(r for r in expected["pairs"] if r["name"] == control)
manifest, candidates = h.load_plan(scratch)
counts, anchors = verify.frozen_inputs()
historic = {row["name"]: row for row in
            json.loads((repo / "benchmarks/c07/hs2-projection-controls.json").read_bytes())["controls"]}
recovered, (logical, allocated) = h.verify_pair(
    str(generator), scratch, candidates[pair["baseline_run_id"]], candidates[pair["hsf_run_id"]],
    pair["load_numerator"], pair["traffic_seed"], counts, traces, anchors, historic,
    pins.inputs.canonical(pins.policy(64)),
)
assert recovered == {k: v for k, v in pair.items() if k != "candidate_binding_sha256"}
print(json.dumps({"largest_input_sample": result, "hs2_pair_sample": recovered,
                  "hs2_staged_logical_bytes": logical, "hs2_staged_allocated_bytes": allocated,
                  "generator_sha256": file_hash(generator), "simulator_sha256": file_hash(executable),
                  "campaign_started": False, "local_materialization_only": True,
                  "elapsed_seconds": round(time.monotonic() - start, 3)}, sort_keys=True))

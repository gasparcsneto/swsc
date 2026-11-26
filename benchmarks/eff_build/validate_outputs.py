#!/usr/bin/env python3
"""Compare outputs of the two audited binaries on fixed baseline and HSF inputs."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

COMMIT = "9521bde0b95cb977766ee38d4fd1dd631606b60d"
BUILD_MANIFEST = "202bdef11f78308472037726cfa458e20b56c5cd16a4f5b026e07506db47c284"
SCENARIO_BLOB = "e32e19e37e74e154a13dabb235f81c658c4cacd6"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def record(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def fixtures(scenario):
    scenario["traffic"].update(traffic_seed=7, fault_seed=11, attempt_limit=2)
    scenario["timing"].update(duration_cycles=14, drain_cycles=2)
    baseline = [{"record": "header", "schema_version": 1}]
    baseline.extend({"id": i, "cycle": cycle, "source": 0, "destination": 0, "bytes": 32}
                    for i, cycle in enumerate((0, 8)))
    hsf = [{"record": "header", "schema_version": 2}]
    hsf.extend({
        "id": i, "cycle": cycle, "ingress": 0, "destination": 0, "bytes": 32,
        "response_bytes": 32, "operation": {"object": 1, "offset": 0, "size": 8, "command": op},
    } for i, (cycle, op) in enumerate(((0, {"type": "write", "value": 17}), (8, {"type": "read"}))))
    policy = {
        "schema_version": 1, "objects": [{"id": 1, "owner": 0, "size_bytes": 8, "initial_value": 0}],
        "hsf": {
            "initial_epoch": 0, "contexts_per_destination": 1, "replay_window": 4,
            "contexts": [{"id": 0, "source": 0, "domain": 1, "generation": 0, "destinations": [0]}],
            "rules": [
                {"domain": 1, "object": 1, "operation": operation,
                 "start_byte": 0, "end_byte": 8, "start_epoch": 0, "end_epoch": 1}
                for operation in ("write", "read")
            ], "controls": [], "response_slots": 1,
        },
    }
    return {
        "scenario": canonical(scenario), "baseline": b"".join(map(canonical, baseline)),
        "hsf": b"".join(map(canonical, hsf)), "policy": canonical(policy),
    }


def compare(binary_a, binary_b, manifest, scenario):
    binary_a, binary_b = [path.resolve(strict=True) for path in (binary_a, binary_b)]
    a_bytes, b_bytes = binary_a.read_bytes(), binary_b.read_bytes()
    binary = record(a_bytes)
    expected = {"bytes": manifest["binary"]["bytes"], "sha256": manifest["binary"]["sha256"]}
    if a_bytes != b_bytes or binary != expected or manifest["source_commit"] != COMMIT:
        raise ValueError("binary comparison disagrees with the pinned source and binary")
    inputs = fixtures(scenario)
    results = {}
    with tempfile.TemporaryDirectory(prefix="swsc-build-outputs-") as directory:
        root = Path(directory)
        for name, raw in inputs.items():
            (root / name).write_bytes(raw)
        for profile, command in (("baseline", "stream"), ("hsf", "hsf-stream")):
            outputs = []
            for label, executable in (("a", binary_a), ("b", binary_b)):
                out = root / f"{profile}-{label}.jsonl"
                args = [executable, command, "--scenario", root / "scenario", "--trace", root / profile,
                        "--trace-sha256", record(inputs[profile])["sha256"], "--commit", COMMIT, "--output", out]
                if profile == "hsf":
                    args.extend(("--policy", root / "policy"))
                subprocess.run(args, check=True, timeout=30)
                outputs.append(out.read_bytes())
            if outputs[0] != outputs[1]:
                raise ValueError(f"{profile} outputs differ")
            rows = [json.loads(row) for row in outputs[0].splitlines()]
            if rows[0]["commit"] != COMMIT:
                raise ValueError("unexpected result provenance")
            footer = rows[-1]
            if profile == "baseline":
                if footer["counts"]["delivered"] != 2:
                    raise ValueError("baseline fixture did not deliver both requests")
            else:
                for kind in ("commit", "confirmation"):
                    if sum(row["record"] == kind for row in rows) != 2:
                        raise ValueError("HSF fixture did not commit and confirm both operations")
            results[profile] = {"result": record(outputs[0]), "footer": footer}
    return {"schema_version": 1, "source_commit": COMMIT, "binary": binary,
            "inputs": {name: record(raw) for name, raw in inputs.items()}, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary_a", type=Path)
    parser.add_argument("binary_b", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--scenario", type=Path, required=True)
    args = parser.parse_args()
    manifest = args.manifest.read_bytes()
    scenario = args.scenario.read_bytes()
    scenario_blob = hashlib.sha1(f"blob {len(scenario)}\0".encode("ascii") + scenario).hexdigest()
    if record(manifest)["sha256"] != BUILD_MANIFEST or scenario_blob != SCENARIO_BLOB:
        parser.exit(1, "manifest or fixture differs from the pinned reference\n")
    result = compare(args.binary_a, args.binary_b, json.loads(manifest), json.loads(scenario))
    print(canonical(result).decode(), end="")


if __name__ == "__main__":
    main()

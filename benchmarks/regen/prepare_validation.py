#!/usr/bin/env python3
"""Materialize and pin REGEN controls from previously published evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE_CASES = (
    ("hp1-seed0-prefix-65536", "hp1-seed0", "edge-dispersed-5", 65536),
    ("hp1-seed0", "hp1-seed0", "edge-dispersed-5", None),
    ("mesh8-seed29", "mesh8-seed29", "M0", None),
    ("mesh16-seed29", "mesh16-seed29", "M0", None),
)
HSF_CASES = ("hs2-load25-seed29", "exploratory-mesh16-load25-seed29")
SOURCE_COMMITS = {
    "baseline": "7cc3216577f02bb0f730094691a900b7a2bfcbb2",
    "hsf": "e1b33e333691e0c06fbe736e64b64512124dbeed",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode())


def check(path, expected):
    if digest(path) != expected:
        raise ValueError(f"bytes disagree with the published evidence: {path}")


def provenance(profile, source, binary, wire_commit, anchors):
    closure = {x.name: x for x in (source / "Cargo.toml", source / "Cargo.lock", source / "rust-toolchain.toml")}
    closure.update({x.relative_to(source).as_posix(): x for x in (source / "src").rglob("*") if x.is_file()})
    attested = anchors[profile]
    if attested["source_commit"] != SOURCE_COMMITS[profile]:
        raise ValueError(f"{profile}: anchor revision disagrees with the published commit")
    if set(closure) != set(attested["git_blobs"]):
        raise ValueError(f"{profile}: build closure disagrees with the published Git tree")
    for name, path in closure.items():
        result = subprocess.check_output(["git", "hash-object", path], text=True).strip()
        if result != attested["git_blobs"][name]:
            raise ValueError(f"{profile}: published Git blob differs at {name}")
    return {
        "source_commit": SOURCE_COMMITS[profile],
        "wire_commit": wire_commit,
        "binary_sha256": digest(binary),
        "rustc_vv": subprocess.check_output(["rustc", "-Vv"], cwd=source, text=True).strip(),
        "cargo_version": subprocess.check_output(["cargo", "-V"], cwd=source, text=True).strip(),
        "source_files": {name: digest(path) for name, path in closure.items()},
    }


def attestations(bundle, anchors):
    result = {}
    for profile, anchor in anchors.items():
        path = bundle / f"{profile}.source-attestation.json"
        write(path, {"schema_version": 1, "source_commit": anchor["source_commit"],
                     "blobs": anchor["git_blobs"]})
        result[profile] = {"path": path.name, "sha256": digest(path)}
    return result


def spec(case, profile, bundle, scenario, trace, policy, proven, horizon, offered, label, evidence):
    config = read(scenario)
    traffic = config["traffic"]

    def pin(path):
        return {"path": path.relative_to(bundle).as_posix(), "sha256": digest(path)} if path else None

    return {
        "schema_version": 1, "id": case, "profile": profile,
        "provenance": proven,
        "inputs": {"scenario": pin(scenario), "trace": pin(trace), "policy": pin(policy)},
        "experiment": {
            "traffic_seed": traffic["traffic_seed"], "fault_seed": traffic["fault_seed"],
            "generator": {"algorithm": traffic["algorithm"], "version": traffic["algorithm_version"]},
            "horizon": horizon, "offered": offered, "measurement": [1000, 11000],
            "header_bytes": 16, "classification": label, "source_evidence": evidence,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--inputs-only", action="store_true",
                        help="restore inputs without asserting access to historical results")
    parser.add_argument("--cap-originals", type=Path)
    parser.add_argument("--hsf-originals-root", type=Path)
    for profile in SOURCE_COMMITS:
        parser.add_argument(f"--{profile}-source", type=Path, required=True)
        parser.add_argument(f"--{profile}-binary", type=Path, required=True)
    args = parser.parse_args()
    if not args.inputs_only and (args.cap_originals is None or args.hsf_originals_root is None):
        parser.error("historical validation requires both original-result roots")
    bundle = args.out.resolve()
    bundle.mkdir(mode=0o700)
    baseline_meta = read(ROOT / "benchmarks/cap06/evidence/capacity-v1.json")
    hsf_meta = read(ROOT / "benchmarks/hsf_cap/records/results.json")
    anchors = read(Path(__file__).with_name("source-anchors.json"))
    baseline = provenance("baseline", args.baseline_source.resolve(), args.baseline_binary.resolve(),
                          baseline_meta["local_candidate_commit"], anchors)
    hsf = provenance("hsf", args.hsf_source.resolve(), args.hsf_binary.resolve(),
                     hsf_meta["executed_commit"], anchors)
    index = []
    for name, profile, fault, prefix in BASE_CASES:
        row, = [r for r in baseline_meta["cases"] if r["case"] == name]
        scenario = bundle / f"{name}.scenario.json"
        trace = bundle / f"{name}.offers.jsonl"
        command = [
            sys.executable, ROOT / "benchmarks/cap06/tools/preregistered_inputs.py", profile,
            "--map", fault, "--scenario", scenario, "--trace", trace,
        ]
        if prefix is not None:
            command += ["--prefix", str(prefix)]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        check(trace, row["input"]["trace_sha256"])
        check(scenario, row["input"]["scenario_sha256"])
        original = None if args.inputs_only else args.cap_originals / f"{name}-result.jsonl"
        value = spec(name, "baseline", bundle, scenario, trace, None, baseline, 21000,
                     row["input"]["offer_rows"], row["input"]["trace_label"],
                     "benchmarks/cap06/evidence/capacity-v1.json")
        index.append((value, original, row["result"]["sha256"]))

    generated = bundle / "hsf-inputs"
    subprocess.run([sys.executable, ROOT / "benchmarks/hsf_cap/prepare.py", "--out",
                    generated, "--exploratory"], check=True)
    for name in HSF_CASES:
        row, = [r for r in hsf_meta["cases"] if r["input"]["name"] == name]
        inputs = row["input"]
        if hsf["binary_sha256"] != row["binary_sha256"]:
            raise ValueError(f"{name}: HSF executable digest disagrees with its measurement record")
        scenario, trace, policy = [
            generated / inputs[key]["path"] for key in ("scenario", "wire", "policy")
        ]
        for file, key in zip((scenario, trace, policy), ("scenario", "wire", "policy"), strict=True):
            check(file, inputs[key]["sha256"])
        original = (None if args.inputs_only else
                    args.hsf_originals_root / f"hsf-exact-{name}" / "hsf-1.jsonl")
        value = spec(name, "hsf", bundle, scenario, trace, policy, hsf,
                     inputs["window"]["horizon"], inputs["offers"], inputs["status"],
                     "benchmarks/hsf_cap/records/results.json")
        index.append((value, original, row["hsf"]["sha256"]))

    cases = []
    for value, original, expected in index:
        if original is not None:
            check(original, expected)
        spec_path = bundle / f"{value['id']}.spec.json"
        write(spec_path, value)
        cases.append({"id": value["id"], "profile": value["profile"],
                      "spec": spec_path.name,
                      "original": str(original.resolve()) if original is not None else None,
                      "original_sha256": expected})
    write(bundle / "validation-inputs.json",
          {"schema_version": 1, "source_attestations": attestations(bundle, anchors), "cases": cases})
    return 0


if __name__ == "__main__":
    sys.exit(main())

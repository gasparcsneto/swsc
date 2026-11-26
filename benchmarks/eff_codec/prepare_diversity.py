#!/usr/bin/env python3
"""Generate bounded SWSC codec controls outside the campaign."""

import argparse
import hashlib
from itertools import takewhile
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cap06/tools"))
from preregistered_inputs import Profile, canonical, maps, offers, scenario_for

DURATION = 512
DRAIN = 512
CASES = (
    (8, "M0", "uniform", 1, 32, "xy", 3),
    (8, "M1", "hotspot", 5, 128, "up_down", 7),
    (8, "M2", "uniform", 10, 128, "xy", 9),
    (8, "M3", "hotspot", 25, 32, "up_down", 15),
    (8, "M4", "hotspot", 25, 128, "xy", 23),
    (16, "M3", "uniform", 5, 32, "up_down", 29),
)


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(root, binary, revision):
    root.mkdir()
    records = []
    for n, fault, pattern, load, packet, routing, seed in CASES:
        case = f"eff-{n}-{fault}-{pattern}-{load}-{packet}-{routing}-{seed}"
        profile = Profile(n, seed, load, 0, 0, packet_bytes=packet)
        declaration, = (entry for entry in maps(profile) if entry["id"] == fault)
        config = scenario_for(profile, pattern, declaration)
        config["routing"] = routing
        config["timing"].update(duration_cycles=DURATION, drain_cycles=DRAIN)
        offer_file = root / (case + ".offers.jsonl")
        scenario_file = root / (case + ".scenario.json")
        result_file = root / (case + ".result.jsonl")
        count = 0
        with offer_file.open("xb") as out:
            out.write(canonical({"record": "header", "schema_version": 1}))
            for row in takewhile(lambda row: row["cycle"] < DURATION, offers(profile, pattern)):
                out.write(canonical(row))
                count += 1
        config["traffic"]["attempt_limit"] = count
        scenario_file.write_bytes(canonical(config))
        trace_sha256 = digest(offer_file)
        subprocess.run(
            [binary, "stream", "--scenario", scenario_file, "--trace", offer_file,
             "--trace-sha256", trace_sha256, "--commit", revision, "--output", result_file],
            check=True, stdout=subprocess.DEVNULL,
        )
        records.append({
            "id": case, "classification": "codec_technical_control", "geometry": n,
            "map": fault, "pattern": pattern, "load_numerator": load, "load_denominator": 100,
            "packet_bytes": packet, "routing": routing, "traffic_seed": seed, "fault_seed": seed,
            "offer_cycles": DURATION, "drain_cycles": DRAIN, "offers": count,
            "scenario_sha256": digest(scenario_file), "trace_sha256": trace_sha256,
            "result": result_file.name, "result_sha256": digest(result_file),
        })
    index = {
        "schema_version": 1, "binary_sha256": digest(binary), "commit": revision,
        "cases": records,
    }
    (root / "diversity.json").write_text(json.dumps(index, sort_keys=True, indent=2) + "\n")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    prepare(args.out, args.binary.resolve(), args.commit)


if __name__ == "__main__":
    main()

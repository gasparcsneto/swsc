#!/usr/bin/env python3
"""Project frozen SWSC protocol offers into the H-S2 write-only wire fixture."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cap06" / "tools"))
import preregistered_inputs as protocol

CASES = {
    "hs2-load01-seed00": (
        protocol.Profile(8, 0, 1, 6_937, 623),
        "0933c395355b8b516691f657d190a0219d4d48dc1dea25e1537d2b5795e2511c",
        "pre_registered_m0_xy",
    ),
    "hs2-load25-seed29": (
        protocol.PROFILES["mesh8-seed29"],
        "1c4d7c54bab788a09c23d5ffdc825ab92630ca3544609503ca8c3981ceb32c73",
        "pre_registered_m0_xy",
    ),
    "exploratory-mesh16-load25-seed29": (
        protocol.PROFILES["mesh16-seed29"],
        "a56d2ed0dce349456a16a0b3ad9a68e8063b492509fd94ed522681122250cf29",
        "exploratory_outside_hs2",
    ),
}
DOMAIN = 1
PAYLOAD_BYTES = 16
REPLAY_WINDOW = 64


def write_json(path, document):
    raw = protocol.canonical(document)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def write_operation(destination, attempt):
    return {"object": destination, "offset": 0, "size": PAYLOAD_BYTES,
            "command": {"type": "write", "value": attempt}}


def policy(tiles):
    return {
        "schema_version": 1,
        "objects": [{"id": tile, "owner": tile, "size_bytes": PAYLOAD_BYTES, "initial_value": 0}
                    for tile in range(tiles)],
        "hsf": {
            "initial_epoch": 0,
            "contexts_per_destination": tiles,
            "replay_window": REPLAY_WINDOW,
            "contexts": [{"id": tile, "source": tile, "domain": DOMAIN, "generation": 0,
                          "destinations": [other for other in range(tiles) if other != tile]}
                         for tile in range(tiles)],
            "rules": [{"domain": DOMAIN, "object": tile, "operation": "write",
                       "start_byte": 0, "end_byte": PAYLOAD_BYTES, "start_epoch": 0, "end_epoch": 1}
                      for tile in range(tiles)],
            "controls": [],
            "response_slots": None,
        },
    }


def enrich(original, destination):
    wire_digest = hashlib.sha256()
    with original.open("rb") as source, destination.open("wb") as wire:
        header = json.loads(source.readline())
        if header != {"record": "header", "schema_version": 1}:
            raise ValueError("protocol trace header differs from v1")
        row = protocol.canonical({"record": "header", "schema_version": 2})
        wire.write(row)
        wire_digest.update(row)
        count = 0
        for attempt, raw in enumerate(source):
            offer = json.loads(raw)
            if offer["id"] != attempt or offer["bytes"] != 2 * PAYLOAD_BYTES:
                raise ValueError(f"unexpected protocol offer at ID {attempt}")
            row = protocol.canonical({
                **offer,
                "ingress": offer["source"],
                "operation": write_operation(offer["destination"], attempt),
                "response_bytes": None,
            })
            wire.write(row)
            wire_digest.update(row)
            count += 1
    return wire_digest.hexdigest(), count


def prepare(out, name):
    profile, expected_sha, label = CASES[name]
    original_name = f"{name}.offers-v1.jsonl"
    wire_name = f"{name}.offers-v2.jsonl"
    baseline_name = f"{name}.baseline.json"
    scenario_name = f"{name}.hsf.json"
    policy_name = f"{name}.policy.json"
    protocol.PROFILES[name] = profile
    summary = protocol.write_trace(name, "uniform", out / original_name, None)
    if summary["sha256"] != expected_sha:
        raise ValueError(f"{name}: frozen v1 offer digest mismatch")
    wire_sha, count = enrich(out / original_name, out / wire_name)
    if count != summary["rows"]:
        raise ValueError("wire coverage differs from protocol offer count")

    m0 = next(item for item in protocol.maps(profile) if item["id"] == "M0")
    scenario = protocol.scenario_for(profile, "uniform", m0)
    scenario["routing"] = "xy"
    baseline = write_json(out / baseline_name, scenario)
    scenario["timing"].update(ingress_cycles=1, service_cycles=2)
    protected = write_json(out / scenario_name, scenario)
    policy_sha = write_json(out / policy_name, policy(profile.n ** 2))
    return {
        "name": name, "status": label, "profile": summary["parameters"],
        "map": "M0", "routing": "xy", "offers": count,
        "warmup_offers": summary["warmup_rows"], "measurement_offers": summary["measurement_rows"],
        "window": summary["window"],
        "original": {"path": original_name, "sha256": expected_sha},
        "wire": {"path": wire_name, "sha256": wire_sha},
        "baseline": {"path": baseline_name, "sha256": baseline},
        "scenario": {"path": scenario_name, "sha256": protected},
        "policy": {"path": policy_name, "sha256": policy_sha},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--exploratory", action="store_true", help="also prepare the optional 16×16 case")
    args = parser.parse_args()
    args.out.mkdir()
    cases = [prepare(args.out, name) for name in CASES
             if args.exploratory or not name.startswith("exploratory-")]
    write_json(args.out / "inputs.json", {"schema_version": 1, "cases": cases})


if __name__ == "__main__":
    main()

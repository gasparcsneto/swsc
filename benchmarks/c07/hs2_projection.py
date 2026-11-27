#!/usr/bin/env python3
"""Verify the pinned C07 H-S2 input projection without running the simulator."""

import argparse
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
import sys

from freeze import COUNTS, FREEZE_PATH, LOADS, ROOT, SEEDS, count_table, inputs, require
import regen

sys.path.insert(0, str(ROOT))
from benchmarks.hsf_cap import prepare


FREEZE_SHA256 = "45fa6f84cb8247f613f055551b9ec3e8b5efdebd42366a3c59248ffca7bf6283"
BASELINE_SOURCE = "benchmarks/cap06/tools/preregistered_inputs.py"
HSF_SOURCE = "benchmarks/hsf_cap/prepare.py"
HISTORICAL_INPUTS = "benchmarks/hsf_cap/records/inputs.json"
SOURCE_PINS = (COUNTS, BASELINE_SOURCE, HSF_SOURCE, "tools/regen.py")
SIDE = 8
PACKET_BYTES = 32
MAX_TRACE_LINE = 1024
PIN_FIELDS = {"original", "wire", "baseline", "scenario", "policy"}
PROFILE_FIELDS = {"n", "seed", "load", "expected_offered", "expected_warmup", "h_p1", "packet_bytes"}
OFFER_FIELDS = ("id", "cycle", "source", "destination", "bytes")
PROJECTION_DOMAIN = b"SWSC C07 H-S2 offer projection v1\n"
PROJECTION_FORMAT = "swsc-c07-hs2-canonical-tuples-v1"


def pinned_raw(path, expected, label):
    require(regen.hex_value(expected), f"invalid {label} SHA-256")
    raw = regen.read_small(path, regen.MAX_INPUT_METADATA)
    require(sha256(raw).hexdigest() == expected, f"{label} SHA-256 mismatch")
    return raw


def frozen_inputs():
    raw = pinned_raw(FREEZE_PATH, FREEZE_SHA256, "C07 freeze")
    freeze = regen.json_object(raw)
    for name in SOURCE_PINS:
        regen.match_file(ROOT / name, freeze["source_pins_sha256"][name], name)
    historical = pinned_raw(ROOT / HISTORICAL_INPUTS, freeze["source_pins_sha256"][HISTORICAL_INPUTS],
                            "historical H-S2 inputs")
    anchors = {case["name"]: case for case in regen.json_object(historical)["cases"]
               if case["status"] == "pre_registered_m0_xy"}
    return count_table(), anchors


def profile_for(case, counts):
    profile = case["profile"]
    regen.shape(profile, PROFILE_FIELDS, "H-S2 profile")
    require(
        regen.plain_uint(profile["seed"], len(SEEDS))
        and type(profile["load"]) is int and profile["load"] in LOADS
        and type(profile["n"]) is int and profile["n"] == SIDE
        and type(profile["packet_bytes"]) is int and profile["packet_bytes"] == PACKET_BYTES
        and profile["h_p1"] is False,
        "expected H-S2 geometry, size, load and seed",
    )
    seed, load = profile["seed"], profile["load"]
    require(case["name"] == f"hs2-load{load:02d}-seed{seed:02d}", "invalid H-S2 case identity")
    require(case["status"] == "pre_registered_m0_xy" and case["map"] == "M0" and case["routing"] == "xy",
            "expected preregistered M0 with XY routing")
    expected = counts[SIDE, load, seed]
    for observed, field in (
        (case["offers"], "offered"), (case["warmup_offers"], "warmup_offered"),
        (case["measurement_offers"], "cohort_offered"), (profile["expected_offered"], "offered"),
        (profile["expected_warmup"], "warmup_offered"),
    ):
        require(type(observed) is int and observed == expected[field], "H-S2 offer counts differ from C07")
    window = {"warmup_end": inputs.WARM_END, "offers_end": inputs.OFFER_END, "horizon": inputs.HORIZON}
    require(inputs.canonical(case["window"]) == inputs.canonical(window), "H-S2 window differs from C07")
    return inputs.Profile(**profile)


def verify_configurations(paths, pins, profile):
    intact = next(item for item in inputs.maps(profile) if item["id"] == "M0")
    baseline = inputs.scenario_for(profile, "uniform", intact)
    baseline["routing"] = "xy"
    expected = {
        "baseline": baseline,
        "scenario": {**baseline, "timing": {**baseline["timing"], "ingress_cycles": 1, "service_cycles": 2}},
        "policy": prepare.policy(SIDE * SIDE),
    }
    for key, configuration in expected.items():
        raw = pinned_raw(paths[key], pins[key], key)
        require(raw == inputs.canonical(configuration), f"H-S2 {key} differs from its canonical envelope")


def trace_rows(handle, schema, digest):
    header = handle.readline(MAX_TRACE_LINE + 1)
    require(header == inputs.canonical({"record": "header", "schema_version": schema}),
            f"invalid H-S2 trace v{schema} header")
    digest.update(header)
    while raw := handle.readline(MAX_TRACE_LINE + 1):
        require(len(raw) <= MAX_TRACE_LINE and raw.endswith(b"\n"), "overlong or unterminated H-S2 offer")
        digest.update(raw)
        yield raw


def verify_traces(paths, pins, profile):
    baseline_digest, protected_digest = sha256(), sha256()
    projection = sha256(PROJECTION_DOMAIN)
    previous = (-1, -1)
    count = warmup = 0
    with regen.regular(paths["original"]) as baseline, regen.regular(paths["wire"]) as protected:
        rows = zip_longest(
            trace_rows(baseline, 1, baseline_digest), trace_rows(protected, 2, protected_digest),
        )
        for attempt, (left, right) in enumerate(rows):
            require(left is not None and right is not None, f"H-S2 trace coverage differs at offer {attempt}")
            require(attempt < profile.expected_offered, "H-S2 trace exceeds the pinned offer count")
            offer = regen.json_object(left)
            regen.shape(offer, OFFER_FIELDS, "baseline offer")
            require(
                regen.plain_uint(offer["id"]) and offer["id"] == attempt
                and regen.plain_uint(offer["cycle"], inputs.OFFER_END)
                and regen.plain_uint(offer["source"], SIDE * SIDE)
                and regen.plain_uint(offer["destination"], SIDE * SIDE)
                and offer["source"] != offer["destination"]
                and type(offer["bytes"]) is int and offer["bytes"] == PACKET_BYTES,
                f"invalid H-S2 baseline offer at ID {attempt}",
            )
            position = (offer["cycle"], offer["source"])
            require(position > previous, f"H-S2 baseline offers out of order at ID {attempt}")
            require(left == inputs.canonical(offer), f"noncanonical H-S2 baseline offer at ID {attempt}")
            previous = position
            expected_wire = {
                **offer, "ingress": offer["source"],
                "operation": prepare.write_operation(offer["destination"], attempt),
                "response_bytes": None,
            }
            require(right == inputs.canonical(expected_wire), f"H-S2 wire projection differs at offer {attempt}")
            projection.update(inputs.canonical([offer[key] for key in OFFER_FIELDS]))
            count += 1
            warmup += int(offer["cycle"] < inputs.WARM_END)
    require(baseline_digest.hexdigest() == pins["original"], "baseline trace SHA-256 mismatch")
    require(protected_digest.hexdigest() == pins["wire"], "HSF trace SHA-256 mismatch")
    require(count == profile.expected_offered and warmup == profile.expected_warmup,
            "H-S2 trace counts differ from C07")
    return {
        "format": PROJECTION_FORMAT, "fields": list(OFFER_FIELDS), "sha256": projection.hexdigest(),
        "offers": count, "warmup_offers": warmup, "measurement_offers": count - warmup,
    }


def verify_case(case, bundle, counts):
    regen.shape(case, PIN_FIELDS | {
        "name", "status", "profile", "map", "routing", "offers", "warmup_offers",
        "measurement_offers", "window",
    }, "H-S2 input case")
    profile = profile_for(case, counts)
    bundle = regen.safe_path(bundle, directory=True)
    paths, pins = {}, {}
    for key in sorted(PIN_FIELDS):
        entry = case[key]
        regen.shape(entry, {"path", "sha256"}, key)
        require(regen.hex_value(entry["sha256"]), f"invalid {key} SHA-256")
        pins[key] = entry["sha256"]
        paths[key] = regen.child(bundle, entry["path"])
    verify_configurations(paths, pins, profile)
    projection = verify_traces(paths, pins, profile)
    return {
        "schema_version": 1,
        "qualification": "verified_input_projection",
        "name": case["name"],
        "map": "M0", "routing": "xy",
        "profile": case["profile"],
        "window": case["window"],
        "trace_sha256": {"baseline_v1": pins["original"], "hsf_v2": pins["wire"]},
        "scenario_sha256": {"baseline": pins["baseline"], "hsf": pins["scenario"]},
        "policy_sha256": pins["policy"],
        "projection": projection,
    }


def verify(manifest_path, manifest_sha256, bundle, name):
    counts, anchors = frozen_inputs()
    raw = pinned_raw(manifest_path, manifest_sha256, "H-S2 input manifest")
    manifest = regen.json_object(raw)
    regen.shape(manifest, {"schema_version", "cases"}, "H-S2 input manifest")
    require(
        regen.plain_uint(manifest["schema_version"]) and manifest["schema_version"] == 1
        and isinstance(manifest["cases"], list)
        and all(isinstance(case, dict) and isinstance(case.get("name"), str) for case in manifest["cases"]),
        "invalid H-S2 input manifest",
    )
    names = [case["name"] for case in manifest["cases"]]
    require(len(set(names)) == len(names), "duplicate case in H-S2 input manifest")
    selected = next((case for case in manifest["cases"] if name == case["name"]), None)
    require(selected is not None, "case missing from H-S2 input manifest")
    if name in anchors:
        require(inputs.canonical(selected) == inputs.canonical(anchors[name]),
                "historical H-S2 control differs from frozen inputs")
    return {
        **verify_case(selected, bundle, counts),
        "freeze_sha256": FREEZE_SHA256,
        "inputs_manifest_sha256": manifest_sha256,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--inputs-sha256", required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--case", required=True)
    args = parser.parse_args()
    try:
        receipt = verify(args.inputs, args.inputs_sha256, args.bundle, args.case)
    except (KeyError, OSError, ValueError) as error:
        print(f"H-S2 verification failed: {error}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(inputs.canonical(receipt))
    return 0


if __name__ == "__main__":
    sys.exit(main())

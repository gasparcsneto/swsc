#!/usr/bin/env python3
"""Verify output identity, packet accounting, and H-S2 write effects."""

import argparse
from array import array
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from prepare import PAYLOAD_BYTES, write_operation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "verification"))
from full_traces import EventLedger

UNSET = (1 << 64) - 1


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def input_path(directory, record):
    path = directory / record["path"]
    if file_digest(path) != record["sha256"]:
        raise ValueError(f"hash differs from frozen manifest: {path}")
    return path


def load_inputs(directory, case, protected):
    original = input_path(directory, case["original"])
    input_path(directory, case["scenario" if protected else "baseline"])
    wire = input_path(directory, case["wire"]) if protected else None
    if protected:
        input_path(directory, case["policy"])
    cycles, destinations = array("Q"), array("Q")
    with original.open("rb") as pristine:
        if json.loads(pristine.readline()) != {"record": "header", "schema_version": 1}:
            raise ValueError("invalid original header")
        for attempt, raw in enumerate(pristine):
            row = json.loads(raw)
            if row["id"] != attempt or row["bytes"] != 32:
                raise ValueError(f"invalid original ID or size at {attempt}")
            cycles.append(row["cycle"])
            destinations.append(row["destination"])
    if len(cycles) != case["offers"]:
        raise ValueError("original cardinality differs from frozen manifest")
    if wire is not None:
        verify_projection(original, wire)
    return cycles, destinations


def verify_projection(original, wire):
    with original.open("rb") as pristine, wire.open("rb") as projected:
        pristine.readline()
        if json.loads(projected.readline()) != {"record": "header", "schema_version": 2}:
            raise ValueError("invalid projected header")
        for raw in pristine:
            offer = json.loads(raw)
            expected = {**offer, "ingress": offer["source"], "response_bytes": None,
                        "operation": write_operation(offer["destination"], offer["id"])}
            if json.loads(projected.readline()) != expected:
                raise ValueError(f"wire projection differs at ID {offer['id']}")
        if projected.readline():
            raise ValueError("projection contains extra offers")


def read_case(directory, name):
    cases = json.loads((directory / "inputs.json").read_bytes())["cases"]
    matches = [case for case in cases if case["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one manifest entry for {name}")
    return matches[0]


def check_result(path, directory, case, mode, revision):
    protected = mode == "hsf"
    cycles, destinations = load_inputs(directory, case, protected)
    number = len(cycles)
    ledger = EventLedger(number)
    delivered = array("Q", [UNSET]) * number
    committed = array("Q", [UNSET]) * number
    terminal_states = [None] * number
    events = finished = effects = 0
    last_cycle = -1
    footer = None
    refusal_reasons = Counter()
    sha = hashlib.sha256()
    byte_count = 0
    with path.open("rb") as stream:
        for line, raw in enumerate(stream):
            if not raw.endswith(b"\n") or footer is not None:
                raise ValueError(f"unterminated line or data after footer at line {line+1}")
            sha.update(raw)
            byte_count += len(raw)
            row = json.loads(raw)
            kind = row["record"]
            if line == 0:
                header = {
                    "record": "header", "schema_version": 2 if protected else 1,
                    "commit": revision,
                    "scenario_sha256": case["scenario" if protected else "baseline"]["sha256"],
                    "trace_sha256": case["wire" if protected else "original"]["sha256"],
                }
                if protected:
                    header["policy_sha256"] = case["policy"]["sha256"]
                if row != header:
                    raise ValueError(f"result provenance differs from frozen input: {row!r}")
            elif kind == "event":
                event = row["event"]
                packet = event["packet"]
                if not 0 <= packet < number:
                    raise ValueError(f"event references unexpected packet {packet}")
                cycle = event["cycle"]
                if event["sequence"] != events or not max(last_cycle, cycles[packet]) <= cycle < case["window"]["horizon"]:
                    raise ValueError(f"invalid event sequence or time for {packet}")
                ledger.event(event)
                label = event["kind"]["type"]
                if label == "offered" and cycle != cycles[packet]:
                    raise ValueError(f"original injection cycle changed for {packet}")
                if label == "delivered":
                    if event["kind"]["tile"] != destinations[packet]:
                        raise ValueError(f"wrong destination for {packet}")
                    delivered[packet] = cycle
                elif label == "refused":
                    reason = event["kind"]["reason"]
                    if reason not in {"admission_full", "injection_full"}:
                        raise ValueError(f"authorized offer {packet} unexpectedly refused: {reason}")
                    refusal_reasons[reason] += 1
                elif label == "dropped":
                    raise ValueError(f"authorized packet {packet} unexpectedly dropped")
                events += 1
                last_cycle = cycle
            elif kind == "terminal":
                packet, state = row["packet"], row["state"]
                if not 0 <= packet < number or terminal_states[packet] is not None:
                    raise ValueError(f"invalid or duplicate terminal {packet}")
                if state["state"] == "delivered" and (
                    state["cycle"] != delivered[packet] or state["tile"] != destinations[packet]
                ):
                    raise ValueError(f"delivered event and terminal differ for {packet}")
                terminal_states[packet] = state
                finished += 1
            elif kind == "commit" and protected:
                commit = row["commit"]
                packet = commit["request_id"]
                cycle = commit["cycle"]
                if not 0 <= packet < number or committed[packet] != UNSET:
                    raise ValueError(f"invalid or duplicate commit {packet}")
                if (commit["tile"] != destinations[packet]
                    or commit["operation"] != write_operation(destinations[packet], packet)
                    or commit["effect"] != {"type": "write", "value": packet}
                    or not cycles[packet] <= cycle < case["window"]["horizon"]):
                    raise ValueError(f"unexpected operation, effect or cycle for {packet}")
                committed[packet] = cycle
                effects += 1
            elif kind == "footer":
                footer = row
            else:
                raise ValueError(f"unexpected record in a write-only unidirectional run: {kind}")

    if (footer is None or footer["horizon_cycles"] != case["window"]["horizon"]
        or footer["event_count"] != events or footer["terminal_count"] != finished
        or footer["last_progress_cycle"] != (last_cycle if events else None) or finished != number):
        raise ValueError("footer does not match observed events or ID coverage")
    ledger.finish({"packets": terminal_states, "counts": footer["counts"]})
    if protected and (delivered != committed or effects != footer["counts"]["delivered"]):
        raise ValueError("observed write commits and delivered IDs differ")
    if protected:
        if footer["request_counts"] != footer["counts"] or footer["response_counts"] != dict.fromkeys(footer["counts"], 0):
            raise ValueError("unidirectional footer request or response accounting differs")
        if "commit_count" in footer and footer["commit_count"] != effects:
            raise ValueError("footer commit count differs from observed writes")

    window = case["window"]
    latency = []
    delivered_in_window = 0
    cohort_offered = 0
    censored = 0
    for offer_cycle, delivery, terminal in zip(cycles, delivered, terminal_states, strict=True):
        if window["warmup_end"] <= delivery < window["offers_end"]:
            delivered_in_window += 1
        if offer_cycle >= window["warmup_end"]:
            cohort_offered += 1
            if delivery != UNSET:
                latency.append(delivery - offer_cycle)
            elif terminal["state"] not in {"refused", "dropped"}:
                censored += 1
    if cohort_offered != case["measurement_offers"]:
        raise ValueError("cohort denominator differs from protocol")
    latency.sort()
    count = len(latency)
    return {
        "sha256": sha.hexdigest(), "bytes": byte_count, "counts": footer["counts"],
        "commit_records": effects, "event_records": events, "terminal_records": finished,
        "peak_active_packets": footer.get("peak_active_packets"),
        "last_progress_cycle": footer["last_progress_cycle"],
        "refusal_reasons": dict(refusal_reasons),
        "cohort": {"offers": cohort_offered, "delivered": count, "censored": censored,
                   "latency_cycles": {f"p{p}": latency[(p * count + 99) // 100 - 1] if count else None
                                      for p in (50, 95, 99)}},
        "measurement": {
            "deliveries": delivered_in_window,
            "served_payload_bytes": delivered_in_window * PAYLOAD_BYTES,
            "cycles": window["offers_end"] - window["warmup_end"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--mode", choices=("baseline", "hsf"), required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    case = read_case(args.inputs, args.case)
    print(json.dumps(check_result(args.result, args.inputs, case, args.mode, args.revision),
                     sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check CAP terminal ledgers and compare simulator observables independently."""

import argparse
import gzip
import hashlib
import json
import sys
from array import array
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from preregistered_inputs import HEADER_BYTES, HORIZON, OFFER_END, WARM_END, canonical

COUNTERS = ("offered", "admitted", "refused", "pending_admission", "delivered", "dropped", "in_flight")
ACTIVE_STATES = {"queued", "in_transit", "reception", "in_service"}
FINAL_STATES = {"delivered", "dropped", "refused"}
KNOWN_STATES = ACTIVE_STATES | FINAL_STATES | {"pending_admission"}


def open_binary(path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def read_trace(path, summary):
    cycles = array("Q")
    payloads = array("Q")
    digest = hashlib.sha256()
    previous = None
    with open_binary(path) as stream:
        header = stream.readline()
        if json.loads(header) != {"record": "header", "schema_version": 1}:
            raise ValueError("invalid trace header")
        digest.update(header)
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            attempt = len(cycles)
            order = row["cycle"], row["source"], row["id"]
            if row["id"] != attempt or (previous is not None and previous[:2] >= order[:2]):
                raise ValueError(f"trace sequence breaks at attempt {attempt}")
            if not 0 <= row["cycle"] < OFFER_END or row["bytes"] < HEADER_BYTES:
                raise ValueError(f"trace time or payload invalid at attempt {attempt}")
            cycles.append(row["cycle"])
            payloads.append(row["bytes"] - HEADER_BYTES)
            previous = order
    if digest.hexdigest() != summary["sha256"] or len(cycles) != summary["rows"]:
        raise ValueError("trace bytes or cardinality differ from the provenance record")
    if sum(cycle >= WARM_END for cycle in cycles) != summary["measurement_rows"]:
        raise ValueError("trace measurement denominator differs from provenance")
    return cycles, payloads


def artifact_records(path, kind):
    if kind == "collected":
        with open_binary(path) as stream:
            result = json.load(stream)
        for event in result["events"]:
            yield {"record": "event", "event": event}
        for packet, state in enumerate(result["packets"]):
            yield {"record": "terminal", "packet": packet, "state": state}
        yield {
            "record": "footer",
            "counts": result["counts"],
            "event_count": len(result["events"]),
            "terminal_count": len(result["packets"]),
            "horizon_cycles": result["horizon_cycles"],
            "last_progress_cycle": result["last_progress_cycle"],
        }
        return

    with open_binary(path) as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                raise ValueError(f"missing LF in {path}")
            yield json.loads(line)


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator} if denominator else None


def percentiles(samples):
    if not samples:
        return {"p50": None, "p95": None, "p99": None}
    samples.sort()
    return {f"p{rank}": samples[(rank * len(samples) + 99) // 100 - 1] for rank in (50, 95, 99)}


def count_state(counts, state):
    counts["offered"] += 1
    if state in {"refused", "pending_admission"}:
        counts[state] += 1
    elif state in ACTIVE_STATES:
        counts["admitted"] += 1
        counts["in_flight"] += 1
    else:
        counts["admitted"] += 1
        counts[state] += 1


def check_counts(counts):
    if counts["offered"] != counts["admitted"] + counts["refused"] + counts["pending_admission"]:
        raise ValueError(f"offered count not conserved: {counts}")
    if counts["admitted"] != counts["delivered"] + counts["dropped"] + counts["in_flight"]:
        raise ValueError(f"admitted count not conserved: {counts}")


def check_artifact(path, kind, summary, cycles, payloads, scenario_digest=None, active_limit=None):
    status_by_id = [None] * len(cycles)
    final_events = [None] * len(cycles)
    offered = bytearray(len(cycles))
    admitted = bytearray(len(cycles))
    event_digest = hashlib.sha256()
    count = dict.fromkeys(COUNTERS, 0)
    cohort = dict.fromkeys(COUNTERS, 0)
    reasons = {"refused": Counter(), "dropped": Counter()}
    cohort_reasons = {"refused": Counter(), "dropped": Counter()}
    latency = []
    offered_events = 0
    event_count = 0
    terminal_count = 0
    measured_deliveries = measured_payload = cohort_payload = 0
    previous_cycle = -1
    header = footer = None

    for record in artifact_records(path, kind):
        tag = record["record"]
        if footer is not None:
            raise ValueError("artifact contains records after the footer")
        if tag == "header":
            if kind != "stream" or header is not None or event_count or terminal_count:
                raise ValueError("misplaced or duplicate streamed result header")
            if record["schema_version"] != 1 or record["trace_sha256"] != summary["sha256"]:
                raise ValueError("result header provenance differs from trace metadata")
            if scenario_digest is not None and record["scenario_sha256"] != scenario_digest:
                raise ValueError("result header scenario hash differs")
            header = record
        elif kind == "stream" and header is None:
            raise ValueError("streamed result has no leading header")
        elif tag == "event":
            event = record["event"]
            attempt = event["packet"]
            cycle = event["cycle"]
            event_kind = event["kind"]["type"]
            if not 0 <= attempt < len(cycles):
                raise ValueError(f"event refers to unknown ID {attempt}")
            if not cycles[attempt] <= cycle < HORIZON or cycle < previous_cycle:
                raise ValueError(f"invalid event chronology for ID {attempt} at cycle {cycle}")
            if event["sequence"] != event_count:
                raise ValueError(f"unexpected event sequence at index {event_count}")
            if final_events[attempt] is not None:
                raise ValueError(f"event after terminal transition for ID {attempt}")
            if event_kind in FINAL_STATES:
                details = {key: value for key, value in event["kind"].items() if key != "type"}
                final_events[attempt] = canonical({"state": event_kind, "cycle": cycle, **details})
            if event_kind == "offered":
                if offered[attempt] or cycle != cycles[attempt]:
                    raise ValueError(f"duplicate or mistimed offer event for ID {attempt}")
                offered[attempt] = 1
                offered_events += 1
            elif event_kind == "admitted":
                if not offered[attempt] or admitted[attempt]:
                    raise ValueError(f"duplicate or unoffered admission for ID {attempt}")
                admitted[attempt] = 1
            event_count += 1
            event_digest.update(canonical(event))
            previous_cycle = cycle
        elif tag == "terminal":
            attempt = record["packet"]
            state = record["state"]
            name = state["state"]
            if not 0 <= attempt < len(cycles) or status_by_id[attempt] is not None:
                raise ValueError(f"invalid or duplicate terminal ID {attempt}")
            if name not in KNOWN_STATES:
                raise ValueError(f"unknown terminal state for ID {attempt}: {name}")
            if name in FINAL_STATES and not cycles[attempt] <= state["cycle"] < HORIZON:
                raise ValueError(f"invalid terminal chronology for ID {attempt}")
            if name in reasons:
                reasons[name][state["reason"]] += 1
            status_by_id[attempt] = canonical(state)
            terminal_count += 1
            count_state(count, name)
            in_cohort = cycles[attempt] >= WARM_END
            if in_cohort:
                count_state(cohort, name)
                if name in cohort_reasons:
                    cohort_reasons[name][state["reason"]] += 1
            if name == "delivered":
                if WARM_END <= state["cycle"] < OFFER_END:
                    measured_deliveries += 1
                    measured_payload += payloads[attempt]
                if in_cohort:
                    latency.append(state["cycle"] - cycles[attempt])
                    cohort_payload += payloads[attempt]
        elif tag == "footer":
            footer = record
        else:
            raise ValueError(f"unknown result record tag: {tag}")

    if footer is None or (kind == "stream" and header is None):
        raise ValueError("incomplete artifact")
    if terminal_count != len(cycles) or offered_events != len(cycles):
        raise ValueError("an input attempt is missing an offer event or a terminal state")
    for attempt, encoded in enumerate(status_by_id):
        state = json.loads(encoded)["state"]
        if state in FINAL_STATES and encoded != final_events[attempt]:
            raise ValueError(f"terminal event disagrees with terminal state for ID {attempt}")
        if state not in FINAL_STATES and final_events[attempt] is not None:
            raise ValueError(f"non-terminal status follows terminal event for ID {attempt}")
        expected = state not in {"refused", "pending_admission"}
        if bool(admitted[attempt]) != expected:
            raise ValueError(f"admission events disagree with terminal state for ID {attempt}")
    if any(footer[field] != observed for field, observed in {
        "event_count": event_count,
        "terminal_count": terminal_count,
        "horizon_cycles": HORIZON,
        "last_progress_cycle": previous_cycle if event_count else None,
        "counts": count,
    }.items()):
        raise ValueError("footer disagrees with emitted events and states")
    peak_active = footer.get("peak_active_packets")
    if peak_active is not None and (
        peak_active < count["in_flight"] + count["pending_admission"]
        or (active_limit is not None and peak_active > active_limit)
    ):
        raise ValueError("reported peak active packets disagrees with live state or slot envelope")
    expected_measurement = summary["measurement_rows"]
    if cohort["offered"] != expected_measurement:
        raise ValueError("cohort denominator differs from the preregistered input")
    check_counts(count)
    check_counts(cohort)
    terminal_digest = hashlib.sha256()
    for state in status_by_id:
        terminal_digest.update(state)

    report = {
        "status": "technical_only",
        "input_label": summary["status"],
        "source_trace_sha256": summary["sha256"],
        "original_measurement_rows": summary["original_measurement_rows"],
        "counts": count,
        "cohort": cohort,
        "cohort_metrics": {
            "delivery_per_offer": ratio(cohort["delivered"], cohort["offered"]),
            "delivery_per_admission": ratio(cohort["delivered"], cohort["admitted"]),
            "payload_bytes_per_offer": ratio(cohort_payload, cohort["offered"]),
            "latency_cycles": percentiles(latency),
            "latency_samples": len(latency),
        },
        "throughput": {
            "commits_per_cycle": ratio(measured_deliveries, OFFER_END - WARM_END),
            "payload_bytes_per_cycle": ratio(measured_payload, OFFER_END - WARM_END),
        },
        "refusal_reasons": dict(reasons["refused"]),
        "drop_reasons": dict(reasons["dropped"]),
        "cohort_refusal_reasons": dict(cohort_reasons["refused"]),
        "cohort_drop_reasons": dict(cohort_reasons["dropped"]),
        "cohort_censored": cohort["pending_admission"] + cohort["in_flight"],
        "last_progress_cycle": footer["last_progress_cycle"],
        "event_count": event_count,
        "terminal_count": terminal_count,
        "peak_active_packets": peak_active,
        "event_sha256": event_digest.hexdigest(),
        "id_ordered_terminal_sha256": terminal_digest.hexdigest(),
    }
    return report, status_by_id


def compare(left_path, left_type, right_path, right_type, left, right):
    left_report, left_states = left
    right_report, right_states = right
    differences = {}
    if left_report["event_sha256"] != right_report["event_sha256"]:
        def events(path, kind):
            return (record["event"] for record in artifact_records(path, kind) if record["record"] == "event")
        for index, (a, b) in enumerate(zip_longest(events(left_path, left_type), events(right_path, right_type))):
            if a != b:
                differences["first_event"] = {"index": index, "expected": a, "actual": b}
                break
    if left_report["id_ordered_terminal_sha256"] != right_report["id_ordered_terminal_sha256"]:
        for attempt, (a, b) in enumerate(zip_longest(left_states, right_states)):
            if a != b:
                differences["first_terminal"] = {
                    "packet": attempt,
                    "expected": json.loads(a) if a is not None else None,
                    "actual": json.loads(b) if b is not None else None,
                }
                break
    for key in ("counts", "cohort", "throughput", "cohort_metrics", "last_progress_cycle"):
        if left_report[key] != right_report[key]:
            differences[key] = {"expected": left_report[key], "actual": right_report[key]}
    return differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--trace-summary", type=Path, required=True)
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--format", choices=("stream", "collected"), default="stream")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--reference-format", choices=("stream", "collected"), default="collected")
    args = parser.parse_args()
    summary = json.loads(args.trace_summary.read_bytes())
    if summary["schema_version"] != 1 or summary["status"] not in {"technical_prefix_only", "preregistered_input"}:
        raise ValueError("invalid input provenance schema")
    cycles, payloads = read_trace(args.trace, summary)
    active_limit = None
    if args.scenario is None:
        scenario_digest = summary.get("scenario_file_sha256")
    else:
        scenario = json.loads(args.scenario.read_bytes())
        scenario_digest = hashlib.sha256(canonical(scenario)).hexdigest()
        queues = scenario["queues"]
        local = sum(queues[name] for name in ("injection", "reception", "admission", "service"))
        remote = len(scenario["links"]) * queues["directional"]
        active_limit = len(scenario["tiles"]) * local + remote + 1
    actual = check_artifact(args.result, args.format, summary, cycles, payloads, scenario_digest, active_limit)
    report = {"actual": actual[0]}
    if args.reference is not None:
        expected = check_artifact(
            args.reference, args.reference_format, summary, cycles, payloads, scenario_digest, active_limit
        )
        differences = compare(args.reference, args.reference_format, args.result, args.format, expected, actual)
        report.update({"expected": expected[0], "equivalent": not differences, "differences": differences})
    print(canonical(report).decode("ascii"), end="")
    return int(bool(report.get("differences")))


if __name__ == "__main__":
    sys.exit(main())

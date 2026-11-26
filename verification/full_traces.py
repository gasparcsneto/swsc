#!/usr/bin/env python3
"""Forge the preregistered 20 comparison inputs and compare entire traces."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from differential import canonical, first_difference
from cycle_model.transport import run

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks/cap06/tools"))
import preregistered_inputs as protocol  # Only a common input generator.

PROFILES = {
    "load01-seed00": protocol.Profile(8, 0, 1, 6_937, 623),
    "load25-seed29": protocol.PROFILES["mesh8-seed29"],
}


def digest_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(out):
    cases = []
    for label, profile in PROFILES.items():
        path = out / f"{label}.offers.jsonl"
        protocol.PROFILES[label] = profile
        summary = protocol.write_trace(label, "uniform", path, None)
        (out / f"{label}.trace.json").write_bytes(canonical(summary))
        for mode in ("xy", "up_down"):
            for fault in protocol.maps(profile):
                name = f"{fault['id']}-{mode}-{label}"
                scenario = protocol.scenario_for(profile, "uniform", fault)
                scenario["routing"] = mode
                raw = canonical(scenario)
                (out / f"{name}.scenario.json").write_bytes(raw)
                cases.append({"name": name, "scenario_sha256": hashlib.sha256(raw).hexdigest(),
                              "trace_sha256": summary["sha256"], "offers": summary["rows"],
                              "measurement_offers": summary["measurement_rows"],
                              "seed": profile.seed, "load_numerator": profile.load,
                              "trace": path.name})
    (out / "inputs.json").write_bytes(canonical({"schema_version": 1, "cases": cases}))
    return cases


def as_case(scenario, trace):
    forbidden = {(item["from"], item["to"]) for item in scenario["faults"]["links"]}
    q = scenario["queues"]
    timing = scenario["timing"]
    config = {**scenario["geometry"], "links": [
        link for link in scenario["links"] if (link["from"], link["to"]) not in forbidden],
        "injection_slots": q["injection"], "directional_slots": q["directional"],
        "reception_slots": q["reception"], "ingress_cycles": timing["ingress_cycles"],
        "service_cycles": timing["service_cycles"],
        "horizon_cycles": timing["duration_cycles"] + timing["drain_cycles"]}
    offers = []
    with trace.open("rb") as stream:
        header = json.loads(stream.readline())
        if header != {"record": "header", "schema_version": 1}:
            raise ValueError("invalid trace header")
        previous = (-1, -1)
        for index, line in enumerate(stream):
            row = json.loads(line)
            order = (row["cycle"], row["source"])
            if row.pop("id") != index or order <= previous:
                raise ValueError(f"invalid input order at {index}")
            previous = order
            offers.append(row)
    return dict(schema_version=1, profile="routed", config=config, offers=offers,
                routing=scenario["routing"], failed_tiles=scenario["faults"]["tiles"],
                offer_mode="stream")


class EventLedger:
    """Reconstruct conservation from the independent observable log by ID."""
    TRANSITIONS = {"offered": (0, 1), "admitted": (1, 2), "refused": (1, 3),
                   "delivered": (2, 4), "dropped": (2, 5)}
    STATE = {"pending_admission": 1, "queued": 2, "in_transit": 2, "reception": 2,
             "in_service": 2, "refused": 3, "delivered": 4, "dropped": 5}

    def __init__(self, size):
        self.ids = bytearray(size)
        self.totals = [size, 0, 0, 0, 0, 0]
        self.offered = 0
        self.admitted = 0
        self.phase = None

    def event(self, event):
        phase = (event["cycle"], event["phase"])
        if phase != self.phase:
            self.verify()
            self.phase = phase
        packet = event["packet"]
        if not 0 <= packet < len(self.ids):
            raise ValueError(f"unknown packet ID {packet}")
        kind = event["kind"]["type"]
        transition = self.TRANSITIONS.get(kind)
        if transition is None:
            expected = 1 if kind == "pending_admission" else 2
            if self.ids[packet] != expected:
                raise ValueError(f"invalid {kind} for ID {packet}")
            return
        before, after = transition
        if self.ids[packet] != before:
            raise ValueError(f"invalid {kind} transition for ID {packet}")
        self.ids[packet] = after
        self.totals[before] -= 1
        self.totals[after] += 1
        self.offered += kind == "offered"
        self.admitted += kind == "admitted"

    def verify(self):
        _, pending, active, refused, delivered, dropped = self.totals
        if self.offered != self.admitted + pending + refused or self.admitted != active + delivered + dropped:
            raise ValueError("observable conservation fails at the microphase boundary")

    def finish(self, second):
        self.verify()
        for packet, state in enumerate(second["packets"]):
            if self.STATE[state["state"]] != self.ids[packet]:
                raise ValueError(f"event ledger disagrees with final state for ID {packet}")
        unseen, pending, active, refused, delivered, dropped = self.totals
        actual = dict(offered=self.offered, admitted=self.admitted, pending_admission=pending,
                      in_flight=active, refused=refused, delivered=delivered, dropped=dropped)
        if unseen or actual != second["counts"]:
            raise ValueError("event ledger disagrees with the primary footer")


def compare(out, entry, binary, revision):
    name = entry["name"]
    scenario_file = out / f"{name}.scenario.json"
    trace = out / entry["trace"]
    primary_file = out / f"{name}.primary.jsonl"
    independent_file = out / f"{name}.independent.jsonl"
    diagnosis = out / f"{name}.counterexample.json"
    if (digest_file(scenario_file) != entry["scenario_sha256"]
            or digest_file(trace) != entry["trace_sha256"]):
        raise ValueError(f"{name}: changed frozen input")
    case = as_case(json.loads(scenario_file.read_bytes()), trace)
    if len(case["offers"]) != entry["offers"]:
        raise ValueError("independent did not receive the complete trace")
    start = time.perf_counter_ns()
    subprocess.run([binary, "stream", "--scenario", scenario_file, "--trace", trace,
                    "--trace-sha256", entry["trace_sha256"], "--output", primary_file,
                    "--commit", revision], check=True, stdout=subprocess.DEVNULL)
    primary_ns = time.perf_counter_ns() - start
    events_digest = hashlib.sha256()
    terminals_digest = hashlib.sha256()
    pending_path = independent_file.with_suffix(".partial")
    event_count = 0
    terminal_count = 0
    ledger = EventLedger(entry["offers"])

    with primary_file.open("rb") as expected, pending_path.open("xb") as observed:
        header = json.loads(expected.readline())
        if header != {"record": "header", "schema_version": 1, "commit": revision,
                      "scenario_sha256": entry["scenario_sha256"],
                      "trace_sha256": entry["trace_sha256"]}:
            raise ValueError(f"{name}: invalid primary provenance")
        observed.write(canonical(header))

        primary_states = {}

        def next_event_or_footer():
            for raw in expected:
                row = json.loads(raw)
                if row["record"] == "terminal":
                    packet = row["packet"]
                    if not 0 <= packet < entry["offers"] or packet in primary_states:
                        raise ValueError(f"{name}: invalid or duplicate terminal ID {packet}")
                    primary_states[packet] = row["state"]
                else:
                    return row
            return None

        def mismatch(left, right):
            diagnosis.write_bytes(canonical({"classification": "pending_triage",
                "event_count": event_count, "terminal_count": terminal_count,
                "first_difference": first_difference(left, right),
                "primary": left, "independent": right, "case": entry}))
            raise ValueError(f"{name} differs at event {event_count}, terminal {terminal_count}")

        def on_event(event):
            nonlocal event_count
            if event["sequence"] != event_count:
                raise RuntimeError(f"{name}: independent event sequence lost at {event_count}")
            row = {"record": "event", "event": event}
            left = next_event_or_footer()
            ledger.event(event)
            if left != row:
                mismatch(left, row)
            observed.write(canonical(row))
            events_digest.update(canonical(event))
            event_count += 1

        start = time.perf_counter_ns()
        second = run(case, event_sink=on_event, verify_each_phase="resources")
        independent_ns = time.perf_counter_ns() - start
        ledger.finish(second)
        footer = next_event_or_footer()
        if footer is None or footer["record"] != "footer" or expected.readline():
            mismatch(footer, {"record": "footer"})
        for packet, state in enumerate(second["packets"]):
            if primary_states.get(packet) != state:
                mismatch(primary_states.get(packet), state)
            observed.write(canonical({"record": "terminal", "packet": packet, "state": state}))
            terminals_digest.update(canonical(state))
            terminal_count += 1
        agreed = {k: second[k] for k in ("counts", "horizon_cycles", "last_progress_cycle")}
        agreed.update(record="footer", event_count=event_count, terminal_count=terminal_count)
        if (any(footer.get(k) != v for k, v in agreed.items())
                or terminal_count != entry["offers"] or len(primary_states) != terminal_count):
            mismatch(footer, agreed)
        observed.write(canonical(agreed))

    pending_path.rename(independent_file)
    return {**entry, "equal": True, "events": event_count, "terminals": terminal_count,
            "counts": agreed["counts"], "last_progress_cycle": agreed["last_progress_cycle"],
            "events_sha256": events_digest.hexdigest(), "terminals_sha256": terminals_digest.hexdigest(),
            "primary_bytes": primary_file.stat().st_size, "primary_sha256": digest_file(primary_file),
            "independent_bytes": independent_file.stat().st_size,
            "independent_sha256": digest_file(independent_file),
            "primary_wall_ns": primary_ns, "independent_comparison_wall_ns": independent_ns}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--select", default="")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--drop-local-raw", action="store_true",
                        help="discard verified local copies after recording the hashes")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = args.out / "inputs.json"
    if inputs.exists():
        cases = json.loads(inputs.read_bytes())["cases"]
    else:
        cases = prepare(args.out)
    if args.prepare_only:
        return 0
    if not args.binary or not args.revision:
        parser.error("--binary and --revision required for comparison")
    expected = {f"M{fault}-{mode}-{label}" for fault in range(5)
                for mode in ("xy", "up_down") for label in PROFILES}
    if len(cases) != len(expected) or {item["name"] for item in cases} != expected:
        raise ValueError("the frozen manifest must contain all 20 distinct required cases")
    selected = [item for item in cases if args.select in item["name"]]
    if not selected:
        parser.error("no frozen case matches --select")
    for item in selected:
        name = item["name"]
        result_path = args.out / f"{name}.compare.json"
        if result_path.exists():
            raise FileExistsError(result_path)
        row = compare(args.out, item, args.binary.resolve(), args.revision)
        result_path.write_bytes(canonical(row))
        print(f"{name}: {row['events']} exact events, {row['terminals']} exact ID states", flush=True)
        if args.drop_local_raw:
            for side in ("primary", "independent"):
                (args.out / f"{name}.{side}.jsonl").unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run independent and primary models on the same directed verification cases."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from cases import MAX_U64, gathered
from cycle_model.routing import Planner
from cycle_model.transport import run

COUNTERS = ("offered", "admitted", "refused", "pending_admission",
            "delivered", "dropped", "in_flight")
FINAL_STATES = {"refused", "delivered", "dropped"}


def canonical(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
            + "\n").encode("ascii")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def reference(case, adapter):
    result = subprocess.run([adapter], input=canonical(case), capture_output=True)
    if result.returncode == 1 and result.stderr.startswith(b"invalid fixture"):
        return {"error": result.stderr.decode("utf-8").strip()}
    result.check_returncode()
    return json.loads(result.stdout)


def fixture_profile(case):
    profile = case["profile"]
    allowed = {
        "controls": ("explicit", "hsf"),
        "failed_tiles": ("routed", "memory", "hsf", "route_query"),
        "response_slots": ("memory", "hsf"),
        "objects": ("memory", "hsf"),
        "hsf": ("hsf",),
        "pairs": ("route_query",),
        "timing_queries": ("timing_query",),
        "offers": ("explicit", "routed", "memory", "hsf"),
    }
    for field, profiles in allowed.items():
        value = case.get(field)
        if (value is not None if field in {"response_slots", "hsf"} else bool(value)):
            if profile not in profiles:
                raise ValueError(f"{field} is not supported by this profile")
    return profile


def timing_result(query):
    start, size, bandwidth, latency = [query[key] for key in ("start", "bytes", "bandwidth", "latency")]
    if not (0 <= start <= MAX_U64 and all(1 <= n <= MAX_U64 for n in (size, bandwidth, latency))):
        return {"error": "invalid timing query"}
    whole, remaining = divmod(size, bandwidth)
    release = start + whole + int(remaining != 0)
    receive = release - 1 + latency
    if max(release, receive) > MAX_U64:
        return {"error": "timing result overflows u64"}
    return {"arrival_cycle": receive, "link_free_cycle": release}


def candidate(case):
    try:
        if case["schema_version"] != 1:
            raise ValueError("unknown verification format")
        profile = fixture_profile(case)
        if profile == "timing_query":
            return {"timings": [timing_result(q) for q in case["timing_queries"]]}
        if profile == "route_query":
            # A route probe uses the same routed configuration prevalidation, with no traffic.
            run(dict(case, profile="routed", offers=[], config=dict(case["config"], horizon_cycles=1)))
            if not 1 <= case["config"]["horizon_cycles"] <= 2**32:
                raise ValueError("invalid horizon in route query")
            planner = Planner(case["config"], case["routing"], case.get("failed_tiles", []))
            return dict(routes=[
                dict(source=src, destination=dst, path=planner.route(src, dst),
                     reachable=planner.reachable(src, dst))
                for src, dst in case["pairs"]
            ], acyclic=not planner.cyclic_dependencies())
        return run(case, verify_each_phase=True)
    except ValueError as error:
        return {"error": str(error)}


def first_difference(a, b, path=()):
    if type(a) != type(b):
        return {"path": path, "primary": a, "independent": b}
    if isinstance(a, dict):
        for key in sorted(a.keys() | b.keys()):
            if key not in a or key not in b:
                return {"path": (*path, key), "primary": a.get(key), "independent": b.get(key),
                        "missing_in": "primary" if key not in a else "independent"}
            difference = first_difference(a[key], b[key], (*path, key))
            if difference:
                return difference
    elif isinstance(a, list):
        for index, (left, right) in enumerate(zip(a, b)):
            difference = first_difference(left, right, (*path, index))
            if difference:
                return difference
        if len(a) != len(b):
            return {"path": (*path, "length"), "primary": len(a), "independent": len(b)}
    elif a != b:
        return {"path": path, "primary": a, "independent": b}
    return None


def counts(passages):
    by_name = Counter(state["state"] for state in passages)
    total = dict.fromkeys(COUNTERS, 0)
    total["offered"] = sum(by_name.values())
    for kind in ("refused", "pending_admission", "delivered", "dropped"):
        total[kind] = by_name[kind]
    total["admitted"] = total["offered"] - total["refused"] - total["pending_admission"]
    total["in_flight"] = total["admitted"] - total["delivered"] - total["dropped"]
    return total


def require(condition, diagnostic):
    if not condition:
        raise ValueError(diagnostic)


def ledger(case, result):
    engine = result.get("engine", result)
    states = dict(enumerate(engine["packets"]))
    responses = result.get("responses", [])
    require(len(states) == len(case["offers"]), "missing external attempt state")
    for response in responses:
        request = response["request_id"]
        require(request < len(case["offers"]), "response to unknown attempt")
        require(response["id"] == 2**63 + request and response["id"] not in states,
                "invalid or duplicate response ID")
        states[response["id"]] = response["state"]

    marks = {}
    admissions = set()
    terminals = {}
    by_channel = {}
    hop_count = Counter()
    capacities = case["config"]
    links = {(link["from"], link["to"]): link for link in capacities["links"]}
    scheduled_arrivals = {}
    stream = [(e["sequence"], e["cycle"], e) for e in engine["events"]]
    stream.extend((e["sequence"], e["control"]["cycle"], e) for e in engine["controls"])
    stream.sort(key=lambda row: row[0])
    previous_cycle = -1
    for index, (sequence, cycle, event) in enumerate(stream):
        require(sequence == index and previous_cycle <= cycle < capacities["horizon_cycles"],
                f"invalid global event order at {sequence}")
        previous_cycle = cycle
        if "packet" not in event:
            continue
        packet = event["packet"]
        kind = event["kind"]
        tag = kind["type"]
        require(packet in states and packet not in terminals,
                f"unexpected event before offer or after termination for ID {packet}")
        if tag == "offered":
            require(packet not in marks, f"duplicate offer ID {packet}")
            marks[packet] = cycle
            if packet < len(case["offers"]):
                require(cycle == case["offers"][packet]["cycle"], f"mistimed offer ID {packet}")
        else:
            require(packet in marks, f"event before offered ID {packet}")
        if tag == "admitted":
            require(packet not in admissions, f"duplicate admission ID {packet}")
            admissions.add(packet)
        if tag in {"granted", "arrived"}:
            channel = (kind["from"], kind["to"])
            require(channel in links, f"inactive channel {channel}")
            if tag == "granted":
                require(packet in admissions and packet not in scheduled_arrivals,
                        f"duplicate link reservation ID {packet}")
                require(cycle >= by_channel.get(channel, 0), f"overlapping serialization {channel}")
                link = links[channel]
                size = (case["offers"][packet].get("bytes") if packet < len(case["offers"])
                        else next(row["bytes"] for row in responses if row["id"] == packet))
                if size is not None:  # Replay's original payload size originates in the trusted harness.
                    serialization = (size + link["bytes_per_cycle"] - 1) // link["bytes_per_cycle"]
                    by_channel[channel] = cycle + serialization
                    require(kind["arrival_cycle"] == by_channel[channel] + link["latency_cycles"] - 1,
                            f"serialization timing differs for ID {packet}")
                scheduled_arrivals[packet] = (channel, kind["arrival_cycle"])
                hop_count[packet] += 1
            else:
                require(scheduled_arrivals.pop(packet, None) == (channel, cycle),
                        f"arrival without matching reservation ID {packet}")
        if tag in FINAL_STATES:
            state = {k: v for k, v in kind.items() if k != "type"}
            terminals[packet] = dict(state, state=tag, cycle=cycle)
    require(marks.keys() == states.keys(), "offered/states IDs differ")
    for packet, state in states.items():
        tag = state["state"]
        require((packet in admissions) == (tag not in {"refused", "pending_admission"}),
                f"admission ledger differs for ID {packet}")
        require(terminals.get(packet) == (state if tag in FINAL_STATES else None),
                f"terminal ledger differs for ID {packet}")
        reservation = ((state["from"], state["to"]), state["arrival_cycle"]) if tag == "in_transit" else None
        require(scheduled_arrivals.get(packet) == reservation,
                f"censored reservation differs for ID {packet}")
    require(engine["counts"] == counts(states.values()), "total counts disagree with per-ID ledger")
    if "engine" in result:
        require(result["request_counts"] == counts(engine["packets"]), "bad request counts")
        require(result["response_counts"] == counts(r["state"] for r in responses), "bad response counts")
        commit_ids = {row["request_id"] for row in result["commits"]}
        delivered = {row["request_id"]: row for row in responses if row["state"]["state"] == "delivered"}
        require(len(result["knowledge"]) == len(case["offers"]), "knowledge ledger incomplete")
        for request, state in enumerate(result["knowledge"]):
            require((state["status"] == "confirmed") == (request in delivered),
                    "requester knowledge without a valid delivered reply")
            if request in delivered:
                require(request in commit_ids and state["response_id"] == delivered[request]["id"]
                        and state["cycle"] == delivered[request]["state"]["cycle"],
                        "reply does not match known effect")
    return hop_count


def analytical(name, case, result, hops):
    engine = result.get("engine", result)
    if name.startswith("V01-xy"):
        width = case["config"]["width"]
        for route in result["routes"]:
            a, b = route["source"], route["destination"]
            ax, ay, bx, by = a % width, a // width, b % width, b // width
            xs = range(ax, bx, 1 if bx >= ax else -1)
            ys = range(ay, by, 1 if by >= ay else -1)
            expected = [ay * width + x for x in xs] + [y * width + bx for y in ys] + [b]
            require(route["path"] == expected and route["reachable"], f"XY path {a}→{b}")
        require(result["acyclic"], "XY dependency graph contains a cycle")
    if name == "V01-local":
        require(hops[0] == 0 and engine["packets"][0]["cycle"] == 1, "local delivery")
    if name in {"V02-8", "V02-16"}:
        large = name == "V02-16"
        result_time = engine["packets"][0]["cycle"]
        expected = 11 if large else 8
        grants = [e["cycle"] for e in engine["events"] if e["kind"]["type"] == "granted"]
        path = [(e["kind"]["from"], e["kind"]["to"])
                for e in engine["events"] if e["kind"]["type"] == "granted"]
        require(result_time == expected and grants == ([0, 4, 8] if large else [0, 3, 6])
                and path == [(0, 1), (1, 2), (2, 5)], "V02 analytic timing/topology")
    if name.startswith("V03-route"):
        route = result["routes"][0]
        require(route["reachable"] == name.startswith("V03-route-1"), "physical partition oracle")
        require(bool(route["path"]) == (name == "V03-route-1-up_down"), "route around cut")
    if name.startswith("H-N2-"):
        state = engine["packets"][0]
        expected = "refused" if name.endswith("-xy") else "delivered"
        require(state["state"] == expected, "H-N2 did not demonstrate XY block/up-down delivery")
        require(expected != "refused" or state["reason"] == "no_route", "unexpected H-N2 refusal")
    if name == "C01-frozen-capacity":
        grants = [(e["cycle"], e["packet"], e["kind"]["from"], e["kind"]["to"])
                  for e in engine["events"] if e["kind"]["type"] == "granted"]
        require(grants == [(0, 0, 0, 1), (2, 0, 1, 2), (3, 1, 0, 1), (5, 1, 1, 2)],
                "a released input was reused inside the same arbitration snapshot")
    if name == "C01-arrival-ejection-order":
        arrivals = [e["packet"] for e in engine["events"] if e["kind"]["type"] == "arrived"]
        deliveries = [(e["cycle"], e["packet"]) for e in engine["events"]
                      if e["kind"]["type"] == "delivered"]
        require(arrivals == [0, 1] and deliveries == [(1, 1), (2, 0)],
                "arrival order or distinct round-robin output order differs")
    if name.startswith("H-N3-map"):
        require(result["acyclic"], "structural cycle on accepted map")
    if name.startswith(("H-N3-drain", "V04-")):
        require(engine["counts"]["in_flight"] == engine["counts"]["pending_admission"]
                == engine["counts"]["dropped"] == 0, "finite offered load did not drain")
    if name.startswith("V04-"):
        require(engine["counts"]["refused"] > 0, "pressure fixture did not exercise a refusal")
    if name.startswith("V05-"):
        authorized = name == "V05-authorized-spoofed-source"
        require(len(result["commits"]) == int(authorized), "default deny or positive control failed")
        require(bool(result["responses"]) == authorized, "denial released a response")
        if authorized:
            require(result["responses"][0]["destination"] == 0, "spoofed origin used for reply")
    if name == "H-S1-baseline-outside-grant":
        require(len(result["commits"]) == 1 and result["knowledge"][0]["status"] == "confirmed",
                "baseline outside-grant positive control did not commit")
    if name.startswith(("V06-revocation-", "V06-reset-", "V06-pending-")):
        late = "reply" in name
        require(len(result["commits"]) == int(late), "wrong effect after timed control")
        require(result["knowledge"][0]["status"] == "unknown", "stale response confirmed")
    if name in {"V06-replay-before-after", "V06-replay-reset-scope", "V06-replay-window"}:
        expected_commits = {"V06-replay-before-after": 1, "V06-replay-reset-scope": 2,
                            "V06-replay-window": 3}[name]
        require(len(result["commits"]) == expected_commits, "replayed effect or lost authorized effect")
        if name != "V06-replay-reset-scope":
            expected_reason = "replay_too_old" if name.endswith("window") else "replay_duplicate"
            require(engine["packets"][-1]["reason"] == expected_reason, "wrong replay classification")
    if name.startswith(("H-S2-analytic-", "H-S2-V02-")):
        baseline = 8 if name.startswith("H-S2-V02-") else 3
        require(result["commits"][0]["cycle"] == baseline + case["config"]["ingress_cycles"]
                + case["config"]["service_cycles"], "uncontended HSF service latency")
    if name == "V07-boundary-reads-writes":
        require([e["request_id"] for e in result["commits"]] == [0, 1, 2], "invalid range made effect")
        require(result["commits"][1]["effect"]["segments"] == [dict(start=0, end=8, value=10)],
                "read did not return committed data")
        require(all(row["reason"] == "memory_bounds" for row in engine["packets"][3:]),
                "boundary refusals lost")
    if name.startswith("H-M1-concurrency"):
        commits = result["commits"]
        index = next(i for i, row in enumerate(commits) if row["request_id"] == 1)
        last_write = next(row for row in reversed(commits[:index]) if row["effect"]["type"] == "write")
        require(commits[index]["effect"]["segments"] == [
            dict(start=0, end=8, value=last_write["effect"]["value"])],
            "concurrent effect did not follow local commit order")
    if name in {"H-M1-no-return", "H-M1-reply-censored"}:
        require(len(result["commits"]) == 1 and result["knowledge"][0]["status"] == "unknown",
                "lost/censored confirmation must preserve the destination effect")
    if name == "H-M1-no-forward":
        require(not result["commits"] and not result["responses"], "unreachable destination made effect")
    if name in {"H-M1-response-congested", "V06-response-congested"}:
        require(len(result["commits"]) == len(case["offers"])
                and any(r["state"].get("reason") == "response_queue_full" for r in result["responses"]),
                "response pressure did not preserve commits and record explicit refusal")


def execute(name, case, adapter):
    primary = reference(case, adapter)
    independent = candidate(case)
    repeated = candidate(case)
    expected_error = name.startswith("V08-invalid") or name in {
        "V05-unknown-ingress", "V05-untrusted-control",
    }
    require(("error" in primary) == ("error" in independent) == expected_error,
            f"unexpected error status for {name}")
    require(canonical(repeated) == canonical(independent), f"nonrepeatable independent result: {name}")
    require(canonical(reference(case, adapter)) == canonical(primary),
            f"nonrepeatable primary result: {name}")
    if not expected_error:
        if case["profile"] == "timing_query":
            def numeric(result):
                return [None if "error" in item else item for item in result["timings"]]
            check = [{"arrival_cycle": MAX_U64, "link_free_cycle": MAX_U64 - 1},
                     None, None, {"arrival_cycle": 2, "link_free_cycle": 1}, None, None, None]
            require(numeric(primary) == numeric(independent) == check, "timing overflow oracle")
        else:
            for result in (primary, independent):
                hops = ledger(case, result) if case["profile"] != "route_query" else {}
                analytical(name, case, result, hops)
            require(primary == independent, f"different observations for {name}")
    return primary, independent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--filter", default="")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    results = []
    for name, case in gathered():
        if args.filter not in name:
            continue
        directory = args.out / name
        directory.mkdir()
        (directory / "case.json").write_bytes(canonical(case))
        primary = reference(case, args.adapter.resolve())
        independent = candidate(case)
        (directory / "primary.json").write_bytes(canonical(primary))
        (directory / "independent.json").write_bytes(canonical(independent))
        problem = first_difference(primary, independent)
        try:
            execute(name, case, args.adapter.resolve())
        except (ValueError, KeyError, AssertionError) as error:
            mismatch = {"classification": "pending_triage", "diagnostic": str(error),
                        "difference": problem}
            (directory / "counterexample.json").write_bytes(canonical(mismatch))
            results.append(dict(case=name, outcome="failure", **mismatch))
            print(f"{name}: {error}", file=sys.stderr)
        else:
            results.append(dict(case=name, outcome="both_reject" if "error" in primary else "equal",
                                input=digest(case), primary=digest(primary),
                                independent=digest(independent)))
    (args.out / "report.json").write_bytes(canonical({"schema_version": 1, "cases": results}))
    failed = sum(row["outcome"] == "failure" for row in results)
    print(f"Phase 2.5 directed differential: {len(results) - failed}/{len(results)} pass")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())

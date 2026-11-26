#!/usr/bin/env python3
"""Check the HSF stream wire against the existing collecting API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "verification"))
from cases import gathered
from differential import canonical, first_difference, reference
from full_traces import digest_file

REPLY = 1 << 63


def prepare(case, directory):
    config = case["config"]
    scenario = json.loads((ROOT / "tests/fixtures/minimal.json").read_bytes())
    scenario["geometry"] = {key: config[key] for key in ("width", "height")}
    scenario["tiles"] = [dict(id=tile, kind="compute")
                         for tile in range(config["width"] * config["height"])]
    scenario["links"] = sorted(config["links"], key=lambda row: (row["from"], row["to"]))
    scenario["queues"].update({name: config[f"{name}_slots"]
                               for name in ("injection", "directional", "reception")})
    scenario["max_packet_bytes"] = 65536
    scenario["routing"] = case["routing"]
    scenario["faults"]["tiles"] = case.get("failed_tiles", [])
    scenario["timing"].update(duration_cycles=config["horizon_cycles"],
                              ingress_cycles=config["ingress_cycles"],
                              service_cycles=config["service_cycles"])
    scenario["traffic"]["attempt_limit"] = len(case["offers"])
    declarations = dict(case["hsf"], controls=case.get("controls", []),
                        response_slots=case.get("response_slots"))
    sidecar = dict(schema_version=1, hsf=declarations, objects=case["objects"])
    scenario_path = directory / "scenario.json"
    policy_path = directory / "policy.json"
    trace_path = directory / "trace.jsonl"
    scenario_path.write_bytes(canonical(scenario))
    policy_path.write_bytes(canonical(sidecar))
    with trace_path.open("wb") as output:
        output.write(canonical(dict(record="header", schema_version=2)))
        for ident, row in enumerate(case["offers"]):
            output.write(canonical(dict(row, id=ident)))
    return scenario_path, policy_path, trace_path


def command(binary, revision, inputs, output, digest=None):
    scenario, policy, trace = inputs
    return [binary, "hsf-stream", "--scenario", scenario, "--policy", policy,
            "--trace", trace, "--trace-sha256", digest or digest_file(trace),
            "--output", output, "--commit", revision]


def collect_wire(path, inputs, case, revision):
    scenario, policy, trace = inputs
    events = []
    controls = []
    commits = []
    knowledge = [dict(status="unknown") for _ in case["offers"]]
    states = {}
    replies = {}
    footer = None
    sequence = 0
    with path.open("rb") as f:
        head = json.loads(f.readline())
        assert head == dict(record="header", schema_version=2, commit=revision,
                            scenario_sha256=digest_file(scenario), policy_sha256=digest_file(policy),
                            trace_sha256=digest_file(trace)), head
        for line in f:
            row = json.loads(line)
            tag = row["record"]
            assert footer is None, "data after footer"
            if tag == "event":
                event = row["event"]
                assert event["sequence"] == sequence
                events.append(event)
                sequence += 1
            elif tag == "control":
                control = row["control"]
                assert control["sequence"] == sequence
                controls.append(control)
                sequence += 1
            elif tag == "terminal":
                assert row["packet"] not in states
                states[row["packet"]] = row["state"]
            elif tag == "commit":
                commits.append(row["commit"])
            elif tag == "response":
                request = row["request_id"]
                packet = row["packet"]
                assert packet == request + REPLY
                assert packet not in replies
                offer = row["offer"]
                replies[packet] = dict(id=packet, request_id=request, source=offer["source"],
                                       destination=offer["destination"], bytes=offer["bytes"])
            elif tag == "confirmation":
                request = row["request_id"]
                assert knowledge[request]["status"] == "unknown"
                knowledge[request] = dict(status="confirmed", response_id=request + REPLY,
                                          cycle=row["cycle"])
            elif tag == "footer":
                footer = row
            else:
                raise AssertionError(f"unexpected HSF output format: {tag}")
    expected = len(case["offers"])
    assert states.keys() == set(range(expected)) | replies.keys()
    assert footer["event_count"] == sequence and footer["terminal_count"] == len(states)
    engine = {key: footer[key] for key in ("horizon_cycles", "last_progress_cycle", "counts")}
    engine.update(events=events, controls=controls, packets=[states[i] for i in range(expected)])
    return dict(engine=engine, commits=commits, knowledge=knowledge,
                responses=[dict(replies[i], state=states[i]) for i in sorted(replies)],
                request_counts=footer["request_counts"], response_counts=footer["response_counts"])


def reject(binary, revision, inputs, output, digest=None):
    save = output.read_bytes()
    launched = subprocess.run(command(binary, revision, inputs, output, digest),
                              check=False, capture_output=True)
    assert launched.returncode != 0 and launched.stderr, launched
    assert output.read_bytes() == save, "failed publication changed previous output"
    return launched.stderr.decode("utf-8").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = []
    fixtures = {name: case for name, case in gathered()
                if case["profile"] == "hsf" and not name.startswith("V08-")
                and name not in {"V05-unknown-ingress", "V05-untrusted-control"}}
    for name, case in fixtures.items():
        directory = args.out / name
        directory.mkdir()
        primary = reference(case, args.adapter.resolve())
        assert "error" not in primary, (name, primary)
        inputs = prepare(case, directory)
        output = directory / "result.jsonl"
        repeat = directory / "repeat.jsonl"
        subprocess.run(command(args.binary.resolve(), args.revision, inputs, output), check=True)
        subprocess.run(command(args.binary.resolve(), args.revision, inputs, repeat), check=True)
        assert output.read_bytes() == repeat.read_bytes(), f"{name} repeatability"
        if os.name == "posix":
            assert not output.stat().st_mode & 0o077, f"{name} output permissions"
        streamed = collect_wire(output, inputs, case, args.revision)
        if primary != streamed:
            problem = first_difference(primary, streamed)
            (directory / "difference.json").write_bytes(canonical(problem))
            raise AssertionError((name, problem))
        report.append(dict(case=name, offers=len(case["offers"]), normalized_sha256=hashlib.sha256(
            canonical(streamed)).hexdigest(), stream_sha256=digest_file(output)))

    directory = args.out / "negative"
    directory.mkdir()
    case = fixtures["V06-replay-before-after"]
    inputs = prepare(case, directory)
    output = directory / "sentinel"
    output.write_bytes(b"existing evidence\n")
    result = [reject(args.binary.resolve(), args.revision, inputs, output, "0" * 64)]
    scenario, policy, trace = inputs
    previous = trace.read_bytes().splitlines(keepends=True)
    for index, invalid in ((1, {"id": 7}), (2, {"replay_of": 2}), (2, {"cycle": 0}),
                            (3, {"replay_of": 1})):
        records = previous.copy()
        record = json.loads(records[index])
        record.update(invalid)
        records[index] = canonical(record)
        trace.write_bytes(b"".join(records))
        result.append(reject(args.binary.resolve(), args.revision, (scenario, policy, trace), output))
    trace.write_bytes(b"".join(previous))
    for protected in (policy, trace):
        linked = directory / f"alias-{protected.stem}"
        linked.symlink_to(protected.resolve())
        result.append(reject(args.binary.resolve(), args.revision, inputs, linked))

    (args.out / "parity.json").write_bytes(canonical({"schema_version": 1, "cases": report,
                                                      "negative_diagnostics": result}))
    print(f"HSF stream: {len(report)} exact comparisons and {len(result)} refusals verified")


if __name__ == "__main__":
    main()

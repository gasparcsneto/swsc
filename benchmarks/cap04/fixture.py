"""Materialize the pinned synthetic CAP-04 trace and scenarios."""
import argparse
import json
from pathlib import Path


def fixture(output):
    output.mkdir(parents=True, exist_ok=True)
    addresses = range(256)
    scenario = {
        "schema_version": 1,
        "geometry": {"width": 16, "height": 16},
        "tiles": [{"id": tile, "kind": "compute"} for tile in addresses],
        "links": [
            {"from": source, "to": dest, "bytes_per_cycle": 16, "latency_cycles": 2}
            for source in addresses for dest in addresses
            if abs(source % 16 - dest % 16) + abs(source // 16 - dest // 16) == 1
        ],
        "queues": {"admission": 1, "injection": 4, "directional": 4, "reception": 4, "service": 1, "response": None},
        "max_packet_bytes": 32,
        "routing": "xy",
        "faults": {"tiles": [], "links": []},
        "timing": {"duration_cycles": 4096, "drain_cycles": 10000, "ingress_cycles": 0, "service_cycles": 0},
        "traffic": {
            "traffic_seed": 0, "fault_seed": 0, "algorithm": "splitmix64", "algorithm_version": 1,
            "pattern": "explicit", "load_numerator": 0, "load_denominator": 100, "packet_bytes": 32,
            "attempt_limit": 65536,
        },
        "policy": {"mode": "baseline", "initial_epoch": 0, "replay": None, "contexts": [], "objects": [], "rules": [], "revocations": []},
    }
    for mode in ("xy", "up_down"):
        scenario["routing"] = mode
        with (output / f"{mode}.json").open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(scenario) + "\n")
    with (output / "trace.jsonl").open("x", encoding="utf-8") as trace:
        trace.write('{"record":"header","schema_version":1}\n')
        for ident in range(65536):
            source = ident % 256
            row = {"bytes": 32, "cycle": ident // 16, "destination": source ^ 0x88, "id": ident, "source": source}
            trace.write(json.dumps(row, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    fixture(parser.parse_args().output)

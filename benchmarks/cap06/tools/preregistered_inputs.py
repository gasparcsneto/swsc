#!/usr/bin/env python3
"""Independent CAP input oracle for the SWSC phase 2 preregistration."""

import argparse
import gzip
import hashlib
import json
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

SCHEMA_VERSION = 1
GENERATOR = "swsc-preregistered-inputs"
GENERATOR_VERSION = 1
MODULUS = 1 << 64
MASK = MODULUS - 1
STEP = 0x9E3779B97F4A7C15
MIX_FIRST = 0xBF58476D1CE4E5B9
MIX_SECOND = 0x94D049BB133111EB
DESTINATION_XOR = 0xD1B54A32D192ED03
WARM_END = 1_000
OFFER_END = 11_000
HORIZON = 21_000
HEADER_BYTES = 16


@dataclass(frozen=True)
class Profile:
    n: int
    seed: int
    load: int
    expected_offered: int
    expected_warmup: int
    h_p1: bool = False
    packet_bytes: int = 32


PROFILES = {
    "hp1-seed0": Profile(16, 0, 5, 70_156, 6_392, h_p1=True),
    "mesh8-seed29": Profile(8, 29, 25, 175_483, 16_003),
    "mesh16-seed29": Profile(16, 29, 25, 703_522, 63_751),
}


class SplitMix64:
    def __init__(self, seed):
        self.state = seed & MASK

    def next(self):
        self.state = (self.state + STEP) & MASK
        value = self.state
        value = ((value ^ (value >> 30)) * MIX_FIRST) & MASK
        value = ((value ^ (value >> 27)) * MIX_SECOND) & MASK
        return value ^ (value >> 31)

    def below(self, upper):
        if not 0 < upper <= MODULUS:
            raise ValueError(f"sampling upper bound outside (0, 2^64]: {upper}")
        cutoff = MODULUS - MODULUS % upper
        while True:
            word = self.next()
            if word < cutoff:
                return word % upper


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def profile_partitions(profile):
    positions = tuple(range(profile.n**2))
    if profile.h_p1:
        sources = tuple(tile for tile in positions if tile % profile.n < profile.n // 2)
        destinations = tuple(tile for tile in positions if tile % profile.n >= profile.n // 2)
        return sources, destinations
    return positions, positions


def offers(profile, pattern):
    if profile.h_p1 and pattern != "uniform":
        raise ValueError("H-P1 prescribes uniform destinations over the memory half")
    sources, destinations = profile_partitions(profile)
    offer_rng = SplitMix64(profile.seed)
    destination_rng = SplitMix64(profile.seed ^ DESTINATION_XOR)
    hotspot = (profile.n // 2) * (profile.n + 1)
    per_source = {
        source: tuple(tile for tile in destinations if tile != source)
        for source in sources
    }
    without_hotspot = {
        source: tuple(tile for tile in allowed if tile != hotspot)
        for source, allowed in per_source.items()
    }
    attempt = 0
    for cycle in range(OFFER_END):
        for source in sources:
            if offer_rng.below(100) >= profile.load:
                continue
            allowed = per_source[source]
            if pattern == "hotspot" and source != hotspot:
                if destination_rng.below(2) == 0:
                    destination = hotspot
                else:
                    allowed = without_hotspot[source]
                    destination = allowed[destination_rng.below(len(allowed))]
            else:
                destination = allowed[destination_rng.below(len(allowed))]
            yield {
                "id": attempt,
                "cycle": cycle,
                "source": source,
                "destination": destination,
                "bytes": profile.packet_bytes,
            }
            attempt += 1


def edges(n):
    return sorted(
        (tile, adjacent)
        for tile in range(n * n)
        for adjacent in (tile + 1, tile + n)
        if adjacent < n * n
        and abs(tile % n - adjacent % n) + abs(tile // n - adjacent // n) == 1
    )


def shuffled(items, seed):
    items = list(items)
    random = SplitMix64(seed)
    for index in range(len(items) - 1, 0, -1):
        selected = random.below(index + 1)
        items[index], items[selected] = items[selected], items[index]
    return items


def map_definition(name, failed_tiles=(), failed_edges=()):
    return {
        "id": name,
        "failed_tiles": sorted(failed_tiles),
        "failed_edges": [list(edge) for edge in sorted(failed_edges)],
    }


def maps(profile):
    n = profile.n
    if not profile.h_p1:
        cut = lambda y: (y * n + n // 2 - 1, y * n + n // 2)
        return [
            map_definition("M0"),
            map_definition("M1", failed_edges=[(n + 1, n + 2)]),
            map_definition("M2", failed_edges=[(0, 1), (n * (n - 1), n * (n - 1) + 1),
                                               (n - 2, n - 1), (n * n - 2, n * n - 1)]),
            map_definition("M3", failed_edges=[cut(y) for y in range(n // 2 - 2, n // 2 + 2)]),
            map_definition("M4", failed_edges=[cut(y) for y in range(n)]),
        ]

    positions = list(range(n * n))
    links = edges(n)
    concentrated_tiles = sorted(positions, key=lambda tile: (abs(tile % n - 7), tile))
    concentrated_links = sorted(links, key=lambda edge: (abs(edge[0] % n + edge[1] % n - 15), edge))
    dispersed_tiles = shuffled(positions, profile.seed ^ MIX_SECOND)
    dispersed_links = shuffled(links, profile.seed ^ MIX_FIRST)
    result = [map_definition("control-0")]
    for percent in (1, 5, 10):
        tile_count = (len(positions) * percent + 50) // 100
        edge_count = (len(links) * percent + 50) // 100
        result.extend([
            map_definition(f"tile-concentrated-{percent}", failed_tiles=concentrated_tiles[:tile_count]),
            map_definition(f"tile-dispersed-{percent}", failed_tiles=dispersed_tiles[:tile_count]),
            map_definition(f"edge-concentrated-{percent}", failed_edges=concentrated_links[:edge_count]),
            map_definition(f"edge-dispersed-{percent}", failed_edges=dispersed_links[:edge_count]),
        ])
    return result


def connectivity(profile, fault_map):
    count = profile.n**2
    parents = list(range(count))
    missing = set(fault_map["failed_tiles"])
    failed_edges = {tuple(edge) for edge in fault_map["failed_edges"]}

    def root(tile):
        while parents[tile] != tile:
            parents[tile] = parents[parents[tile]]
            tile = parents[tile]
        return tile

    for a, b in edges(profile.n):
        if a not in missing and b not in missing and (a, b) not in failed_edges:
            parents[root(b)] = root(a)
    components = {}
    for tile in range(count):
        if tile not in missing:
            representative = root(tile)
            components[representative] = components.get(representative, 0) + 1

    sources, destinations = profile_partitions(profile)
    reachable = sum(
        root(source) == root(destination)
        for source in sources if source not in missing
        for destination in destinations if destination not in missing
    )
    operational_pairs = len(set(sources) - missing) * len(set(destinations) - missing)
    return {
        "total_pairs": len(sources) * len(destinations),
        "operational_pairs": operational_pairs,
        "reachable_pairs": reachable,
        "largest_component": max(components.values(), default=0),
        "component_count": len(components),
    }


def scenario_for(profile, pattern, fault_map):
    n = profile.n
    _, memory_tiles = profile_partitions(profile)
    memory_tiles = set(memory_tiles) if profile.h_p1 else set()
    directed = sorted(direction for a, b in edges(n) for direction in ((a, b), (b, a)))
    failed_directed = sorted(
        direction for a, b in fault_map["failed_edges"] for direction in ((a, b), (b, a))
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "geometry": {"width": n, "height": n},
        "tiles": [{"id": tile, "kind": "memory" if tile in memory_tiles else "compute"}
                  for tile in range(n * n)],
        "links": [{"from": a, "to": b, "bytes_per_cycle": 16, "latency_cycles": 2}
                  for a, b in directed],
        "queues": {"admission": 1, "injection": 4, "directional": 4, "reception": 4,
                   "service": 1, "response": None},
        "max_packet_bytes": profile.packet_bytes,
        "routing": "up_down",
        "faults": {"tiles": fault_map["failed_tiles"],
                   "links": [{"from": a, "to": b} for a, b in failed_directed]},
        "timing": {"duration_cycles": OFFER_END, "drain_cycles": HORIZON - OFFER_END,
                   "ingress_cycles": 0, "service_cycles": 0},
        "traffic": {
            "traffic_seed": profile.seed, "fault_seed": profile.seed,
            "algorithm": "splitmix64", "algorithm_version": 1, "pattern": pattern,
            "load_numerator": profile.load, "load_denominator": 100,
            "packet_bytes": profile.packet_bytes, "attempt_limit": profile.expected_offered,
        },
        "policy": {"mode": "baseline", "initial_epoch": 0, "replay": None,
                   "contexts": [], "objects": [], "rules": [], "revocations": []},
    }


@contextmanager
def output_stream(path):
    with path.open("wb") as stream:
        if path.suffix == ".gz":
            with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
                yield compressed
        else:
            yield stream


def write_trace(profile_name, pattern, path, prefix):
    profile = PROFILES[profile_name]
    if prefix is not None and not 0 <= prefix < profile.expected_offered:
        raise ValueError("a technical prefix must be shorter than the full preregistered trace")

    header = canonical({"record": "header", "schema_version": SCHEMA_VERSION})
    original_digest = hashlib.sha256(header)
    materialized_digest = hashlib.sha256(header)
    full_rows = 0
    warmup = 0
    selected_rows = 0
    selected_warmup = 0
    first = last = None
    with output_stream(path) as output:
        output.write(header)
        for row in offers(profile, pattern):
            encoded = canonical(row)
            full_rows += 1
            warmup += row["cycle"] < WARM_END
            original_digest.update(encoded)
            if prefix is None or selected_rows < prefix:
                output.write(encoded)
                materialized_digest.update(encoded)
                selected_rows += 1
                selected_warmup += row["cycle"] < WARM_END
                if first is None:
                    first = row
                last = row
    if (full_rows, warmup) != (profile.expected_offered, profile.expected_warmup):
        raise ValueError(f"unexpected original cardinality: {full_rows}, warm-up {warmup}")
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "profile": profile_name,
        "parameters": asdict(profile),
        "pattern": pattern,
        "status": "preregistered_input" if prefix is None else "technical_prefix_only",
        "window": {"warmup_end": WARM_END, "offers_end": OFFER_END, "horizon": HORIZON},
        "rows": selected_rows,
        "warmup_rows": selected_warmup,
        "measurement_rows": selected_rows - selected_warmup,
        "sha256": materialized_digest.hexdigest(),
        "original_rows": full_rows,
        "original_measurement_rows": full_rows - warmup,
        "original_sha256": original_digest.hexdigest(),
        "first_offer": first,
        "last_offer": last,
        "maps": [{"map": declaration, "connectivity": connectivity(profile, declaration)}
                 for declaration in maps(profile)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--pattern", choices=("uniform", "hotspot"), default="uniform")
    parser.add_argument("--trace", type=Path, required=True, help="LF NDJSON, or gzip with .gz suffix")
    parser.add_argument("--prefix", type=int, help="technical initial rows, preserving IDs and cycles")
    parser.add_argument("--scenario", type=Path, help="also write scenario JSON for --map")
    parser.add_argument("--map", dest="map_name", help="map identifier from the preregistration")
    args = parser.parse_args()
    if (args.scenario is None) != (args.map_name is None):
        parser.error("--scenario and --map must be supplied together")
    if args.scenario is not None:
        by_name = {declaration["id"]: declaration for declaration in maps(PROFILES[args.profile])}
        if args.map_name not in by_name:
            parser.error(f"unknown scenario map: {args.map_name}")
        if args.trace.resolve() == args.scenario.resolve():
            parser.error("trace and scenario must be distinct files")
    summary = write_trace(args.profile, args.pattern, args.trace, args.prefix)
    if args.scenario is not None:
        scenario = scenario_for(PROFILES[args.profile], args.pattern, by_name[args.map_name])
        scenario_bytes = canonical(scenario)
        args.scenario.write_bytes(scenario_bytes)
        summary["selected_map"] = args.map_name
        summary["scenario_file_sha256"] = hashlib.sha256(scenario_bytes).hexdigest()
    print(canonical(summary).decode("ascii"), end="")


if __name__ == "__main__":
    main()

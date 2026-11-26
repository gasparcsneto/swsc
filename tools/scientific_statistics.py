#!/usr/bin/env python3
"""Derive exact per-run scientific records and paired inference from pinned inputs."""

import argparse
import hashlib
import os
import sys
import tempfile
from fractions import Fraction
from math import lcm
from pathlib import Path

import campaign
import hsf_result
import regen
import regen_observations as wire


BOOTSTRAP_SEED = 0x6A09E667F3BCC909
BOOTSTRAP_REPLICATES = 10_000
WORD = 1 << 64
MASK = WORD - 1
SEEDS = tuple(range(30))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def histogram(latencies):
    return sorted(latencies.histogram.items())


def scope_histograms(scope):
    if scope is None:
        return None
    return {
        "requests": histogram(scope.requests.latency),
        "responses": histogram(scope.responses.latency) if scope.responses is not None else None,
        "confirmations": histogram(scope.confirmations) if scope.confirmations is not None else None,
    }


def physical_connectivity(scenario):
    """Describe undirected physical connectivity independently of routing."""
    sources = {tile["id"] for tile in scenario["tiles"] if tile["kind"] == "compute"}
    memories = {tile["id"] for tile in scenario["tiles"] if tile["kind"] == "memory"}
    failed = set(scenario["faults"]["tiles"])
    live = {tile["id"] for tile in scenario["tiles"]} - failed
    removed = {tuple(sorted((link["from"], link["to"]))) for link in scenario["faults"]["links"]}
    directed = {(link["from"], link["to"]) for link in scenario["links"]}
    neighbors = {tile: set() for tile in live}
    for source, target in directed:
        if (target, source) in directed and source in live and target in live:
            if tuple(sorted((source, target))) not in removed:
                neighbors[source].add(target)
    visited = set()
    largest = connected = 0
    for tile in sorted(live):
        if tile in visited:
            continue
        component = {tile}
        stack = [tile]
        while stack:
            current = stack.pop()
            for neighbor in neighbors[current] - component:
                component.add(neighbor)
                stack.append(neighbor)
        visited.update(component)
        largest = max(largest, len(component))
        connected += len(component & sources) * len(component & memories)

    def reach(denominator):
        return {"numerator": connected, "denominator": denominator} if denominator else None

    return {
        "largest_operational_component": largest,
        "connected_compute_memory_per_original_pair": reach(len(sources) * len(memories)),
        "connected_compute_memory_per_operational_pair": reach(len(sources & live) * len(memories & live)),
    }


def extract(manifest_path, manifest_sha256, bundle, result, original_sha256):
    """Revalidate the result and publish metrics plus lossless latency frequencies."""
    manifest = regen.read_manifest(manifest_path, manifest_sha256)
    spec = manifest["spec"]
    experiment = spec["experiment"]
    paths, configuration = regen.configuration_for(spec, bundle)
    require(configuration == manifest["configuration"], "configuration differs from manifest")
    expected = manifest["observations"]
    require(expected["sha256"] == original_sha256, "historical result pin differs from manifest")
    header = regen.result_header(spec, configuration)
    schema = header["schema_version"]
    horizon, offered = experiment["horizon"], experiment["offered"]
    measurement, header_bytes = experiment["measurement"], experiment["header_bytes"]
    with regen.regular(result), regen.regular(paths["trace"]):
        if schema == 1:
            verified = campaign.stream_summary(result, header, offered, expected_horizon=horizon)
            limit = campaign.MAX_LINE
        else:
            controls = configuration["policy"]["hsf"]["controls"]
            verified = hsf_result.stream_summary(
                result, header, offered, expected_horizon=horizon, expected_controls=controls,
            )
            limit = hsf_result.MAX_LINE
        require(verified["sha256"] == original_sha256, "result bytes differ from historical pin")
        cycles, payloads = wire._read_trace(paths["trace"], schema, horizon, offered,
                                           header["trace_sha256"], header_bytes)
        observation = wire.ResultObservations(schema, cycles, payloads, horizon, measurement, header_bytes)
        with result.open("rb") as source:
            for raw, row in wire._raw_rows(source, limit):
                observation.accept(raw, row)
        observed = {
            **verified,
            **observation.finished(verified),
            "result_schema_version": schema,
            "trace_sha256": header["trace_sha256"],
            "header_bytes": header_bytes,
            "measurement": measurement,
        }
    require(observed == expected, "result observations differ from pinned manifest")
    regen.verify_live_bundle(paths, spec)
    scenario = configuration["scenario"]
    common = {key: value for key, value in scenario.items() if key not in {"routing", "faults"}}
    factors = {
        "profile": spec["profile"],
        "width": scenario["geometry"]["width"],
        "height": scenario["geometry"]["height"],
        "pattern": scenario["traffic"]["pattern"],
        "load_numerator": scenario["traffic"]["load_numerator"],
        "load_denominator": scenario["traffic"]["load_denominator"],
        "packet_bytes": scenario["traffic"]["packet_bytes"],
        "routing": scenario["routing"],
        "faults_sha256": hashlib.sha256(regen.canonical(scenario["faults"])).hexdigest(),
        "routing_comparison_sha256": hashlib.sha256(regen.canonical(common)).hexdigest(),
    }
    return {
        "schema_version": 1,
        "id": spec["id"],
        "profile": spec["profile"],
        "manifest_sha256": manifest_sha256,
        "original_sha256": original_sha256,
        "experiment": experiment,
        "factors": factors,
        "physical_connectivity": physical_connectivity(scenario),
        "input_pins": spec["inputs"],
        "observations": observed,
        "latency_histograms": {
            "global": scope_histograms(observation.all_packets),
            "cohort": scope_histograms(observation.cohort),
        },
    }


def splitmix64(state):
    state = (state + 0x9E3779B97F4A7C15) & MASK
    word = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    word = ((word ^ (word >> 27)) * 0x94D049BB133111EB) & MASK
    return state, word ^ (word >> 31)


def bootstrap_indices(size):
    """Protocol draw order, reset independently for each contrast."""
    ceiling = WORD - WORD % size
    state = BOOTSTRAP_SEED
    for _ in range(BOOTSTRAP_REPLICATES):
        indices = []
        while len(indices) < size:
            state, word = splitmix64(state)
            if word < ceiling:
                indices.append(word % size)
        yield indices


def bootstrap(values):
    """Use a common exact integer scale to avoid floating-point rank changes."""
    size = len(values)
    require(size >= 2, "bootstrap requires at least two defined pairs")
    scale = lcm(*(value.denominator for value in values))
    integers = [value.numerator * (scale // value.denominator) for value in values]
    estimate = Fraction(sum(integers), scale * size)
    draws = sorted(sum(integers[i] for i in row) for row in bootstrap_indices(size))
    return estimate, (
        Fraction(draws[(25 * len(draws) + 999) // 1000 - 1], scale * size),
        Fraction(draws[(975 * len(draws) + 999) // 1000 - 1], scale * size),
    )


def ratio(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def metric(record, path):
    if path[0] == "physical_connectivity":
        value = record["physical_connectivity"]
        path = path[1:]
    else:
        value = record["observations"]
    for key in path:
        if value is None:
            return None
        require(isinstance(value, dict) and key in value, "unknown contrast metric")
        value = value[key]
    if value is None:
        return None
    if type(value) is int:
        return Fraction(value)
    require(isinstance(value, dict) and value.keys() == {"numerator", "denominator"}
            and type(value["numerator"]) is int and type(value["denominator"]) is int
            and value["denominator"] > 0, "contrast metric must be an integer, rational or null")
    return Fraction(value["numerator"], value["denominator"])


def summarize_contrast(spec, records):
    """Keep missing executions distinct from observed, undefined metrics."""
    keys = {"id", "stratum", "negative", "positive", "negative_route", "positive_route", "metric", "primary"}
    require(isinstance(spec, dict) and spec.keys() == keys and type(spec["primary"]) is bool,
            "invalid contrast")
    require(isinstance(spec["metric"], list) and spec["metric"]
            and all(isinstance(key, str) and key for key in spec["metric"]), "invalid metric path")
    require(isinstance(spec["stratum"], dict) and spec["stratum"],
            "contrast needs a declared stratum")
    sources = (spec["negative"], spec["positive"])
    for source in sources:
        require(isinstance(source, list) and len(source) == len(SEEDS)
                and all(isinstance(item, str) and item for item in source)
                and len(set(source)) == len(SEEDS),
                "contrast needs a distinct planned ID for each of the 30 seeds")
    require(not set(sources[0]) & set(sources[1]), "contrast arms must use distinct runs")
    rows, differences = [], []
    invariant_factors = ("width", "height", "pattern", "load_numerator", "load_denominator", "packet_bytes")
    observed_stratum = None
    for seed, negative_id, positive_id in zip(SEEDS, *sources, strict=True):
        arms = [
            (records.get(negative_id), spec["negative_route"]),
            (records.get(positive_id), spec["positive_route"]),
        ]
        values = []
        for item, route in arms:
            if item is None:
                values.append(None)
                continue
            require(item["experiment"]["traffic_seed"] == seed, "run seed differs from planned pair")
            factors = item["factors"]
            require(factors["routing"] == route, "run route differs from planned arm")
            require(all(key in factors and factors[key] == value for key, value in spec["stratum"].items()),
                    "run factors differ from planned stratum")
            condition = tuple(factors[key] for key in invariant_factors)
            if observed_stratum is None:
                observed_stratum = condition
            require(condition == observed_stratum, "run factors vary inside one contrast")
            values.append(metric(item, spec["metric"]))
        if all(item is not None for item, _ in arms):
            left, right = (item for item, _ in arms)
            require(left["input_pins"]["trace"]["sha256"] == right["input_pins"]["trace"]["sha256"],
                    "paired runs must use the same materialized traffic")
            for key in ("horizon", "measurement", "header_bytes", "offered", "generator", "fault_seed"):
                require(left["experiment"][key] == right["experiment"][key],
                        f"paired runs disagree on {key}")
            left_factors, right_factors = left["factors"], right["factors"]
            same_profile = left_factors["profile"] == right_factors["profile"]
            if spec["negative_route"] != spec["positive_route"]:
                require(same_profile, "paired route comparison differs on profile")
                require(left_factors["faults_sha256"] == right_factors["faults_sha256"],
                        "paired route comparison differs on faults_sha256")
            if same_profile:
                require(left_factors["routing_comparison_sha256"] == right_factors["routing_comparison_sha256"],
                        "paired comparison differs on the scenario envelope")
        delta = None
        if all(value is not None for value in values):
            delta = values[1] - values[0]
            differences.append(delta)
        rows.append({
            "seed": seed,
            "negative": {"id": negative_id, "available": arms[0][0] is not None,
                         "value": ratio(values[0]) if values[0] is not None else None},
            "positive": {"id": positive_id, "available": arms[1][0] is not None,
                         "value": ratio(values[1]) if values[1] is not None else None},
            "difference": ratio(delta) if delta is not None else None,
        })
    all_observed = all(row[arm]["available"] for row in rows for arm in ("negative", "positive"))
    complete = all_observed and len(differences) == len(SEEDS)
    secondary = all_observed and not spec["primary"] and 2 <= len(differences) < len(SEEDS)
    estimate, interval = None, None
    if complete or secondary:
        center, bounds = bootstrap(differences)
        estimate, interval = ratio(center), [ratio(value) for value in bounds]
    result = {
        "id": spec["id"],
        "specification": spec,
        "pairs": rows,
        "defined_pairs": len(differences),
        "interval_scope": "complete" if complete else "secondary" if secondary else None,
        "mean_difference": estimate,
        "interval_95": interval,
        "status": "incomplete_runs" if not all_observed else
                  "complete" if complete else "secondary" if secondary else "inconclusive",
    }
    if spec["primary"]:
        decision = "inconclusive"
        if complete:
            decision = "supports_positive_difference" if bounds[0] > 0 else (
                "refutes_positive_difference" if bounds[1] <= 0 else "inconclusive"
            )
        result["positive_difference_decision"] = decision
    return result


def pinned_json(path, expected, label):
    raw = regen.read_small(path, regen.MAX_INPUT_METADATA)
    require(hashlib.sha256(raw).hexdigest() == expected, f"{label} SHA-256 mismatch")
    return regen.json_object(raw)


def aggregate(plan_path, plan_sha256, index_path, index_sha256, record_root):
    plan = pinned_json(plan_path, plan_sha256, "analysis plan")
    require(plan.keys() == {"schema_version", "runs", "contrasts"}
            and type(plan["schema_version"]) is int and plan["schema_version"] == 1,
            "invalid analysis plan")
    require(isinstance(plan["runs"], list) and isinstance(plan["contrasts"], list),
            "invalid plan lists")
    require(all(isinstance(run, str) and run for run in plan["runs"])
            and len(set(plan["runs"])) == len(plan["runs"]), "invalid or duplicate planned run ID")
    index = pinned_json(index_path, index_sha256, "scientific receipts")
    require(index.keys() == {"schema_version", "plan_sha256", "runs"}
            and type(index["schema_version"]) is int and index["schema_version"] == 1
            and index["plan_sha256"] == plan_sha256
            and isinstance(index["runs"], list), "invalid scientific receipts or plan binding")
    record_root = regen.safe_path(record_root, directory=True)
    records = {}
    seen = set()
    planned = set(plan["runs"])
    for run in index["runs"]:
        require(isinstance(run, dict) and run.keys() == {"id", "record", "sha256"}, "invalid receipt")
        identifier = run["id"]
        require(isinstance(identifier, str) and identifier in planned and identifier not in seen,
                "invalid, unplanned or duplicate receipt run ID")
        seen.add(identifier)
        require(isinstance(run["record"], str) and regen.hex_value(run["sha256"]),
                "planned run requires an immutable result record pin")
        path = regen.child(record_root, run["record"])
        if regen.appeared(path):
            record = pinned_json(path, run["sha256"], "per-run scientific record")
            require(record.get("id") == identifier and type(record.get("schema_version")) is int
                    and record["schema_version"] == 1,
                    "scientific record ID or version differs from plan")
            records[identifier] = {name: record[name] for name in (
                "experiment", "factors", "input_pins", "observations", "physical_connectivity",
            )}
    results = []
    contrast_ids = set()
    for contrast in plan["contrasts"]:
        require(isinstance(contrast, dict) and isinstance(contrast.get("id"), str)
                and contrast["id"] and contrast["id"] not in contrast_ids, "invalid or duplicate contrast ID")
        contrast_ids.add(contrast["id"])
        result = summarize_contrast(contrast, records)
        require(all(row[arm]["id"] in planned for row in result["pairs"] for arm in ("negative", "positive")),
                "contrast references an unplanned run ID")
        results.append(result)
    return {
        "schema_version": 1,
        "plan_sha256": plan_sha256,
        "receipts_sha256": index_sha256,
        "planned_runs": len(planned),
        "available_runs": len(records),
        "bootstrap": {
            "seed": BOOTSTRAP_SEED, "replicates": BOOTSTRAP_REPLICATES,
            "resampling": "splitmix64-rejection-with-replacement", "interval_rank": "nearest_rank",
        },
        "contrasts": results,
    }


def publish(path, payload):
    """Commit a canonical object exclusively; an identical retry keeps the file."""
    output = regen.safe_path(path)
    digest = hashlib.sha256(payload).hexdigest()

    def verify_existing():
        require(regen.hash_file(output) == (digest, len(payload)),
                "existing statistics output differs")

    if regen.appeared(output):
        verify_existing()
        return
    with tempfile.TemporaryDirectory(prefix=".statistics-", dir=output.parent) as temporary:
        staging = Path(temporary) / "object.json"
        regen.write_file(staging, payload)
        try:
            os.link(staging, output, follow_symlinks=False)
        except FileExistsError:
            verify_existing()
        regen.sync_directory(output.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    per_run = commands.add_parser("extract")
    for argument in ("manifest", "bundle", "result"):
        per_run.add_argument("--" + argument, type=Path, required=True)
    per_run.add_argument("--manifest-sha256", required=True)
    per_run.add_argument("--original-sha256", required=True)
    per_run.add_argument("--output", type=Path)
    paired = commands.add_parser("aggregate")
    paired.add_argument("--plan", type=Path, required=True)
    paired.add_argument("--plan-sha256", required=True)
    paired.add_argument("--receipts", type=Path, required=True)
    paired.add_argument("--receipts-sha256", required=True)
    paired.add_argument("--records", type=Path, required=True)
    paired.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "extract":
            result = extract(args.manifest, args.manifest_sha256, args.bundle, args.result, args.original_sha256)
        else:
            result = aggregate(args.plan, args.plan_sha256, args.receipts, args.receipts_sha256, args.records)
        payload = regen.canonical(result)
        if args.output is not None:
            publish(args.output, payload)
        else:
            sys.stdout.buffer.write(payload)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"statistics: {error}\n")


if __name__ == "__main__":
    main()

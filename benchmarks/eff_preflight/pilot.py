#!/usr/bin/env python3
"""Exercise a local evidence batch without starting the scientific campaign."""

import argparse
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import archive_result
import evidence_index
import regen
import scientific_statistics

REVISION = "e1b33e333691e0c06fbe736e64b64512124dbeed"
BINARY_SHA = "34ece4322b82ae7fb3af908fd1ea8afd40d7120317c7a98e11df153ab9d416b9"
BASELINE = ("eff-8-M1-hotspot-5-128-up_down-7", "eff-8-M3-hotspot-25-32-up_down-15")
HSF = ("V06-replay-before-after", "V06-response-congested")


def measure(function, *args, **kwargs):
    start = time.monotonic_ns()
    result = function(*args, **kwargs)
    return result, time.monotonic_ns() - start


def pin(path, root=None):
    digest, size = regen.hash_file(path)
    return {"path": path.relative_to(root).as_posix() if root is not None else path.name,
            "sha256": digest, "bytes": size}


def publish(path, value):
    regen.write_file(path, regen.canonical(value))
    return regen.hash_file(path)[0]


def details(name, scenario, trace, policy, references, bundle):
    config = regen.json_object(scenario.read_bytes())
    with trace.open("rb") as file:
        offered = sum(1 for _ in file) - 1
    source = {}
    for key, path in {"scenario": scenario, "trace": trace, "policy": policy}.items():
        mapped = None
        if path is not None:
            target = bundle / (name + "-" + key)
            regen.write_file(target, path.read_bytes())
            mapped = {k: v for k, v in pin(target).items() if k != "bytes"}
        source[key] = mapped
    return {
        "id": name, "profile": "hsf" if policy else "baseline", "config": config,
        "inputs": source, "offered": offered, "expected": references[name],
    }


def inputs(args, bundle):
    diversity = json.loads((args.diversity / "diversity.json").read_bytes())
    refs = {row["id"]: row["result_sha256"] for row in diversity["cases"]}
    for name in BASELINE:
        yield details(name, args.diversity / f"{name}.scenario.json",
                      args.diversity / f"{name}.offers.jsonl", None, refs, bundle)
    hsf = json.loads((ROOT / "benchmarks/hsf_cap/records/directed-parity.json").read_bytes())
    refs = {row["case"]: row["stream_sha256"] for row in hsf["cases"]}
    for name in HSF:
        directory = args.hsf / name
        yield details(name, directory / "scenario.json", directory / "trace.jsonl",
                      directory / "policy.json", refs, bundle)


def provenance(source, attestation):
    receipt = regen.json_object(attestation.read_bytes())
    if receipt["source_commit"] != REVISION:
        raise ValueError("pilot source attestation differs from the historical revision")
    return {
        "source_commit": REVISION, "wire_commit": REVISION, "binary_sha256": BINARY_SHA,
        "rustc_vv": subprocess.check_output(["rustc", "-vV"], text=True).strip(),
        "cargo_version": subprocess.check_output(["cargo", "-V"], text=True).strip(),
        "source_files": {name: regen.hash_file(source / name)[0] for name in receipt["blobs"]},
    }


def plan_row(row):
    fields = {
        "id": row["id"], "profile": row["profile"], "offered": row["offered"],
        "traffic_seed": row["config"]["traffic"]["traffic_seed"],
        "fault_seed": row["config"]["traffic"]["fault_seed"],
    }
    for name, arg in row["inputs"].items():
        if arg is not None:
            fields[name] = arg["path"]
            fields[f"{name}_sha256"] = arg["sha256"]
    return fields


def run(row, args, artifacts, bundle, prov, attestation_sha):
    name, profile, config = row["id"], row["profile"], row["config"]
    output = artifacts / f"{name}.jsonl"
    plan = plan_row(row)
    command = [
        args.binary, "hsf-stream" if profile == "hsf" else "stream",
        "--scenario", bundle / plan["scenario"], "--trace", bundle / plan["trace"],
        "--trace-sha256", plan["trace_sha256"], "--output", output, "--commit", REVISION,
    ]
    if profile == "hsf":
        command.extend(("--policy", bundle / plan["policy"]))
    _, simulation_ns = measure(subprocess.run, command, check=True, stdout=subprocess.DEVNULL)
    original = pin(output, artifacts)
    if original["sha256"] != row["expected"]:
        raise ValueError(f"{name}: simulator changed the expected reference")
    header = config["traffic"]
    spec = {
        "schema_version": 1, "id": name, "profile": profile, "provenance": prov,
        "inputs": row["inputs"], "experiment": {
            "traffic_seed": header["traffic_seed"], "fault_seed": header["fault_seed"],
            "generator": {"algorithm": header["algorithm"], "version": header["algorithm_version"]},
            "horizon": sum(config["timing"][k] for k in ("duration_cycles", "drain_cycles")),
            "offered": row["offered"], "measurement": [128, 512] if profile == "baseline" else None,
            "header_bytes": 16, "classification": "local_technical_preflight",
            "source_evidence": row["expected"],
        },
    }
    specfile = bundle / f"{name}.spec.json"
    publish(specfile, spec)
    manifest = artifacts / f"{name}.manifest.json"
    manifest_sha, capture_ns = measure(
        regen.capture, specfile, output, bundle, manifest, args.source, args.binary,
        source_attestation=(args.attestation, attestation_sha),
    )
    stats, stat_ns = measure(
        scientific_statistics.extract, manifest, manifest_sha, bundle, output, original["sha256"],
    )
    obj = artifacts / f"{name}.object-e.json"
    publish(obj, stats)
    coded = artifacts / f"{name}.swsc-codec"
    _, encode_ns = measure(subprocess.run, [args.codec, "encode", output, coded], check=True)
    restored = artifacts / f"{name}.restored"
    _, decode_ns = measure(subprocess.run, [args.codec, "decode", coded, restored], check=True)
    if regen.hash_file(restored) != regen.hash_file(output):
        raise ValueError(f"{name}: restored bytes disagree")
    _, archive_ns = measure(
        archive_result.publish, output, artifacts / "cas", original["sha256"],
    )
    archive_dir = artifacts / "cas" / original["sha256"]
    return {
        "id": name, "profile": profile, "offers": row["offered"],
        "original": {k: original[k] for k in ("bytes", "sha256")},
        "artefacts": [
            {"kind": "raw", **original},
            {"kind": "regeneration_manifest", **pin(manifest, artifacts)},
            {"kind": "other", **pin(obj, artifacts)},
            {"kind": "other", **pin(coded, artifacts)},
            {"kind": "archive_manifest", **pin(archive_dir / "manifest.json", artifacts)},
            {"kind": "archive_payload", **pin(archive_dir / "result.zst", artifacts)},
        ],
        "wall_ns": {"simulation": simulation_ns, "capture": capture_ns, "statistics": stat_ns,
                    "encode": encode_ns, "decode": decode_ns, "archive": archive_ns},
    }


def interrupt(args):
    worker = subprocess.Popen(
        [sys.executable, __file__, "--interrupt-child", *map(str, args)],
        stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True,
    )
    try:
        with selectors.DefaultSelector() as reader:
            reader.register(worker.stdout, selectors.EVENT_READ)
            if not reader.select(timeout=30) or worker.stdout.readline().strip() != "ready":
                raise ValueError("append never reached the second receipt")
        worker.terminate()
        code = worker.wait(timeout=15)
        if code != -15:
            raise ValueError(f"append child did not terminate by signal: {code}")
        return code
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()


def interrupt_child(db, plan_hash, checkpoint, receipts, artifacts):
    original_reader = evidence_index.read_receipt
    calls = 0

    def reading(directory, ident, counters):
        nonlocal calls
        calls += 1
        if calls == 2:
            print("ready", flush=True)
            sys.stdin.read(1)
            raise InterruptedError("pilot child was released without termination")
        return original_reader(directory, ident, counters)

    evidence_index.read_receipt = reading
    evidence_index.append(Path(db), plan_hash, checkpoint, Path(receipts), Path(artifacts), 2)


def settle(args):
    if regen.hash_file(args.binary)[0] != BINARY_SHA:
        raise ValueError("wrong historical simulator binary")
    root = args.out.resolve()
    root.mkdir()
    artifacts = root / "artifacts"
    bundle = root / "bundle"
    receipt_dir = root / "receipts"
    for path in (artifacts, bundle, receipt_dir, artifacts / "cas"):
        path.mkdir()
    rows = list(inputs(args, bundle))
    plan_path = root / "plan.json"
    plan_hash = publish(plan_path, {
        "schema_version": 2, "commit": REVISION, "binary_sha256": BINARY_SHA,
        "runs": list(map(plan_row, rows)),
    })
    prov = provenance(args.source, args.attestation)
    attestation_sha = regen.hash_file(args.attestation)[0]
    measurements = [run(row, args, artifacts, bundle, prov, attestation_sha) for row in rows]
    for (name, ident), record in zip(evidence_index.read_plan(plan_path, plan_hash), measurements, strict=True):
        publish(receipt_dir / f"{name}.json", {
            "schema_version": 1, "id": name, "plan_sha256": plan_hash, "identity": ident,
            "original": record["original"], "artifacts": record["artefacts"],
        })
    database = root / "index.sqlite"
    first = evidence_index.init(database, plan_path, plan_hash)
    anchor = first["checkpoint_sha256"]
    first_batch, first_ns = measure(evidence_index.append, database, plan_hash, anchor,
                                    receipt_dir, artifacts, 2)
    anchor = first_batch["checkpoint_sha256"]
    signal = interrupt((database, plan_hash, anchor, receipt_dir, artifacts))
    prior = evidence_index.audit(database, plan_path, plan_hash, anchor, artifacts,
                                 receipts=receipt_dir)
    if prior["checkpoint"]["indexed"] != 2:
        raise ValueError("interrupted transaction advanced its prefix")
    second_batch, second_ns = measure(evidence_index.append, database, plan_hash, anchor,
                                      receipt_dir, artifacts, 2)
    final = second_batch["checkpoint_sha256"]
    recovered_db = root / "recovered.sqlite"
    recovered, recovered_ns = measure(evidence_index.recover, recovered_db, plan_path, plan_hash,
                                      final, receipt_dir, artifacts, len(rows))
    audited, audit_ns = measure(evidence_index.audit, recovered_db, plan_path, plan_hash,
                                final, artifacts, receipts=receipt_dir, require_complete=True)
    if recovered["checkpoint"] != audited["checkpoint"] or audited["checkpoint_sha256"] != final:
        raise ValueError("restored checkpoint disagrees with reference")
    return {
        "schema_version": 1, "status": "local_technical_preflight_not_c07", "plan_sha256": plan_hash,
        "source_commit": REVISION, "simulator_sha256": BINARY_SHA,
        "codec_sha256": regen.hash_file(args.codec)[0], "cases": measurements,
        "interruption": {"child_exit": signal, "indexed_before_retry": prior["checkpoint"]["indexed"]},
        "first_append": first_batch, "resumed_append": second_batch, "recovery": recovered, "audit": audited,
        "wall_ns": {"append_first": first_ns, "append_retried": second_ns,
                    "index_recovery": recovered_ns, "audit": audit_ns},
    }


def main():
    if sys.argv[1:2] == ["--interrupt-child"]:
        interrupt_child(*sys.argv[2:])
        return
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("binary", "codec", "source", "attestation", "diversity", "hsf", "out"):
        parser.add_argument("--" + argument, type=Path, required=True)
    args = parser.parse_args()
    start = time.monotonic_ns()
    result = settle(args)
    result["wall_ns"]["total"] = time.monotonic_ns() - start
    publish(args.out / "pilot-results.json", result)


if __name__ == "__main__":
    main()

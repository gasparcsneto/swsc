#!/usr/bin/env python3
"""Local, non-campaign audit of the pinned C07 plan and receipt chain."""
import copy
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
import sys
import time

root, authoritative, out = map(Path, sys.argv[1:])
sys.path.insert(0, str(root / "tools"))
import evidence_index as idx

started = time.monotonic()
c07 = root / "benchmarks/c07"
digest = lambda value: hashlib.sha256(value).hexdigest()
canonical = lambda value: json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode() + b"\n"
read = lambda p: json.loads(p.read_bytes())
pins = read(c07 / "execution-candidate-v1.json")
raw = (authoritative / "plan.json").read_bytes()
assert len(raw) == 4_710_077 and digest(raw) == pins["plan_sha256"]
raw_index = (authoritative / "inputs.json").read_bytes()
assert len(raw_index) == 2_833_070 and digest(raw_index) == pins["complete_input_index_sha256"]
material = json.loads(raw_index)
plan = json.loads(raw)
assert plan["commit"] == pins["source_commit"] and plan["binary_sha256"] == pins["binary_sha256"]
assert set(material["runs"]) == {row["id"] for row in plan["runs"]}
assert len(material["trace_groups"]) == 1110
assert len(material["directed_fixtures"]) == 177
members = {row["id"]: row for row in plan["runs"]}
assert len(members) == len(plan["runs"]) == pins["campaign_runs"] == 11070
families = Counter(k.split("-", 1)[0] for k in members)
assert families == {"primary": 9600, "sensitivity": 960, "hp1": 390, "hs2": 120}
assert pins["indexed_campaign_receipts"] == 0
hp1 = read(c07 / "hp1-maps-v1.json")["runs"]
assert len(hp1) == 390 and {x["id"] for x in hp1} == {k for k in members if k.startswith("hp1-")}


def ident(run):
    return {
        "profile": run["profile"], "scenario_sha256": run["scenario_sha256"],
        "trace_sha256": run["trace_sha256"], "policy_sha256": run.get("policy_sha256"),
        "simulator_commit": plan["commit"], "binary_sha256": plan["binary_sha256"],
        "traffic_seed": run["traffic_seed"], "fault_seed": run["fault_seed"], "offered": run["offered"],
    }


entries = [(row["id"], ident(row)) for row in plan["runs"]]
nodes = [
    hashlib.sha256(b"SWSC-EFF-PLAN-LEAF-v1\x00" + canonical(
        {"position": i, "id": name, "identity": value}
    )).digest()
    for i, (name, value) in enumerate(entries, 1)
]
nodes += [hashlib.sha256(b"SWSC-EFF-PLAN-EMPTY-v1\x00").digest()] * (16_384 - len(nodes))
while len(nodes) > 1:
    nodes = [
        hashlib.sha256(b"SWSC-EFF-PLAN-BRANCH-v1\x00" + nodes[i] + nodes[i + 1]).digest()
        for i in range(0, len(nodes), 2)
    ]
merkle = nodes[0].hex()
assert merkle == pins["genesis_plan_root_sha256"]
plan_sha = digest(raw)
genesis = digest(b"SWSC-EFF-INDEX-GENESIS-v1\x00" + bytes.fromhex(plan_sha)
                 + bytes.fromhex(merkle) + len(entries).to_bytes(8, "big"))


def checkpoint(count, head):
    return {"schema_version": 1, "plan_sha256": plan_sha, "plan_root_sha256": merkle,
            "total": len(entries), "indexed": count, "head_sha256": head}


genesis_pin = digest(canonical(checkpoint(0, genesis)))
assert genesis_pin == pins["genesis_checkpoint_sha256"]
all_pairs = read(c07 / "hs2-all-projections-v1.json")
assert all_pairs["candidate_plan_sha256"] == plan_sha
assert all_pairs["candidate_plan_root_sha256"] == merkle
assert all_pairs["candidate_genesis_checkpoint_sha256"] == genesis_pin
assert not all_pairs["campaign_started"] and not all_pairs["c07_execution_ready"]
assert len(all_pairs["pairs"]) == 120
parameters = [(load, seed) for load in (1, 5, 10, 25) for seed in range(30)]
counts = Counter()
for pair, (load, seed) in zip(all_pairs["pairs"], parameters, strict=True):
    assert (pair["load_numerator"], pair["traffic_seed"]) == (load, seed)
    assert pair["name"] == f"hs2-load{load:02d}-seed{seed:02d}"
    base = members[f"primary-n08-M0-uniform-l{load:02d}-b032-xy-s{seed:02d}"]
    hsf = members[f"hs2-n08-M0-uniform-l{load:02d}-b032-hsf-s{seed:02d}"]
    assert (pair["baseline_run_id"], pair["hsf_run_id"]) == (base["id"], hsf["id"])
    assert base["profile"] == "baseline" and hsf["profile"] == "hsf"
    for run, alias, wire in ((base, "baseline", "baseline_v1"), (hsf, "hsf", "hsf_v2")):
        assert run["traffic_seed"] == run["fault_seed"] == seed
        assert run["scenario_sha256"] == pair["scenario_sha256"][alias]
        assert run["trace_sha256"] == pair["trace_sha256"][wire]
        assert run["offered"] == pair["projection"]["offers"]
        trace = material["trace_groups"][Path(run["trace"]).stem]
        assert (trace["trace_sha256"], trace["offered"], trace["warmup_offered"], trace["cohort_offered"]) == (
            run["trace_sha256"], run["offered"], pair["projection"]["warmup_offers"],
            pair["projection"]["measurement_offers"],
        )
        if alias == "hsf":
            assert trace["projection_sha256"] == pair["projection"]["sha256"]
    assert hsf["policy_sha256"] == pair["policy_sha256"]
    content = {key: value for key, value in pair.items() if key != "candidate_binding_sha256"}
    assert digest(canonical({"candidate_plan_sha256": plan_sha, "candidate_plan_root_sha256": merkle,
                             "pair": content})) == pair["candidate_binding_sha256"]
    counts["offered"] += pair["projection"]["offers"]
    counts["cohort"] += pair["projection"]["measurement_offers"]
assert counts == {"offered": 8_657_603, "cohort": 7_869_913}

rejected = []

def reject(name, callback):
    try:
        callback()
    except ValueError:
        rejected.append(name)
    else:
        raise AssertionError(f"unexpectedly accepted {name}")


with tempfile.TemporaryDirectory(prefix="index-qualification-", dir=out) as d:
    scratch = Path(d)
    receipts, artifacts = scratch / "test_only_receipts", scratch / "test_only_artifacts"
    receipts.mkdir()
    artifacts.mkdir()
    portable_plan = authoritative / "plan.json"
    fresh_genesis = idx.recover(scratch / "genesis.sqlite", portable_plan, plan_sha, genesis_pin,
                               receipts, artifacts, 0)
    assert fresh_genesis["checkpoint"] == checkpoint(0, genesis)
    db = scratch / "test_only.sqlite"
    assert idx.init(db, portable_plan, plan_sha)["checkpoint_sha256"] == genesis_pin
    chain = genesis
    checkpoints = {}
    for pos, (run_id, identity) in enumerate(entries[:8], 1):
        name = f"never-a-result-{pos}.bin"
        fixture = f"SYNTHETIC C07 LINK QUALIFICATION ONLY - NO SWSC OUTPUT - {pos}\n".encode()
        (artifacts / name).write_bytes(fixture)
        anchor = {"sha256": digest(fixture), "bytes": len(fixture)}
        receipt = {"schema_version": 1, "id": run_id, "plan_sha256": plan_sha,
                   "identity": identity, "original": anchor,
                   "artifacts": [{"path": name, "kind": "raw", **anchor}]}
        payload = canonical(receipt)
        (receipts / f"{run_id}.json").write_bytes(payload)
        chain = digest(b"SWSC-EFF-INDEX-RECEIPT-v1\x00" + bytes.fromhex(chain)
                       + pos.to_bytes(8, "big") + bytes.fromhex(digest(payload)))
        checkpoints[pos] = digest(canonical(checkpoint(pos, chain)))
    first = idx.append(db, plan_sha, genesis_pin, receipts, artifacts, 3)
    assert first["checkpoint_sha256"] == checkpoints[3]
    second = idx.append(db, plan_sha, checkpoints[3], receipts, artifacts, 5)
    assert second["checkpoint_sha256"] == checkpoints[8] and second["checkpoint"] == checkpoint(8, chain)
    reject("stale_checkpoint", lambda: idx.audit(db, portable_plan, plan_sha, checkpoints[3], artifacts,
                                               receipts=receipts))
    reject("incomplete_corpus", lambda: idx.audit(db, portable_plan, plan_sha, checkpoints[8], artifacts,
                                                receipts=receipts, require_complete=True))
    recovered = scratch / "new.sqlite"
    benchmark = idx.recover(recovered, portable_plan, plan_sha, checkpoints[8], receipts, artifacts, 8)
    baseline = idx.audit(recovered, portable_plan, plan_sha, checkpoints[8], artifacts, receipts=receipts)
    assert baseline["checkpoint"] == benchmark["checkpoint"] == second["checkpoint"]
    altered = receipts / f"{entries[7][0]}.json"
    good = altered.read_bytes()
    mutation = json.loads(good)
    mutation["identity"]["trace_sha256"] = "0" * 64
    altered.write_bytes(canonical(mutation))
    reject("swapped_trace_pin", lambda: idx.recover(scratch / "bad-pin.sqlite", portable_plan, plan_sha,
                                                   checkpoints[8], receipts, artifacts, 8))
    assert not (scratch / "bad-pin.sqlite").exists()
    altered.write_bytes(good)
    changed = artifacts / "never-a-result-8.bin"
    good_output = changed.read_bytes()
    changed.write_bytes(b"x" + good_output[1:])
    reject("same_size_changed_artifact", lambda: idx.audit(recovered, portable_plan, plan_sha,
                                                         checkpoints[8], artifacts, receipts=receipts))
    changed.write_bytes(good_output)
    reject("wrong_plan_pin", lambda: idx.audit(recovered, portable_plan, "0" * 64,
                                             checkpoints[8], artifacts, receipts=receipts))
    assert idx.audit(recovered, portable_plan, plan_sha, checkpoints[8], artifacts,
                     receipts=receipts)["checkpoint_sha256"] == checkpoints[8]

print(json.dumps({
    "candidate_plan_sha256": plan_sha, "independent_merkle_root_sha256": merkle,
    "independent_genesis_checkpoint_sha256": genesis_pin, "plan_positions": len(entries),
    "family_counts": families, "trace_groups": len(material["trace_groups"]), "directed_fixtures": 177,
    "hs2_independent_static_bindings": len(all_pairs["pairs"]),
    "hs2_corresponding_offers": counts,
    "synthetic_fixture_classification": "temporary test only, no authoritative campaign receipts",
    "synthetic_batches": [first["work"], second["work"]],
    "synthetic_recovery": benchmark["work"],
    "synthetic_audit": baseline["work"], "negative_cases_rejected": rejected,
    "campaign_started": False, "indexed_campaign_receipts": 0,
    "elapsed_seconds": round(time.monotonic() - started, 3),
}, sort_keys=True))

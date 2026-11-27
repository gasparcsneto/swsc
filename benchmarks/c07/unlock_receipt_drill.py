#!/usr/bin/env python3
"""Exercise the existing manifest/receipt/checkpoint contracts with synthetic inputs."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

repo, binary, scratch = (Path(value).resolve(strict=True) for value in sys.argv[1:])
sys.path.insert(0, str(repo / "tests"))
sys.path.insert(0, str(repo / "tools"))
from campaign_v2_test import Fixture
import archive_result
import evidence_index as index


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def descriptor(root, path, kind):
    return {"kind": kind, "path": path.relative_to(root).as_posix(),
            "sha256": sha(path), "bytes": path.stat().st_size}


def invoke(arguments, *, failure=False):
    command = [sys.executable, "-B", str(repo / "tools/evidence_index.py"), *map(str, arguments)]
    result = subprocess.run(command, capture_output=True, check=False, timeout=30)
    if failure:
        assert result.returncode == 1
        return result.stderr.decode()
    assert result.returncode == 0, result.stderr.decode()
    return json.loads(result.stdout)


candidate = json.loads((repo / "benchmarks/c07/execution-candidate-v1.json").read_bytes())
assert sha(binary) == candidate["binary_sha256"]
assert binary.stat().st_size == 1_483_736
started = time.monotonic()
with tempfile.TemporaryDirectory(prefix="c07-receipt-drill-", dir=scratch) as folder:
    work = Path(folder)
    fixture = Fixture()
    # unittest's standard helper uses tempfile. Point it to this bounded, private workspace.
    tempfile.tempdir = folder
    try:
        fixture.prepare(binary)
        fixture.plan["commit"] = candidate["source_commit"]
        fixture.add("qualification-only-baseline")
        fixture.add("qualification-only-hsf", profile="hsf", marker=71)
        first = fixture.launch("--batch-size", "1")
        assert first.returncode == 0 and "qualification-only-baseline completed" in first.stdout
        completed = fixture.launch("--batch-size", "1")
        assert completed.returncode == 0
        assert "qualification-only-baseline verified" in completed.stdout
        assert "qualification-only-hsf completed" in completed.stdout
        checked = fixture.launch("--batch-size", "1")
        assert checked.returncode == 0 and checked.stdout.count(" verified") == 2
        # Turn two semantically verified v2 outputs into the existing receipt schema.
        plan_sha = sha(fixture.plan_path)
        assert plan_sha != candidate["plan_sha256"]
        marker = json.loads((fixture.output / ".plan.json").read_bytes())
        assert marker == {"schema_version": 2, "plan_sha256": plan_sha, "runs": 2}
        receipts = work / "test_receipts"
        receipts.mkdir()
        volumes = {}
        for run_id, expected in index.read_plan(fixture.plan_path, plan_sha):
            manifest_path = fixture.output / run_id / "manifest.json"
            scenario_path = fixture.output / run_id / "scenario.json"
            manifest = json.loads(manifest_path.read_bytes())
            run_identity = manifest["identity"]
            assert run_identity["id"] == run_id and run_identity["schema_version"] == 2
            links = {"commit": "simulator_commit", "scenario_input_sha256": "scenario_sha256"}
            for key, value in expected.items():
                name = next((manifest_field for manifest_field, receipt_field in links.items()
                             if receipt_field == key), key)
                assert run_identity.get(name) == value
            assert manifest["scenario_manifest_sha256"] == sha(scenario_path)
            original = {k: manifest["result"][k] for k in ("sha256", "bytes")}
            chunk = fixture.output / ".archives" / original["sha256"]
            archived = archive_result.verify(chunk)
            assert archived == manifest["archive"] and archived["raw"] == original
            parts = [
                descriptor(fixture.output, chunk / "manifest.json", "archive_manifest"),
                descriptor(fixture.output, chunk / "result.zst", "archive_payload"),
                descriptor(fixture.output, manifest_path, "other"),
                descriptor(fixture.output, scenario_path, "other"),
            ]
            (receipts / f"{run_id}.json").write_bytes(index.canonical({
                "schema_version": 1, "id": run_id, "plan_sha256": plan_sha,
                "identity": expected, "original": original, "artifacts": parts,
            }))
            volumes[expected["profile"]] = {"original_bytes": original["bytes"],
                                             "compressed_bytes": archived["compressed"]["bytes"]}
        db = work / "local.sqlite"
        paths = ["--plan", fixture.plan_path, "--plan-sha256", plan_sha]
        genesis = invoke(["init", "--index", db, *paths])
        pair = ["--receipts", receipts, "--artifacts", fixture.output]
        anchor = invoke(["append", "--index", db, "--plan-sha256", plan_sha,
                         "--checkpoint-sha256", genesis["checkpoint_sha256"], "--limit", 2, *pair])
        held = work / "external_checkpoint.txt"
        held.write_text(anchor["checkpoint_sha256"] + "\n")
        # Preserve the originals and use a new directory with artifacts and receipts, no previous SQLite.
        restore = work / "fresh-recovery"
        restore.mkdir()
        shutil.copyfile(fixture.plan_path, restore / "plan.json")
        shutil.copytree(fixture.output, restore / "artifacts", ignore=shutil.ignore_patterns(".campaign.lock"))
        shutil.copytree(receipts, restore / "receipts")
        target = restore / "recovered.sqlite"
        inputs = ["--plan", restore / "plan.json", "--plan-sha256", plan_sha]
        external = ["--checkpoint-sha256", held.read_text().strip()]
        members = ["--receipts", restore / "receipts", "--artifacts", restore / "artifacts"]
        loaded = invoke(["recover", "--index", target, *inputs, *external, *members, "--count", 2])
        audited = invoke(["audit", "--index", target, *inputs, *external, *members, "--require-complete"])
        assert audited["checkpoint"] == loaded["checkpoint"] == anchor["checkpoint"]
        victim = next((restore / "artifacts/.archives").glob("*/result.zst"))
        before = victim.read_bytes()
        victim.write_bytes(before[:-1] + bytes([before[-1] ^ 1]))
        rejection = invoke(["audit", "--index", target, *inputs, *external, *members, "--require-complete"],
                           failure=True)
        assert "artifact SHA-256 mismatch" in rejection
        victim.write_bytes(before)
        assert invoke(["audit", "--index", target, *inputs, *external, *members,
                       "--require-complete"])["checkpoint_sha256"] == held.read_text().strip()
        print(json.dumps({
            "classification": "synthetic_inputs_and_test_plan_only", "campaign_started": False,
            "published_campaign_receipts": 0, "test_plan_sha256": plan_sha,
            "test_checkpoint_sha256": anchor["checkpoint_sha256"], "test_receipt_count": 2,
            "test_archives": volumes, "producer_validated_on_resume": 2,
            "recovered_without_previous_sqlite": True, "same_size_tampering_rejected": True,
            "independent_host_verified": False, "elapsed_seconds": round(time.monotonic()-started,3),
        }, sort_keys=True))
    finally:
        fixture.doCleanups()

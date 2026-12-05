"""Read the documented Debian Research Node receipts from the approved Git tree."""

import hashlib
import json
import os
import subprocess

from .catalog import DIGEST, ORIGIN, SHA, git, require


TASK = "debian-research-node"
DOSSIER = "reports/debian-research-node"
MAX_BYTES = 64 << 10
PREPARATION = "preparacao.json"
QUALIFICATION = "qualificacao-publica.json"

# Exact public summaries independently reviewed and integrated in PR #88.
RECEIPTS = {
    PREPARATION: ("scientific_environment_preparation", "research_edition_debian_u4",
                  "8b14fb45bdd0f4fc3d1fdef1558db888e2de5dbb92ecc1fd83747217e6b71591"),
    QUALIFICATION: ("public_scientific_qualification", "public_qualification_only",
                    "1a6cffa16b623dd07bffd002ad3932cedfb8893e0a42796ec7756580e3d331dd"),
}
MANIFEST = "benchmarks/c07/binary-candidate/manifest.json"
SBOM = "benchmarks/c07/binary-candidate/sbom.json"
CLOUD = "benchmarks/research/qualification-v1.json"


class IncompatibleReceipt(ValueError):
    """The summaries do not match this reader or catalog."""


def read_blob(repo, revision, path):
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
           "GIT_NO_REPLACE_OBJECTS": "1"}
    entry = git(repo, "--no-optional-locks", "ls-tree", "-z", revision, "--", path, env=env).stdout
    if not entry:
        raise FileNotFoundError(path)
    metadata, name = entry.rstrip(b"\0").split(b"\t", 1)
    mode, kind, oid = metadata.decode("ascii").split()
    require(name == path.encode() and mode == "100644" and kind == "blob"
            and SHA.fullmatch(oid), "invalid evidence blob")
    size = int(git(repo, "--no-optional-locks", "cat-file", "-s", oid, env=env).stdout)
    require(0 < size <= MAX_BYTES, "invalid evidence size")
    return git(repo, "--no-optional-locks", "cat-file", "blob", oid, env=env).stdout


def read_receipt(read, name):
    kind, scope, digest = RECEIPTS[name]
    raw = read(f"{DOSSIER}/{name}")
    receipt = json.loads(raw)
    require(isinstance(receipt, dict) and type(receipt.get("schema_version")) is int,
            "invalid receipt schema")
    if (receipt["schema_version"], receipt.get("receipt_type"), receipt.get("scope"),
            receipt.get("task_reference")) != (1, kind, scope, TASK):
        raise IncompatibleReceipt("unsupported receipt schema or task")
    require(hashlib.sha256(raw).hexdigest() == digest, "receipt differs from reviewed content")
    return receipt


def validate_reference(ref, path):
    require(ref["path"] == path and SHA.fullmatch(ref["commit"]) and DIGEST.fullmatch(ref["sha256"]),
            "invalid evidence reference")
    url = f"{ORIGIN.removesuffix('.git')}/blob/{ref['commit']}/{path}"
    require(ref["url"] == url, "evidence URL differs from revision and path")


def check_reference(read, ref, path):
    validate_reference(ref, path)
    # Read the corresponding bytes in the approved tree, not the URL or a PR ref.
    raw = read(path)
    require(hashlib.sha256(raw).hexdigest() == ref["sha256"], "pinned reference hash differs")
    return json.loads(raw)


def summarize(read, task, prep, run):
    source = prep["frozen_simulator_source_commit"]
    if task.agent != "debian" or source not in task.source_revisions:
        raise IncompatibleReceipt("receipt source differs from task catalog")

    validate_reference(prep["executed_runbook"], "reports/swsc-debian-ambiente-isolado.sh")
    validate_reference(run["executed_runbook"], "reports/swsc-debian-u4-seis-casos.sh")
    require(run["preparation_receipt"] == PREPARATION
            and run["pinned_scientific_checkout_commit"] == prep["scientific_checkout_commit"],
            "qualification does not link to preparation")

    owner = prep["owner_report"]
    artifacts = owner["offline_reproduction"]["artifact_sha256"]
    pins = prep["documentary_verification"]
    manifest = check_reference(read, pins["frozen_manifest"], MANIFEST)
    check_reference(read, pins["frozen_sbom"], SBOM)
    require(all(DIGEST.fullmatch(artifacts[key]) for key in ("elf", "manifest", "sbom"))
            and manifest["source_commit"] == source
            and artifacts["elf"] == manifest["binary"]["sha256"]
            and artifacts["manifest"] == pins["frozen_manifest"]["sha256"]
            and artifacts["sbom"] == pins["frozen_sbom"]["sha256"] == manifest["sbom_sha256"],
            "preparation artifacts differ from frozen pins")
    bootstrap = owner["bootstrap"]
    require(bootstrap["result"] == "READY" and bootstrap["offline_resolved"] is True
            and owner["offline_reproduction"]["artifacts_verified_locally"] is True,
            "invalid preparation outcome")

    trial = run["owner_report"]
    results = trial["results"]
    cloud = check_reference(read, run["cloud_reference"], CLOUD)
    cases = cloud["cases"]
    expected = {"cases": len(cases), "offers": sum(case["offers"] for case in cases),
                "raw_bytes": sum(case["raw"]["bytes"] for case in cases),
                "zstandard_bytes": sum(case["zstd"]["bytes"] for case in cases),
                "plan_sha256": cloud["plan_sha256"], "checkpoint_sha256": cloud["checkpoint_sha256"]}
    require(expected["cases"] == cloud["receipt_count"] == 6 and expected["offers"] == 71218
            and cloud["binary_sha256"] == artifacts["elf"] and cloud["campaign_started"] is False
            and run["cloud_reference"]["results"] == expected
            and all(type(results[key]) is type(value) and results[key] == value
                    for key, value in expected.items()),
            "qualification differs from public reference")
    independent = run["limitations"]["independent_recovery_verified"]
    require(independent is False and trial["checks"]["recovery_scope"] == "same_instance"
            and run["limitations"]["campaign_scope"] is False,
            "invalid recovery scope")

    return {
        "provenance": "owner_attestation",
        "documentary_verification": "public_references_matched",
        "preparation": {"bootstrap": bootstrap["result"], "offline_resolved": True,
                        "elf_reproduced": True, "elf_sha256": artifacts["elf"],
                        "source_url": owner["url"]},
        "qualification": {"cases": results["cases"], "offers": results["offers"],
                          "recovery_scope": trial["checks"]["recovery_scope"],
                          "independent_recovery": "pending", "source_url": trial["url"]},
    }


def load_scientific_evidence(repo, revision, tasks):
    """Project evidence into status without calling the operational ledger."""
    result = {"revision": revision, "task_reference": TASK}
    if TASK not in tasks:
        return {**result, "status": "incompatible", "reason": "task_not_in_catalog"}

    def read(path):
        return read_blob(repo, revision, path)

    try:
        prep = read_receipt(read, PREPARATION)
        run = read_receipt(read, QUALIFICATION)
        return {**result, "status": "available", **summarize(read, tasks[TASK], prep, run)}
    except FileNotFoundError:
        return {**result, "status": "unavailable", "reason": "missing_evidence_blob"}
    except IncompatibleReceipt:
        return {**result, "status": "incompatible", "reason": "unsupported_receipt_or_catalog"}
    except (ValueError, TypeError, KeyError, OSError, RecursionError, subprocess.SubprocessError):
        return {**result, "status": "invalid", "reason": "evidence_validation_failed"}

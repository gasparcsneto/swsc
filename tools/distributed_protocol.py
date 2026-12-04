"""Versioned, bounded messages for the SWSC synthetic runtime."""

from __future__ import annotations

import re

from evidence_index import canonical, is_hex, is_uint, json_obj, keys, sha256

VERSION = 1
SCOPE = "swsc-distributed-synthetic"
MAX_TASKS = 64
MAX_WORKERS = 16
MAX_EVENTS = 2048
MAX_SNAPSHOT = 4 << 20
MAX_RECEIPT = 64 << 10
MAX_STAGING_BYTES = 32 << 20


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def label(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", value) is not None


def positive(value, maximum):
    return is_uint(value, maximum + 1) and value > 0


def message(kind, **fields):
    return {"schema_version": VERSION, "scope": SCOPE, "kind": kind, **fields}


def decode(raw, kind, fields):
    value = json_obj(raw)
    validate_message(value, kind, fields)
    require(raw == canonical(value), "noncanonical protocol message")
    return value


def validate_message(value, kind, fields):
    keys(value, ("schema_version", "scope", "kind", *fields), kind)
    require(type(value["schema_version"]) is int and value["schema_version"] == VERSION
            and value["scope"] == SCOPE and value["kind"] == kind, "unknown protocol or scope")


def validate_manifest(value):
    validate_message(value, "manifest", ("plan_sha256", "tasks", "policy"))
    tasks, policy = value["tasks"], value["policy"]
    require(is_hex(value["plan_sha256"]) and isinstance(tasks, list)
            and 1 <= len(tasks) <= MAX_TASKS, "invalid synthetic plan")
    keys(policy, ("lease_seconds", "max_attempts", "max_in_flight"), "runtime policy")
    require(positive(policy["lease_seconds"], 3600) and positive(policy["max_attempts"], 8)
            and positive(policy["max_in_flight"], MAX_TASKS), "invalid runtime policy")
    seen = set()
    for task in tasks:
        validate_task(task)
        require(task["id"] not in seen, "repeated synthetic task")
        seen.add(task["id"])
    require(value["plan_sha256"] == plan_digest(tasks), "synthetic plan SHA-256 differs from tasks")


def plan_digest(tasks):
    return sha256(canonical(message("synthetic-plan", tasks=tasks)))


def task_identity(plan_sha256, task):
    return sha256(canonical(message("task", plan_sha256=plan_sha256, id=task["id"])))


def validate_task(task):
    keys(task, ("id", "capability", "weight", "staging_bytes", "seed", "steps"), "synthetic task")
    require(label(task["id"]) and label(task["capability"]) and positive(task["weight"], 1_000_000)
            and positive(task["staging_bytes"], MAX_STAGING_BYTES) and is_uint(task["seed"], 1 << 32)
            and positive(task["steps"], 65_536), "invalid synthetic task")


def validate_assignment(value):
    validate_message(value, "assignment", ("plan_sha256", "task", "worker", "lease", "expires",
                                            "attempt", "spec", "resume"))
    task, resume = value["spec"], value["resume"]
    validate_task(task)
    keys(resume, ("offset", "value"), "resume")
    require(is_hex(value["plan_sha256"]) and value["task"] == task_identity(value["plan_sha256"], task)
            and label(value["worker"]) and is_hex(value["lease"]) and positive(value["expires"], 1 << 63)
            and positive(value["attempt"], 8) and is_uint(resume["offset"], task["steps"] + 1)
            and is_uint(resume["value"]) and resume["value"] == expected_progress(task, resume["offset"]),
            "invalid assignment or resume prefix")


def validate_worker(value):
    keys(value, ("id", "capabilities", "slots", "speed", "staging_bytes"), "worker")
    capabilities = value["capabilities"]
    require(label(value["id"]) and isinstance(capabilities, list) and 1 <= len(capabilities) <= 8
            and all(label(capability) for capability in capabilities)
            and sorted(set(capabilities)) == capabilities and positive(value["slots"], 8)
            and positive(value["speed"], 1024)
            and positive(value["staging_bytes"], MAX_STAGING_BYTES), "invalid worker capacity")


def validate_reference(reference):
    if reference is not None:
        keys(reference, ("format", "catalog_sha256", "manifest_sha256"), "SCES reference")
        require(reference["format"] == "sces-v1" and is_hex(reference["catalog_sha256"])
                and is_hex(reference["manifest_sha256"]), "invalid SCES reference")


def synthetic_result(task_id, value):
    return message("result", task_sha256=task_id, value=value)


def result_identity(task_id, value):
    raw = canonical(synthetic_result(task_id, value))
    return {"sha256": sha256(raw), "bytes": len(raw)}


def expected_progress(task, count):
    return count * (2 * task["seed"] + count - 1) // 2

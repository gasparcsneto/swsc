"""Observe and enforce the synthetic Edge worker's local workspace reserve."""

from pathlib import Path
import shutil

import distributed_protocol as protocol


MIN_RESERVE = 100 << 30


def workspace_headroom(workspace, reserve):
    protocol.require(type(reserve) is int and reserve >= MIN_RESERVE, "disk reserve must be at least 100 GiB")
    workspace = Path(workspace).resolve(strict=True)
    protocol.require(workspace.is_dir(), "expected an existing workspace directory")
    return shutil.disk_usage(workspace).free - reserve


def discover_worker(worker_id, workspace, *, slots=1, speed=1, reserve=MIN_RESERVE):
    available = min(protocol.MAX_STAGING_BYTES, workspace_headroom(workspace, reserve))
    protocol.require(available > 0, "insufficient staging capacity above the workspace disk reserve")
    profile = {"id": worker_id, "capabilities": ["synthetic"], "slots": slots, "speed": speed,
               "staging_bytes": available}
    protocol.validate_worker(profile)
    return profile


def check_materialization(workspace, staging_bytes, *, reserve=MIN_RESERVE):
    """Verify current free space immediately before advancing bounded work."""
    protocol.require(protocol.positive(staging_bytes, protocol.MAX_STAGING_BYTES), "invalid task staging size")
    headroom = workspace_headroom(workspace, reserve)
    protocol.require(headroom >= staging_bytes, "insufficient staging capacity above the workspace disk reserve")
    return headroom

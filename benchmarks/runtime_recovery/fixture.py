#!/usr/bin/env python3
"""Exchange a bounded public SCES/P2-INDEX fixture between test hosts."""

import argparse
import base64
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "benchmarks/edge-node")]
import drive_crypto
import evidence_index as index
from exclusive_publish_probe import rename_exclusive
import sces_crypto
import sces_receipts
import sces_restore


SCOPE = "swsc-runtime-recovery-public-fixture-v1"
ORIGINS = ("mac", "linux")
BUNDLE_LIMIT = 64 << 10
ANCHOR_LIMIT = 4 << 10
ENVELOPE_LIMIT = 8 << 10


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fixture(origin):
    require(origin in ORIGINS, "unknown synthetic origin role")
    runs = []
    raw = {}
    for position in range(2):
        ident = f"runtime-fixture-{origin}-{position}"
        label = f"{SCOPE}/{ident}".encode()
        raw[ident] = index.canonical({
            "scope": SCOPE, "id": ident,
            "sample": hashlib.shake_256(label).hexdigest(512),
        })
        runs.append({
            "id": ident, "profile": "baseline", "traffic_seed": position,
            "fault_seed": 100 + position, "offered": 1,
            "scenario_sha256": index.sha256(label + b"/scenario"),
            "trace_sha256": index.sha256(label + b"/trace"),
        })
    return {
        "schema_version": 2,
        "commit": index.sha256(SCOPE.encode() + b"/synthetic-simulator-commit")[:40],
        "binary_sha256": index.sha256(SCOPE.encode() + b"/synthetic-simulator-binary"),
        "runs": runs,
    }, raw


def public_key(origin):
    # This key is derived from public text. The fixture provides no confidentiality.
    return hashlib.sha256(f"{SCOPE}/{origin}/public test key".encode()).digest()


def encode_envelope(path):
    return base64.b64encode(read_bounded(path, ENVELOPE_LIMIT)).decode("ascii")


def read_bounded(path, limit):
    root = index.ordinary_directory(path.parent.resolve(strict=True))
    return index.read_limited(root, path.name, limit)


def decode_envelope(value):
    require(isinstance(value, str) and len(value) <= 4 * ((ENVELOPE_LIMIT + 2) // 3),
            "invalid or oversized synthetic envelope")
    envelope = base64.b64decode(value, validate=True)
    require(drive_crypto.HEADER.size + drive_crypto.TAG_SIZE <= len(envelope) <= ENVELOPE_LIMIT,
            "invalid synthetic envelope size")
    _, declared, _ = drive_crypto.HEADER.unpack_from(envelope)
    require(0 < declared <= ENVELOPE_LIMIT, "declared synthetic plaintext exceeds the fixture limit")
    return envelope


def journal(root, command, **fields):
    with sces_receipts.locked_state(root) as state:
        return sces_receipts.run(state, SimpleNamespace(command=command, **fields))


def seal_fixture(binary, key, work, source, ident, expected_sha):
    store, state = work / "cas", work / "journal"
    raw_sha = subprocess.check_output([binary, "pack", store, source], timeout=30).decode().strip()
    require(raw_sha == expected_sha, "SCES pack did not match the synthetic raw SHA-256")
    draft = store / "drafts" / f"{raw_sha}.json"
    value = sces_receipts.draft(sces_receipts.read_json(draft))
    require(len(value["segments"]) == 1, "fixture must use exactly one SCES segment")
    segment, = value["segments"]
    stored = segment["stored_sha256"]
    journal(state, "register", draft=draft)

    object_ref = ident + "-segment"
    object_path = work / "object.sces"
    sealed = sces_crypto.transfer("object", False, key, store / "objects" / f"{stored}.zst",
                                  stored, object_path)
    journal(state, "reserve", raw_sha256=raw_sha, stored_sha256=stored,
            ciphertext_sha256=sealed["ciphertext_sha256"], ciphertext_bytes=sealed["ciphertext_bytes"])
    journal(state, "confirm", stored_sha256=stored, readback=object_path, remote_ref=object_ref)

    prepared = work / "prepared.json"
    manifest_sha = journal(state, "finalize", raw_sha256=raw_sha, output=prepared)["manifest_sha256"]
    index_path = work / "index.sces"
    sealed = sces_crypto.transfer("index", False, key, prepared, manifest_sha, index_path)
    return {
        "sealed_sha256": sealed["ciphertext_sha256"], "manifest_sha256": manifest_sha,
        "index": encode_envelope(index_path), "objects": {object_ref: encode_envelope(object_path)},
    }


def publish(work, out, names):
    stage = work / "complete-output"
    stage.mkdir(mode=0o700)
    for name in names:
        os.link(work / name, stage / name, follow_symlinks=False)
    sces_receipts.fsync_directory(stage)

    fd = os.open(out.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        rename_exclusive(fd, stage.relative_to(out.parent), out.name)
        try:
            sces_receipts.fsync_directory(work)
            os.fsync(fd)
        except OSError as error:
            raise ValueError("complete directory is visible but output durability could not be confirmed") from error
    finally:
        os.close(fd)


def write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def fixture_receipt(ident, identity, plan_sha, raw):
    original = {"sha256": index.sha256(raw), "bytes": len(raw)}
    return {
        "schema_version": 1, "id": ident, "plan_sha256": plan_sha, "identity": identity,
        "original": original, "artifacts": [{"kind": "raw", "path": f"{ident}.jsonl", **original}],
    }


def export_fixture(binary, origin, work, out):
    plan, raw = fixture(origin)
    plan_path, receipts = work / "plan.json", work / "receipts"
    receipts.mkdir(mode=0o700)
    plan_bytes = index.canonical(plan)
    plan_path.write_bytes(plan_bytes)
    plan_sha = index.sha256(plan_bytes)
    database = work / "producer.sqlite"
    initial = index.init(database, plan_path, plan_sha)
    key = public_key(origin)
    entries, sealed = {}, {}
    for ident, identity in index.read_plan(plan_path, plan_sha):
        source = work / (ident + ".jsonl")
        source.write_bytes(raw[ident])
        entry = fixture_receipt(ident, identity, plan_sha, raw[ident])
        entries[ident] = entry
        (receipts / f"{ident}.json").write_bytes(index.canonical(entry))
        segment_work = work / ident
        segment_work.mkdir(mode=0o700)
        sealed[ident] = seal_fixture(binary, key, segment_work, source, ident, entry["original"]["sha256"])

    prefix = index.append(database, plan_sha, initial["checkpoint_sha256"], receipts, work, 1)
    final = index.append(database, plan_sha, prefix["checkpoint_sha256"], receipts, work, 1)
    header = {"schema_version": 1, "scope": SCOPE, "origin": origin}
    bundle = index.canonical({**header, "plan": plan, "receipts": entries, "sealed": sealed})
    require(len(bundle) <= BUNDLE_LIMIT, "synthetic bundle exceeds the byte limit")
    anchor = {
        **header, "producer_platform": sys.platform, "bundle_sha256": index.sha256(bundle),
        "plan_sha256": plan_sha, "prefix_checkpoint_sha256": prefix["checkpoint_sha256"],
        "checkpoint_sha256": final["checkpoint_sha256"],
    }
    anchor_bytes = index.canonical(anchor)
    write_private(work / "bundle.json", bundle)
    write_private(work / "anchor.json", anchor_bytes)
    publish(work, out, ("bundle.json", "anchor.json"))
    return {**anchor, "status": "exported", "bundle_bytes": len(bundle),
            "anchor_sha256": index.sha256(anchor_bytes), "fixture_count": len(raw)}


def pinned_json(path, limit, expected_sha):
    raw = read_bounded(path, limit)
    require(index.is_hex(expected_sha) and index.sha256(raw) == expected_sha,
            "received SHA-256 does not match the expected pin")
    value = index.json_obj(raw)
    require(index.canonical(value) == raw, "expected canonical fixture JSON")
    return value


def open_fixture(binary, key_file, work, ident, original, sealed):
    index.keys(sealed, {"sealed_sha256", "manifest_sha256", "index", "objects"}, "SCES bundle")
    object_ref = ident + "-segment"
    index.keys(sealed["objects"], {object_ref}, "SCES object map")
    index_path, object_path, map_path = (work / f"{ident}-{name}" for name in ("index", "object", "map"))
    index_path.write_bytes(decode_envelope(sealed["index"]))
    object_path.write_bytes(decode_envelope(sealed["objects"][object_ref]))
    map_path.write_bytes(index.canonical({object_ref: str(object_path)}))
    recovered = work / ident
    recovered.mkdir(mode=0o700)
    opened = recovered / "opened-index.json"
    sces_crypto.transfer("index", True, drive_crypto.load_key(key_file), index_path, sealed["manifest_sha256"],
                         opened, expected_seal=(sealed["sealed_sha256"], None))
    draft = sces_receipts.draft(sces_receipts.read_json(opened, require_canonical=True)["draft"])
    require(draft["raw_sha256"] == original["sha256"] and draft["raw_bytes"] == original["bytes"]
            and len(draft["segments"]) == 1 and draft["segments"][0]["stored_bytes"] <= ENVELOPE_LIMIT,
            "SCES draft exceeds the materialization scope of the fixture")

    # The normal SCES restore independently authenticates the same index and objects.
    result = sces_restore.recover(SimpleNamespace(
        binary=binary, key=key_file, index=index_path, mapping=map_path, out=recovered,
        sealed_sha256=sealed["sealed_sha256"], manifest_sha256=sealed["manifest_sha256"],
        raw_sha256=original["sha256"],
    ))
    require(result["status"] == "restored" and result["distinct_objects"] == 1,
            "SCES recovery does not match the synthetic fixture")
    return recovered / "restored.bin"


def recover_fixture(binary, origin, work, out, bundle_path, anchor_path, anchor_sha):
    anchor = pinned_json(anchor_path, ANCHOR_LIMIT, anchor_sha)
    index.keys(anchor, {"schema_version", "scope", "origin", "producer_platform", "bundle_sha256",
                        "plan_sha256", "prefix_checkpoint_sha256", "checkpoint_sha256"},
               "external fixture anchor")
    header = {"schema_version": 1, "scope": SCOPE, "origin": origin}
    require(anchor["producer_platform"] in ("linux", "darwin"), "unknown producer OS")
    require(index.canonical({name: anchor[name] for name in header}) == index.canonical(header),
            "anchor does not match the expected public fixture and origin")
    bundle = pinned_json(bundle_path, BUNDLE_LIMIT, anchor["bundle_sha256"])
    index.keys(bundle, {*header, "plan", "receipts", "sealed"}, "fixture bundle")
    require(index.canonical({name: bundle[name] for name in header}) == index.canonical(header),
            "bundle does not match the expected public fixture and origin")
    plan, raw = fixture(origin)
    plan_bytes = index.canonical(bundle["plan"])
    require(plan_bytes == index.canonical(plan), "unexpected synthetic plan")
    index.keys(bundle["sealed"], set(raw), "sealed fixture list")
    index.keys(bundle["receipts"], set(raw), "fixture receipt list")

    plan_sha, checkpoint = anchor["plan_sha256"], anchor["checkpoint_sha256"]
    prefix = anchor["prefix_checkpoint_sha256"]
    plan_path = work / "plan.json"
    require(index.sha256(plan_bytes) == plan_sha and index.is_hex(checkpoint) and index.is_hex(prefix),
            "invalid P2-INDEX pins")
    plan_path.write_bytes(plan_bytes)
    receipts = work / "receipts"
    receipts.mkdir(mode=0o700)
    key_file = work / "public-fixture.key"
    write_private(key_file, public_key(origin))

    published = {}
    for ident, identity in index.read_plan(plan_path, plan_sha):
        expected = raw[ident]
        entry = fixture_receipt(ident, identity, plan_sha, expected)
        incoming = index.canonical(bundle["receipts"][ident])
        require(incoming == index.canonical(entry), "receipt is outside the expected synthetic fixture")
        original = entry["original"]
        recovered = open_fixture(binary, key_file, work, ident, original, bundle["sealed"][ident])
        require(read_bounded(recovered, len(expected)) == expected, "restored bytes differ from the fixture")
        name = ident + ".jsonl"
        os.link(recovered, work / name, follow_symlinks=False)
        (receipts / f"{ident}.json").write_bytes(incoming)
        published[name] = original

    database = work / "index.sqlite"
    recovered_prefix = index.recover(database, plan_path, plan_sha, prefix, receipts, work, 1)
    finished = index.append(database, plan_sha, prefix, receipts, work, 1)
    require(finished["checkpoint_sha256"] == checkpoint, "receipts do not reproduce the external checkpoint")
    audit = index.audit(database, plan_path, plan_sha, checkpoint, work,
                        receipts=receipts, require_complete=True)
    publish(work, out, ("index.sqlite", *published))
    return {**header, "status": "restored_and_audited", "producer_platform": anchor["producer_platform"],
            "recovery_platform": sys.platform, "plan_sha256": plan_sha,
            "checkpoint_sha256": audit["checkpoint_sha256"], "indexed": audit["checkpoint"]["indexed"],
            "prefix_checkpoint_sha256": prefix, "resumed_from_indexed": recovered_prefix["checkpoint"]["indexed"],
            "anchor_sha256": anchor_sha, "artifacts": published}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--origin", choices=ORIGINS, required=True)
    recover = commands.add_parser("recover")
    recover.add_argument("--expect-origin", dest="origin", choices=ORIGINS, required=True)
    recover.add_argument("--bundle", type=Path, required=True)
    recover.add_argument("--anchor", type=Path, required=True)
    recover.add_argument("--anchor-sha256", required=True)
    for command in (export, recover):
        command.add_argument("--sces-bin", type=Path, required=True, help="trusted local SCES binary")
        command.add_argument("--out", type=Path, required=True, help="new output directory")
    args = parser.parse_args()
    try:
        binary = args.sces_bin.resolve(strict=True)
        require(binary.is_file() and os.access(binary, os.X_OK), "expected an executable SCES binary")
        out = args.out.parent.resolve(strict=True) / args.out.name
        require(not out.exists() and not out.is_symlink(), "output directory must be new")
        with tempfile.TemporaryDirectory(prefix=".runtime-recovery-", dir=out.parent) as scratch:
            work = Path(scratch)
            if args.command == "export":
                result = export_fixture(binary, args.origin, work, out)
            else:
                result = recover_fixture(binary, args.origin, work, out, args.bundle.absolute(),
                                         args.anchor.absolute(), args.anchor_sha256)
        sys.stdout.buffer.write(index.canonical(result))
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"runtime recovery fixture: {error}\n")


if __name__ == "__main__":
    main()

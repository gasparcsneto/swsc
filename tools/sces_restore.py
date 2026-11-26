#!/usr/bin/env python3
"""Restore SCES from agent-materialized ciphertext and pins kept independently."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

import drive_crypto
from sces_crypto import transfer
from sces_receipts import (draft as validate_draft, exclusive_json, object_receipt,
                           read_json, state_directory, verify_readback)

HEX = re.compile(r"[0-9a-f]{64}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_mapping(path):
    result = read_json(path)
    require(type(result) is dict and all(isinstance(value, str) for value in result.values()),
            "expected object mapping from remote IDs to local paths")
    return result


def recover(args):
    for value in (args.sealed_sha256, args.manifest_sha256, args.raw_sha256):
        require(HEX.fullmatch(value), "expected a lowercase SHA-256")
    mapping = load_mapping(args.mapping)
    key = drive_crypto.load_key(args.key)
    root = state_directory(args.out.absolute(), create=True)
    index = root / "opened-index.json"
    transfer("index", True, key, args.index, args.manifest_sha256, index,
             expected_seal=(args.sealed_sha256, None))
    plain = read_json(index, require_canonical=True)
    require(type(plain) is dict and type(plain.get("schema_version")) is int
            and plain["schema_version"] == 1
            and set(plain) == {"schema_version", "draft", "objects"}, "invalid recovery index")
    draft = validate_draft(plain["draft"])
    require(draft["raw_sha256"] == args.raw_sha256,
            "manifest raw SHA-256 disagrees with the independent reference")
    require(type(plain["objects"]) is list, "invalid recovered object table")
    segments = {seg["stored_sha256"]: seg["stored_bytes"] for seg in draft["segments"]}
    objects = []
    for entry in plain["objects"]:
        require(type(entry) is dict and "schema_version" not in entry, "invalid recovered object")
        objects.append(object_receipt({"schema_version": 1, **entry}))
    require([entry["stored_sha256"] for entry in objects] == list(segments),
            "object table does not match first segment order")
    refs = [entry["remote_ref"] for entry in objects]
    require(len(set(refs)) == len(refs) and set(refs) == set(mapping),
            "materialized references do not match the final index")
    store = state_directory(root / "store", create=True)
    for name in ("objects", "drafts", "manifests"):
        state_directory(store / name, create=True)
    for entry in objects:
        digest = entry["stored_sha256"]
        file = Path(mapping[entry["remote_ref"]])
        require(entry["stored_bytes"] == segments[digest], "conflicting stored length")
        transfer("object", True, key, file, digest, store / "objects" / f"{digest}.zst",
                 expected_seal=(entry["ciphertext_sha256"], entry["ciphertext_bytes"]))
    exclusive_json(store / "drafts" / f"{args.raw_sha256}.json", draft)
    restored = root / "restored.bin"
    subprocess.run([args.binary, "publish", store, args.raw_sha256], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([args.binary, "restore", store, args.raw_sha256, restored], check=True,
                   stdout=subprocess.DEVNULL)
    verify_readback(restored, args.raw_sha256, draft["raw_bytes"])
    return {"status": "restored", "raw_sha256": args.raw_sha256, "raw_bytes": draft["raw_bytes"],
            "distinct_objects": len(refs), "session_id": os.getsid(0)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "key", "index", "mapping", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    for name in ("sealed-sha256", "manifest-sha256", "raw-sha256"):
        cli.add_argument("--" + name, required=True)
    try:
        print(json.dumps(recover(cli.parse_args()), sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        cli.exit(1, f"sces-restore: {error}\n")


if __name__ == "__main__":
    main()

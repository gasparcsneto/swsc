#!/usr/bin/env python3
"""Measure disjoint wire-record subsets from the four directed HSF controls."""

import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from measure_codec import DIRECTED, digest, measure_case


CLASSES = {
    "event": "transport",
    "terminal": "transport",
    "commit": "memory",
    "control": "hsf_control_response_confirmation",
    "response": "hsf_control_response_confirmation",
    "confirmation": "hsf_control_response_confirmation",
    "header": "provenance",
    "footer": "provenance",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codec", type=Path, required=True)
    parser.add_argument("--directed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    binary = args.codec.resolve(strict=True)
    if args.output.exists() or args.output.is_symlink():
        parser.error("output report already exists")

    with tempfile.TemporaryDirectory(prefix="swsc-evidence-slices-") as scratch:
        directory = Path(scratch)
        classes = sorted(set(CLASSES.values()))
        counts = {kind: Counter() for kind in classes}
        paths = {kind: directory / f"{kind}.jsonl" for kind in classes}
        sources = {}
        with ExitStack() as stack:
            writers = {kind: stack.enter_context(path.open("xb")) for kind, path in paths.items()}
            for ident in DIRECTED:
                path = args.directed / ident / "result.jsonl"
                source_digest = hashlib.sha256()
                with path.open("rb") as source:
                    for raw in source:
                        source_digest.update(raw)
                        tag = json.loads(raw)["record"]
                        kind = CLASSES[tag]
                        writers[kind].write(raw)
                        counts[kind][tag] += 1
                sources[ident] = source_digest.hexdigest()

        measured = []
        for kind in classes:
            if kind == "provenance":
                continue
            subset = paths[kind]
            measured.append(measure_case({
                "id": kind,
                "kind": "directed_hsf_wire_slice",
                "source": subset,
                "expected_sha256": digest(subset),
                "rows_by_record": dict(counts[kind]),
            }, binary, directory))
        result = {
            "schema_version": 1,
            "scope": "technical_wire_slices_not_scientific_runs",
            "codec_binary_sha256": digest(binary),
            "zstd_path": shutil.which("zstd"),
            "source_result_sha256": sources,
            "excluded_provenance_rows": dict(counts["provenance"]),
            "excluded_provenance_bytes": paths["provenance"].stat().st_size,
            "slices": measured,
        }

    with args.output.open("x") as destination:
        json.dump(result, destination, indent=2, sort_keys=True, allow_nan=False)
        destination.write("\n")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Compute encoded bytes per published event and original request from codec receipts."""

import argparse
import json
from pathlib import Path

from measure_codec import cases, digest


def denominators(path):
    with path.open("rb") as raw:
        size = path.stat().st_size
        raw.seek(max(size - 16_384, 0))
        lines = raw.read(16_384).splitlines()
    footer = json.loads(lines[-1])
    if footer["record"] != "footer":
        raise ValueError(f"{path}: terminal record is not a footer")
    requests = footer.get("request_counts", footer["counts"])
    return footer["event_count"], requests["offered"]


def density(size, raw, events, offers):
    return {
        "bytes": size,
        "bytes_per_event": size / events if events else None,
        "bytes_per_request_offer": size / offers if offers else None,
        "fraction_of_raw_bytes": size / raw,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("regen", "diversity", "directed"):
        parser.add_argument("--" + flag, required=True, type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    rows = {}
    for report in ("regen-results.json", "diversity-results.json"):
        for row in json.loads((base / report).read_bytes())["cases"]:
            rows[row["id"]] = row
    result = []
    for entry in cases(args.regen, args.diversity, args.directed):
        source, ident = entry["source"], entry["id"]
        record = rows.pop(ident)
        if record["original_sha256"] != digest(source) or record["input_bytes"] != source.stat().st_size:
            raise ValueError(f"{ident}: measured artifact changed")
        events, offers = denominators(source)
        if offers != record.get("offers", offers):
            raise ValueError(f"{ident}: inconsistent offer count")
        size = record["input_bytes"]
        variants = {"ndjson": density(size, size, events, offers)}
        for encoding, measured in record["variants"].items():
            variants[encoding] = density(measured["archive_bytes"], size, events, offers)
        result.append({"id": ident, "event_count": events, "original_request_offers": offers,
                       "original_sha256": record["original_sha256"], "variants": variants})
    if rows:
        raise ValueError("missing artifact paths for measured cases")
    print(json.dumps({"schema_version": 1, "cases": result}, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

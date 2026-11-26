#!/usr/bin/env bash
# Reproduce one experimental binary-codec measurement without touching the source.
set -euo pipefail

if (( $# != 2 )); then
    echo "usage: $0 SOURCE.jsonl REPORT.json" >&2
    exit 2
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
codec="$script_dir/binary_probe.py"
measure="$script_dir/../cap06/tools/measure_run.py"
source_file="$1"
report="$2"
if [[ -e "$report" || -L "$report" ]]; then
    echo "report destination already exists" >&2
    exit 2
fi
temp_dir="$(mktemp -d)"
trap 'rm -rf -- "$temp_dir"' EXIT

python3 "$measure" python3 "$codec" encode \
    <"$source_file" >"$temp_dir/raw.bin" 2>"$temp_dir/raw-encode.json"
python3 "$measure" python3 "$codec" decode \
    <"$temp_dir/raw.bin" >"$temp_dir/decoded.jsonl" 2>"$temp_dir/raw-decode.json"
cmp -- "$source_file" "$temp_dir/decoded.jsonl"
sha256sum -- "$temp_dir/decoded.jsonl" | cut -d ' ' -f 1 >"$temp_dir/raw-decoded.sha256"
rm -- "$temp_dir/decoded.jsonl"

python3 "$measure" bash -o pipefail -c 'python3 "$1" encode | zstd -q -T1 -3 -c' _ "$codec" \
    <"$source_file" >"$temp_dir/raw.bin.zst" 2>"$temp_dir/zstd-encode.json"
python3 "$measure" bash -o pipefail -c 'zstd -q -dc | python3 "$1" decode' _ "$codec" \
    <"$temp_dir/raw.bin.zst" >"$temp_dir/decoded.jsonl" 2>"$temp_dir/zstd-decode.json"
cmp -- "$source_file" "$temp_dir/decoded.jsonl"
sha256sum -- "$temp_dir/decoded.jsonl" | cut -d ' ' -f 1 >"$temp_dir/zstd-decoded.sha256"

python3 - "$source_file" "$temp_dir" "$report" <<'PY'
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

source, directory, report = map(Path, sys.argv[1:])

def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()

def measure_variant(name, archive):
    decoded_sha256 = (directory / f"{name}-decoded.sha256").read_text().strip()
    if decoded_sha256 != original:
        raise ValueError("restored digest differs from source")
    return {
        "stored_bytes": archive.stat().st_size,
        "stored_sha256": digest(archive),
        "decoded_sha256": decoded_sha256,
        "byte_comparison": "cmp_success",
        "encode": json.loads((directory / f"{name}-encode.json").read_text()),
        "decode": json.loads((directory / f"{name}-decode.json").read_text()),
    }

original = digest(source)
metadata = {
    "codec": "SWSCB\u0001",
    "source_file": source.name,
    "source_bytes": source.stat().st_size,
    "source_sha256": original,
    "python": sys.version.split()[0],
    "host": " ".join((os.uname().sysname, os.uname().machine)),
    "zstd": subprocess.check_output(["zstd", "--version"], text=True).strip(),
    "zstd_flags": "-q -T1 -3 -c",
    "variants": {
        "raw": measure_variant("raw", directory / "raw.bin"),
        "zstd": measure_variant("zstd", directory / "raw.bin.zst"),
    },
}
with report.open("x") as destination:
    json.dump(metadata, destination, indent=2, sort_keys=True)
    destination.write("\n")
PY

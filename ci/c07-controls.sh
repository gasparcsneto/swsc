#!/usr/bin/env bash
set -euo pipefail
umask 077

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$repo"
work=$(mktemp -d "${RUNNER_TEMP:-/tmp}/swsc-c07.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
unset PYTHONOPTIMIZE PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1

source_commit=787740ebe6dd2b03b870bc03944b0ae4eafd9740
source_pin=5af55a74356c5a97201a70fdd347b381f2b90342c557bd6c9e6fce863c3bafff
manifest_pin=3fb112b4b41166529c953b67dc56dd516911f68cc38cbf092bd8f09dec741dc8
candidate=benchmarks/c07/binary-candidate

step() {
  local label=$1 status
  shift
  if "$@" >"$work/$label.out" 2>"$work/$label.err"; then
    printf '%s: passed\n' "$label"
  else
    status=$?
    printf '%s: failed (exit %d)\n' "$label" "$status" >&2
    return "$status"
  fi
}

case "${1:-}" in
  inputs)
    export CARGO_HOME="$work/cargo"
    mkdir "$work/stage"
    step trace_generator cargo +1.85.1 build --locked --release \
      --target-dir "$work/target" --example c07_trace_pins
    generator="$work/target/release/examples/c07_trace_pins"
    step streaming_trace_pins "$generator"
    step trace_pin_comparison cmp "$work/streaming_trace_pins.out" benchmarks/c07/trace-pins-v1.tsv
    step frozen_inventory python3 -B benchmarks/c07/freeze.py --check
    step hp1_maps python3 -B benchmarks/c07/hp1_maps.py --check
    step input_index python3 -B benchmarks/c07/input_pins.py --check --index-out "$work/inputs.json"
    step candidate_plan python3 -B benchmarks/c07/plan_candidate.py --check --plan-out "$work/plan.json"
    step static_bindings_and_synthetic_index python3 -B benchmarks/c07/unlock_audit.py "$repo" "$work" "$work/stage"
    step hs2_input_projection python3 -B benchmarks/c07/hs2_all_projections.py \
      --trace-generator "$generator" --scratch "$work/stage" --check
    python3 - "$work/static_bindings_and_synthetic_index.out" <<'PY'
import json
from pathlib import Path
import sys

audit = json.loads(Path(sys.argv[1]).read_bytes())
assert audit["campaign_started"] is False and audit["indexed_campaign_receipts"] == 0
assert audit["hs2_independent_static_bindings"] == 120
assert audit["plan_positions"] == 11070 and audit["trace_groups"] == 1110
assert len(audit["negative_cases_rejected"]) == 5
print("C07: 11070 plan positions, 1110 trace groups, 120 H-S2 pairs, 5 rejected negatives")
print("Synthetic index recovery only; campaign receipts: 0")
PY
    ;;
  cold-build)
    rustc=$(rustup which --toolchain 1.85.1 rustc)
    rust=${rustc%/bin/rustc}
    mkdir "$work/source" "$work/seed"
    step source_fetch git fetch --no-tags --depth=1 origin "$source_commit"
    test "$(git rev-parse FETCH_HEAD)" = "$source_commit"
    git archive "$source_commit" | tar -x -C "$work/source"
    export CARGO_HOME="$work/seed" RUSTC="$rustc"
    step selected_dependencies "$rust/bin/cargo" fetch --locked \
      --manifest-path "$work/source/Cargo.toml"
    step control_dependencies "$rust/bin/cargo" fetch --locked --target x86_64-unknown-linux-gnu
    docker run --rm --platform linux/amd64 \
      --mount "type=bind,source=$repo,target=/swsc,readonly" \
      --mount "type=bind,source=$work/source,target=/selected-source,readonly" \
      --mount "type=bind,source=$work/seed,target=/seed,readonly" \
      --mount "type=bind,source=$rust,target=/rust-1.85.1,readonly" \
      --mount "type=bind,source=/etc/ssl/certs/ca-certificates.crt,target=/host-ca.pem,readonly" \
      debian@sha256:a617c1cdde36a7e0194b2f07dff669e1753c03c3205356b94f9f350b0f9a57d1 \
      bash /swsc/ci/c07-controls.sh debian-bootstrap
    ;;
  debian-bootstrap)
    # Frozen, signed Debian archive. Only its time-validity check is relaxed.
    printf '%s\n' 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20260920T000000Z/ trixie main' >"$work/sources.list"
    apt=(apt-get -o "Dir::Etc::sourcelist=$work/sources.list" -o Dir::Etc::sourceparts=- \
      -o Acquire::https::CaInfo=/host-ca.pem \
      -o Acquire::Retries=2 -o Acquire::http::Timeout=30)
    step debian_archive "${apt[@]}" update
    if ! step debian_tools "${apt[@]}" install -y --no-install-recommends --allow-downgrades \
      python3 zstd gcc=4:14.2.0-1 gcc-14=14.2.0-19 \
      gcc-14-x86-64-linux-gnu=14.2.0-19 libgcc-14-dev=14.2.0-19 libgcc-s1=14.2.0-19 \
      binutils=2.44-3 binutils-x86-64-linux-gnu=2.44-3 \
      libc6=2.41-12+deb13u4 libc-bin=2.41-12+deb13u4 libc6-dev=2.41-12+deb13u4; then
      # Only package solver failures from the fixed public archive are reportable.
      grep -hm 8 -E '^E: (Version |Unable to correct problems)|^ *[^ ]+ : (Depends|Conflicts): ' \
        "$work/debian_tools.err" "$work/debian_tools.out" >&2 || true
      exit 1
    fi
    bash "$repo/ci/c07-controls.sh pinned-build" /selected-source /seed /rust-1.85.1
    ;;
  pinned-build)
    source=$2
    seed=$3
    rust=$4
    mkdir "$work/stage" "$work/generator-cargo"
    step native_runtime python3 - "$candidate/candidate-qa.json" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

pins = json.loads(Path(sys.argv[1]).read_bytes())["direct_native_dependencies"]
for name, pin in pins.items():
    lib = Path("/usr/lib/x86_64-linux-gnu") / name
    assert lib.stat().st_size == pin["bytes"]
    assert hashlib.sha256(lib.read_bytes()).hexdigest() == pin["sha256"]
PY
    step pinned_cold_build python3 -B tools/scientific_build.py \
      --source "$source" --cache "$seed" --toolchain "$rust" --commit "$source_commit" \
      --source-receipt "$candidate/source-receipt.json" --receipt-sha256 "$source_pin" \
      --expected-manifest "$candidate/manifest.json" --expected-manifest-sha256 "$manifest_pin" \
      --output "$work/rebuilt"
    step manifest_comparison cmp "$work/rebuilt/manifest.json" "$candidate/manifest.json"
    step sbom_comparison cmp "$work/rebuilt/sbom.json" "$candidate/sbom.json"
    cp -R "$seed/." "$work/generator-cargo/"
    export CARGO_HOME="$work/generator-cargo" RUSTC="$rust/bin/rustc" CARGO_NET_OFFLINE=true
    step trace_generator "$rust/bin/cargo" build --locked --offline --release \
      --target-dir "$work/target" --example c07_trace_pins
    step input_index python3 -B benchmarks/c07/input_pins.py --check --index-out "$work/inputs.json"
    step bounded_input_materialization python3 -B benchmarks/c07/unlock_materialize.py \
      "$repo" "$work/inputs.json" "$work/stage" "$work/target/release/examples/c07_trace_pins" "$work/rebuilt/swsc"
    step producer_receipt_and_restore python3 -B benchmarks/c07/unlock_receipt_drill.py \
      "$repo" "$work/rebuilt/swsc" "$work/stage"
    python3 - "$work/bounded_input_materialization.out" "$work/producer_receipt_and_restore.out" <<'PY'
import json
from pathlib import Path
import sys

inputs, drill = [json.loads(Path(name).read_bytes()) for name in sys.argv[1:]]
assert inputs["campaign_started"] is False and drill["campaign_started"] is False
assert inputs["simulator_sha256"] == "38b884cf3e9c68d38f7617f1eb195cfd1d7f94dbddfa25cc4d9c4832b8eacdc8"
assert inputs["largest_input_sample"]["trace_bytes"] == 48_822_167
assert drill["producer_validated_on_resume"] == 2 and drill["test_receipt_count"] == 2
assert drill["recovered_without_previous_sqlite"] is True and drill["same_size_tampering_rejected"] is True
assert drill["published_campaign_receipts"] == 0 and drill["independent_host_verified"] is False
print("C07: selected binary, manifest and SBOM reproduced exactly")
print("Bounded input sample verified; two synthetic producer receipts resumed and restored")
print("Same-runner synthetic recovery only; campaign receipts: 0")
PY
    ;;
  *)
    printf 'Usage: %s {inputs|cold-build}\n' "$0" >&2
    exit 2
    ;;
esac

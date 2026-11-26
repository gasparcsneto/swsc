#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
if [ "$#" -eq 1 ]; then
  mkdir -- "$1"
  output="$(realpath "$1")"
else
  output="$(mktemp -d "${TMPDIR:-/tmp}/swsc-cap06-outputs.XXXXXX")"
fi
printf 'Artifacts: %s\n' "$output"
export CARGO_TARGET_DIR="$scratch/target"
old_sha=880878b74d9d60b3b7cd1cd7a69a19d9f8d1a4b2
new_sha=7cc3216577f02bb0f730094691a900b7a2bfcbb2
# This recorded header ID makes the complete measurement artifact reproducible.
recorded_header=dcb5d2f6934bca134f24075912d053443360edba
for layer in baseline candidate; do
  sha="$old_sha"
  if [ "$layer" = candidate ]; then sha="$new_sha"; fi
  mkdir "$scratch/$layer"
  source_dir=""
  if [ "$layer" = baseline ]; then source_dir="${CAP06_BASELINE_SOURCE:-}"; fi
  if [ "$layer" = candidate ]; then source_dir="${CAP06_CANDIDATE_SOURCE:-}"; fi
  if [ -n "$source_dir" ]; then
    cp -r "$source_dir"/{Cargo.toml,Cargo.lock,rust-toolchain.toml,src} "$scratch/$layer/"
    if [ "$layer" = baseline ]; then
      (cd "$scratch/$layer"; sha256sum -c "$here/../cap01/BASELINE.sha256")
    else
      while read -r mode type hash path; do
        case "$path" in tests/*) continue ;; esac
        test "$(git hash-object "$scratch/$layer/$path")" = "$hash"
      done < "$here/evidence/candidate-source-blobs.txt"
    fi
  else
    git -C "$here" archive "$sha" Cargo.toml Cargo.lock rust-toolchain.toml src |
      tar -x -C "$scratch/$layer"
  fi
  mkdir "$scratch/$layer/examples"
  cp "$here/hsf_parity.rs" "$scratch/$layer/examples/"
  (
    cd "$scratch/$layer"
    cargo run --release --offline --locked --example hsf_parity > "$output/hsf-$layer.json"
  )
done
cmp "$output/hsf-baseline.json" "$output/hsf-candidate.json"
cp -r "$here/collector" "$scratch/collector"
(
  cd "$scratch/candidate"
  cargo build --release --offline --locked
)
(
  cd "$scratch/collector"
  cargo build --release --offline --locked
)
for case in hp1-seed0-prefix-65536 hp1-seed0 hp1-seed0-edge-concentrated mesh8-seed29 mesh16-seed29; do
  options=()
  profile="$case"
  case "$case" in
    hp1-seed0-prefix-65536) profile=hp1-seed0; options=(--map edge-dispersed-5 --prefix 65536) ;;
    hp1-seed0) profile=hp1-seed0; options=(--map edge-dispersed-5) ;;
    hp1-seed0-edge-concentrated) profile=hp1-seed0; options=(--map edge-concentrated-5) ;;
    *) options=(--map M0) ;;
  esac
  file="$output/$case"
  python3 "$here/tools/preregistered_inputs.py" "$profile" "${options[@]}" \
    --trace "$file.input.jsonl" --scenario "$file.scenario.json" > "$file-summary.json"
  bash "$here/tools/verify_case.sh" "$CARGO_TARGET_DIR/release/swsc" "$recorded_header" \
    "$file.scenario.json" "$file.input.jsonl" "$file-summary.json" "$file"
done
file="$output/hp1-seed0-prefix-65536"
python3 "$here/tools/measure_run.py" "$CARGO_TARGET_DIR/release/swsc-cap-reference-export" \
  "$file.scenario.json" "$file.input.jsonl" "$file.reference.jsonl" 2>"$file.reference-time.txt"
python3 "$here/tools/result_oracle.py" --trace "$file.input.jsonl" \
  --trace-summary "$file-summary.json" --scenario "$file.scenario.json" \
  --result "$file-result.jsonl" --reference "$file.reference.jsonl" \
  --reference-format stream > "$file.comparison.json"

binary="$CARGO_TARGET_DIR/release/swsc"
trace_hash="$(sha256sum "$file.input.jsonl" | cut -d ' ' -f 1)"
sha256sum "$file.scenario.json" "$file.input.jsonl" "$file-result.jsonl" > "$output/preserved.sha256"
ln -s "$file.scenario.json" "$file.scenario-link"
expect_refusal() {
  if "$binary" stream --scenario "$file.scenario.json" --trace "$file.input.jsonl" \
      --trace-sha256 "$1" --output "$2" --commit "$recorded_header"; then
    echo "expected stream validation to refuse this run" >&2
    return 1
  fi
}
{
  expect_refusal "$trace_hash" "$file.scenario-link"
  expect_refusal "$trace_hash" "$file.input.jsonl"
  expect_refusal "$(printf '%064d' 0)" "$file-result.jsonl"
  sha256sum -c "$output/preserved.sha256"
} >"$output/preservation.log" 2>&1
printf '%s\n' "$recorded_header" > "$output/local-commit.txt"
python3 "$here/tools/summarize_capacity.py" --fixtures "$output" --results "$output" \
  > "$output/capacity-rerun.json"

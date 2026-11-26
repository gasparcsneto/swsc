#!/usr/bin/env bash
set -euo pipefail

commit="${1:-$(git rev-parse HEAD)}"
case "${SWSC_CARGO_OFFLINE:-0}" in
  0) cargo_flags=(--locked) ;;
  1) cargo_flags=(--locked --offline) ;;
  *) echo 'SWSC_CARGO_OFFLINE must be 0 or 1' >&2; exit 2 ;;
esac

rustc --version --verbose
cargo fmt --all -- --check
cargo clippy "${cargo_flags[@]}" --all-targets -- -D warnings
cargo test "${cargo_flags[@]}" --all-targets
cargo build "${cargo_flags[@]}" --release

temp_dir="$(mktemp -d)"
trap 'rm -rf -- "$temp_dir"' EXIT
scenario=tests/fixtures/minimal.json
cargo run "${cargo_flags[@]}" --release -- validate --scenario "$scenario"
for output in first second; do
  cargo run "${cargo_flags[@]}" --release -- publish --scenario "$scenario" \
    --output "$temp_dir/$output.json" --commit "$commit"
done
cmp "$temp_dir/first.json" "$temp_dir/second.json"
sha256sum "$temp_dir/first.json"

SWSC_TEST_BINARY="${CARGO_TARGET_DIR:-target}/release/swsc" \
  python3 -m unittest discover -s tests -p '*_test.py'
python3 -m unittest discover -s benchmarks/cap06/tools -p 'test_*.py'

cargo build "${cargo_flags[@]}" --release --example phase2_differential
reference="${CARGO_TARGET_DIR:-target}/release/examples/phase2_differential"
python3 verification/differential.py --adapter "$reference" --out "$temp_dir/directed"
python3 -m verification.dependency_audit
python3 verification/mutation_checks.py
python3 benchmarks/hsf_cap/parity.py --adapter "$reference" \
  --binary "${CARGO_TARGET_DIR:-target}/release/swsc" --revision "$commit" \
  --out "$temp_dir/hsf-parity"
python3 -m unittest discover -s benchmarks/storage -p 'binary_probe_test.py'
cargo run "${cargo_flags[@]}" --release --example preregistered_counts \
  > "$temp_dir/preregistered-counts.json"
cmp benchmarks/preflight/counts.json "$temp_dir/preregistered-counts.json"

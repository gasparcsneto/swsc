#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
base=880878b74d9d60b3b7cd1cd7a69a19d9f8d1a4b2
mkdir "$scratch/baseline"
if [ "$#" -eq 1 ]; then
  source_dir="$(realpath "$1")"
  cp -r "$source_dir"/{Cargo.toml,Cargo.lock,rust-toolchain.toml,src} "$scratch/baseline/"
else
  git -C "$here" archive "$base" Cargo.toml Cargo.lock rust-toolchain.toml src |
    tar -x -C "$scratch/baseline"
fi
(
  cd "$scratch/baseline"
  sha256sum -c "$here/BASELINE.sha256"
  mkdir examples
  cp "$here/cap01.rs" examples/
  CARGO_TARGET_DIR="$scratch/target" cargo build --offline --locked --release --example cap01
)
gcc -std=c11 -O2 -Wall -Wextra -Werror -fPIC -shared -o "$scratch/alloc.so" "$here/alloc.c"
log_dir="$(mktemp -d "${TMPDIR:-/tmp}/swsc-cap01-logs.XXXXXX")"
printf 'Logs: %s\n' "$log_dir"
benchmark="$scratch/target/release/examples/cap01"
for mode in xy updown; do
  for profile in plan engine json; do
    env -u LD_PRELOAD python3 "$here/run.py" "$benchmark" 65536 "$mode" "$profile" 2>&1 |
      tee "$log_dir/65536-$mode-$profile.raw.log"
    env -u LD_PRELOAD python3 "$here/run.py" /usr/bin/env LD_PRELOAD="$scratch/alloc.so"       "$benchmark" 65536 "$mode" "$profile" 2>&1 |
      tee "$log_dir/65536-$mode-$profile.alloc.log"
  done
done
status=0
rejection="$log_dir/65537-xy-engine.expected-rejection.log"
env -u LD_PRELOAD python3 "$here/run.py" "$benchmark" 65537 xy engine > "$rejection" 2>&1 || status=$?
test "$status" -eq 1
grep -F 'routing offers: exceeds 65536' "$rejection"

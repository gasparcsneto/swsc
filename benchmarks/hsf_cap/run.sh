#!/usr/bin/env bash
# Benchmark one prepared case twice per profile. Preserve the first raw output.
set -euo pipefail
if [[ $# != 5 ]]; then
  echo 'usage: run.sh BINARY COMMIT INPUT_DIRECTORY CASE NEW_RESULTS_DIRECTORY' >&2
  exit 2
fi
binary=$(realpath -- "$1")
revision=$2
inputs=$(realpath -- "$3")
case_name=$4
results=$5
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
measure="$here/../cap06/tools/measure_run.py"
case "$case_name" in
  hs2-load01-seed00|hs2-load25-seed29|exploratory-mesh16-load25-seed29) ;;
  *) echo "unknown HSF benchmark case: $case_name" >&2; exit 2 ;;
esac
[[ "$revision" =~ ^[0-9a-f]{40}$ ]] || {
  echo 'commit must have 40 lowercase hexadecimal digits' >&2
  exit 2
}
mkdir -- "$results"
results=$(realpath -- "$results")
sha256sum "$binary" > "$results/binary.sha256"
printf '%s\n' "$revision" > "$results/revision.txt"
printf '%s\n' "$case_name" > "$results/case.txt"
{
  uname -srmo
  python3 --version
  for resource in cpu.max memory.max memory.current; do
    if [[ -r "/sys/fs/cgroup/$resource" ]]; then
      printf '%s: ' "$resource"
      cat "/sys/fs/cgroup/$resource"
    fi
  done
  df -Pk -- "$results"
} > "$results/host.txt"

trace_hash() {
  PYTHONDONTWRITEBYTECODE=1 python3 -B - "$inputs/inputs.json" "$case_name" "$1" <<'PY'
import json
import sys

with open(sys.argv[1]) as file:
    matched = [entry for entry in json.load(file)["cases"] if entry["name"] == sys.argv[2]]
if len(matched) != 1:
    raise ValueError("benchmark case missing or duplicated")
print(matched[0][sys.argv[3]]["sha256"])
PY
}

for mode in baseline hsf; do
  if [[ "$mode" == baseline ]]; then
    args=(stream --scenario "$inputs/$case_name.baseline.json"
      --trace "$inputs/$case_name.offers-v1.jsonl" --trace-sha256 "$(trace_hash original)")
  else
    args=(hsf-stream --scenario "$inputs/$case_name.hsf.json" --policy "$inputs/$case_name.policy.json"
      --trace "$inputs/$case_name.offers-v2.jsonl" --trace-sha256 "$(trace_hash wire)")
  fi
  printf '%q ' "$binary" "${args[@]}" --commit "$revision" > "$results/$mode-command.txt"
  printf '\n' >> "$results/$mode-command.txt"
  for repetition in 1 2; do
    PYTHONDONTWRITEBYTECODE=1 python3 -B "$measure" "$binary" "${args[@]}" --commit "$revision" \
      --output "$results/$mode-$repetition.jsonl" > "$results/$mode-$repetition.stdout" \
      2> "$results/$mode-$repetition.measurement.log"
  done
  cmp -- "$results/$mode-1.jsonl" "$results/$mode-2.jsonl"
  rm -- "$results/$mode-2.jsonl"
  PYTHONDONTWRITEBYTECODE=1 python3 -B "$here/verify.py" --inputs "$inputs" --case "$case_name" \
    --mode "$mode" --revision "$revision" --result "$results/$mode-1.jsonl" \
    > "$results/$mode-result.json"
done

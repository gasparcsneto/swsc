#!/usr/bin/env bash
# Execute two isolated repetitions and verify byte equality plus the ID ledger.
set -euo pipefail

if [[ $# != 6 ]]; then
  printf 'usage: %s BINARY COMMIT SCENARIO TRACE TRACE_SUMMARY OUTPUT_STEM\n' "$0" >&2
  exit 2
fi

binary=$1
commit=$2
scenario=$3
trace=$4
summary=$5
output=$6
tools=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
trace_digest=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$summary")
repeat="$output-repeat.jsonl"
if [[ -e $repeat || -L $repeat ]]; then
  printf 'repeat output path already exists: %s\n' "$repeat" >&2
  exit 2
fi

for iteration in 1 2; do
  artifact="$output-result.jsonl"
  if [[ $iteration == 2 ]]; then
    artifact=$repeat
  fi
  python "$tools/measure_run.py" "$binary" stream \
    --scenario "$scenario" --trace "$trace" --trace-sha256 "$trace_digest" \
    --output "$artifact" --commit "$commit" 2>"$output-run-$iteration.txt"
done
cmp -- "$output-result.jsonl" "$repeat"
rm -- "$repeat"
sha256sum "$output-result.jsonl" > "$output-result.sha256"
stat -c '%s' -- "$output-result.jsonl" > "$output-result-bytes.txt"
PYTHONDONTWRITEBYTECODE=1 python "$tools/result_oracle.py" \
  --trace "$trace" --trace-summary "$summary" --scenario "$scenario" \
  --result "$output-result.jsonl" > "$output-metrics.json"

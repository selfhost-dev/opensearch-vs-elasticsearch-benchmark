#!/usr/bin/env bash
set -euo pipefail
label=$1 profile=$2 cores=$3 engine=$4 suffix=${5:-}
for name in "$label" "$profile" "x$suffix"; do
  if [[ ! $name =~ ^[A-Za-z0-9_-]+$ ]]; then
    echo "label, profile and suffix may hold only letters, digits, - and _" >&2
    exit 2
  fi
done
common=(--target "$label.env" --label "$label" --profile "$profile")
run() { taskset -c "$cores" v/bin/python "$@"; }
out="out-$label-$profile$suffix.jsonl"
run load_logs.py "${common[@]}" --index logs_bulk --refresh=-1 --drop-after | tee -a "$out"
run load_logs.py "${common[@]}" --index logs --refresh default --merge | tee -a "$out"
run bench_search.py "${common[@]}" --index logs | tee -a "$out"
[ -n "$suffix" ] || run bench_vectors.py "${common[@]}" --index vectors --engine "$engine" | tee -a "$out"
echo "STAGE DONE $label $profile$suffix"

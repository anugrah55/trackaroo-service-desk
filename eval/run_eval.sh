#!/usr/bin/env bash
# Run the agent over a thread set and score it with the kit's scorer.
# Usage: eval/run_eval.sh [threads_dir] [labels_dir] [out_dir]
# Needs the agent on :8000 and mock-tools on :8081 (docker compose up, or uvicorn locally).
# run_dev.py resets the mock tools first, so slot capacity starts fresh every run.
set -euo pipefail
cd "$(dirname "$0")/.."
THREADS=${1:-dev/labelled/threads}
LABELS=${2:-dev/labelled/labels}
OUT=${3:-eval/outputs}
PY=${PY:-python3}
$PY eval/run_dev.py --agent http://localhost:8000/process --tools http://localhost:8081 \
  --threads "$THREADS" --out "$OUT" > "$OUT.log" 2>&1
$PY eval/score.py --outputs "$OUT" --labels "$LABELS" --tools http://localhost:8081 --json > "$OUT.score.json"
$PY eval/score.py --outputs "$OUT" --labels "$LABELS" --tools http://localhost:8081

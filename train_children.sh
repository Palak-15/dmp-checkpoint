#!/bin/bash
# Train the three children after the parent data run has finished. Unloads the parent first to free memory.
# Each finished stage leaves a marker in data/logs/stages, so re-running continues from the first unfinished
# stage. To retrain everything (e.g. after correcting labels): rm -rf data/logs/stages
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONUNBUFFERED=1
S=data/logs/stages; mkdir -p "$S"
if pgrep -f "parent\.(generate|label|relabel)" >/dev/null; then echo "data run still active; not training"; exit 1; fi
stage() {  # stage <name> <command...>
  local name=$1; shift
  if [ -f "$S/$name" ]; then echo "== $name: already done"; return; fi
  echo "== $name: start $(date)"
  "$@" > "data/logs/$name.log" 2>&1
  date > "$S/$name"; echo "== $name: done $(date)"
}
PY=.venv/bin/python
smoke() { $PY -m children.parse.train --epochs 1 --limit 32 --out models/smoke_parse &&
          $PY -c "from children.parse.model import Parser; print(Parser('models/smoke_parse')('cam-0048 report status'))"; }
parse_cache() { rm -f children/judge/parse_cache.jsonl; $PY -m children.parse.cache; }  # never reuse an old model's output
$PY -m parent.relabel > data/logs/relabel_corrections.log 2>&1   # applies any correction added since; no-op otherwise
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"qwen2.5:7b-instruct-q4_K_M","keep_alive":0}' >/dev/null || true
sleep 5
$PY -m parent.check_data | tee data/logs/check_data.log       # every run: stops here if the labels are not sound
$PY -m eval.check_leakage | tee data/logs/leakage.log   # every run: stops here if a test question is in the training data
stage smoke_parse  smoke
stage train_parse  $PY -m children.parse.train  --epochs 2
stage parse_cache  parse_cache
stage train_judge  $PY -m children.judge.train  --intent-source parse
stage train_record $PY -m children.record.train --epochs 3
du -sh models/*
echo "TRAINING DONE $(date)"

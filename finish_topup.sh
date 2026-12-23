#!/bin/bash
# After topup_data.sh: delete repeats, keep the parent's own labels for the hand review, apply corrections.
set -e
cd "$(dirname "$0")"
while pgrep -f "^/bin/bash ./topup_data.sh" >/dev/null; do sleep 5; done
grep -q "TOPUP DONE" data/logs/topup_run.log
.venv/bin/python -m parent.dedupe
[ -f data/labeled/teacher_original.jsonl ] || cp data/labeled/labeled.jsonl data/labeled/teacher_original.jsonl
.venv/bin/python -m parent.relabel > data/logs/relabel_final.log 2>&1
tr '\r' '\n' < data/logs/relabel_final.log | tail -1
.venv/bin/python -m eval.check_leakage
echo "DATA READY $(date)"

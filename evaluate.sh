#!/bin/bash
# Full evaluation of the trained children, then the parent on the same test set. Finished stages are skipped
# on a re-run; after retraining or finishing the hand review: rm -rf data/logs/eval_stages
# Until 200 test items are hand-reviewed the test results are marked PROVISIONAL.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1
S=data/logs/eval_stages; mkdir -p "$S"
if pgrep -f "children\.(parse|judge|record)\.|parent\.(generate|label|relabel)" >/dev/null; then echo "training or data run still active"; exit 1; fi
stage() {
  local name=$1; shift
  if [ -f "$S/$name" ]; then echo "== $name: already done"; return; fi
  echo "== $name: start $(date)"
  "$@" > "data/logs/eval_$name.log" 2>&1
  date > "$S/$name"; echo "== $name: done $(date)"
}
PY=.venv/bin/python
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"qwen2.5:7b-instruct-q4_K_M","keep_alive":0}' >/dev/null || true
stage val          $PY -m eval.run_eval --set val                              # child vs parent labels, held-out split
stage tune         $PY -m eval.tune_thresholds                                 # thresholds from validation only
stage test         $PY -m eval.run_eval --set test --allow-unreviewed
stage test_cpu     env CHILD_DEVICE=cpu $PY -m eval.run_eval --set test --allow-unreviewed --limit 50 --tag cpu   # CPU latency
stage adversarial  $PY -m eval.run_adversarial
stage new_rule     $PY -m eval.stretch_new_rule
stage fresh        $PY -m eval.run_eval --set fresh --allow-unreviewed         # new trick questions, never used for tuning
[ -d models/v1 ] && stage test_v1  $PY -m eval.run_eval --set test --allow-unreviewed --tag v1 --models models/v1 --thresholds reports/v1/thresholds.json
[ -d models/v1 ] && stage fresh_v1 $PY -m eval.run_eval --set fresh --allow-unreviewed --tag v1 --models models/v1 --thresholds reports/v1/thresholds.json
stage parent       $PY -m eval.parent_baseline --allow-unreviewed   # slow: the 7B parent, ~13 s per item
stage parent_fresh $PY -m eval.parent_baseline --set fresh --allow-unreviewed
echo "EVALUATION DONE $(date)"

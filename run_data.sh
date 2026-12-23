#!/bin/bash
# Full parent data run: generation and labelling side by side. Resumable: re-run to continue.
cd "$(dirname "$0")"
N=${1:-2400}
mkdir -p data/logs
.venv/bin/python -m parent.generate --n "$N" > data/logs/generate.log 2>&1 &
GEN=$!
sleep 30
.venv/bin/python -m parent.label --follow > data/logs/label.log 2>&1
wait $GEN
echo "done $(date)" >> data/logs/run.log

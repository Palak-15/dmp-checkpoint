#!/bin/bash
# Finish the data run: label what is left, then bring early rows up to the current labeller. Resumable.
cd "$(dirname "$0")"
N=${1:-2400}
./run_data.sh "$N"
HAVE=$(wc -l < data/labeled/labeled.jsonl)
if [ "$HAVE" -lt "$N" ]; then echo "INCOMPLETE: $HAVE of $N labelled; re-run to continue"; exit 1; fi
cp data/labeled/labeled.jsonl data/logs/labeled_before_relabel.jsonl
.venv/bin/python -m parent.relabel > data/logs/relabel.log 2>&1 && echo "ALL DONE $(date)" || { echo "RELABEL FAILED"; exit 1; }

#!/bin/bash
# Unattended: wait for the corrected data, train the children from their public base models, evaluate old and new.
set -euo pipefail
cd "$(dirname "$0")"
while pgrep -f "^/bin/bash ./finish_topup.sh" >/dev/null; do sleep 10; done
grep -q "DATA READY" data/logs/finish_topup.log
./train_children.sh
./evaluate.sh
echo "ALL DONE $(date)"

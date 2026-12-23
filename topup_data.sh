#!/bin/bash
# Add the missing combinations to the training data, then label them. Resumable.
set -e
cd "$(dirname "$0")"
.venv/bin/python -m parent.topup > data/logs/topup.log 2>&1
.venv/bin/python -m parent.label > data/logs/label_topup.log 2>&1
echo "TOPUP DONE $(date)"

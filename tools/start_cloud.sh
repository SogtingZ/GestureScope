#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
mkdir -p .data
export PYTHONPATH=backend
nohup python -m gesture_scope --no-browser --port 8765 --data-dir .data/cloud >.data/cloud.log 2>&1 </dev/null &

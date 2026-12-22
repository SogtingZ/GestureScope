#!/bin/zsh
set -eu
cd "${0:A:h}"
if curl -fs --max-time 2 http://127.0.0.1:8765/api/bootstrap -o /dev/null; then
  open http://127.0.0.1:8765/
  exit 0
fi
export PYTHONPATH=backend
exec .venv/bin/python -m gesture_scope --port 8765

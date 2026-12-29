#!/usr/bin/env bash
# Portable entry: works from repo checkout on disk or USB stick.
# No absolute machine paths. Data: TOLLGATE_HOME / shared profile resolver
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/profile.sh"

PORT="${PORT:-8787}"
HOST="${HOST:-127.0.0.1}"

echo "Tollgate portable"
echo "  ROOT=$ROOT"
echo "  PY=$PY"
echo "  TOLLGATE_HOME=$TOLLGATE_HOME"
echo "  → http://${HOST}:${PORT}/docs"

# Native only (no Docker). Ensure package importable.
if ! "$PY" -c "import tollgate" 2>/dev/null; then
  echo "tollgate not importable with $PY"
  echo "  run: ./scripts/portable-setup.sh   # creates .venv + pip install -e ."
  exit 1
fi
# Fail closed on ancient Python (typing / FastAPI stack needs 3.10+)
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python ≥ 3.10 required (got $($PY -V 2>&1))"
  exit 1
fi
exec "$PY" -m uvicorn tollgate.server_v1:app --host "$HOST" --port "$PORT"

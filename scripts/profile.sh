# Source from desk launchers before any side effects. Keep failure visible to set -e.
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
PY="${ROOT}/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  PY="${ROOT}/.venv/bin/python3"
  [[ -x "$PY" ]] || PY=python3
fi
TOLLGATE_HOME="$("$PY" -IB -c '
import sys
sys.path.insert(0, sys.argv[1])
from tollgate.paths import data_home
path = str(data_home())
if "\n" in path or "\r" in path:
    raise ValueError("Invalid profile path")
print(path)
' "$ROOT/src")"
export TOLLGATE_HOME

#!/usr/bin/env bash
# Candidate only; explicit existing runtime + original ICNS, no installation.
set -euo pipefail
NATIVE_DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD_PYTHON="${TOLLGATE_BUILD_PYTHON:-${TOLLGATE_PYTHON:?Set TOLLGATE_PYTHON to an existing Python 3.11+ environment}}"
if [[ "$BUILD_PYTHON" == "~/"* ]]; then
    printf '%s\n' 'Set TOLLGATE_BUILD_PYTHON to an existing build interpreter for a home-relative target runtime.' >&2
    exit 2
fi
exec "$BUILD_PYTHON" "$NATIVE_DIR/build_candidate.py"

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv/bin:$PATH"
case "${1:---native}" in
  --portable) tests=(-m 'not native') ;;
  --native) tests=() ;;
  *) echo "Usage: scripts/check.sh [--native|--portable]" >&2; exit 2 ;;
esac
.venv/bin/ruff check src backend scripts tests
.venv/bin/python -m pytest -q "${tests[@]}"
npm --prefix apps/dashboard run build
npm --prefix apps/dashboard test
if [[ "${1:---native}" == --native ]]; then
  .venv/bin/python scripts/services.py verify
  .venv/bin/python scripts/services.py probe --cycle
  .venv/bin/python scripts/services.py probe --study
  .venv/bin/python scripts/verify_recovery.py
fi

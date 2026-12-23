#!/usr/bin/env bash
# Run ruff and the tests before pushing. Not a git hook: run it by hand.
#
#   scripts/check.sh               lint, format check, tests
#   scripts/check.sh --fix         fix lint findings and format, then test
#   scripts/check.sh -k flow       extra arguments go to pytest
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

fix=false
if [[ "${1:-}" == "--fix" ]]; then
  fix=true
  shift
fi

start=$SECONDS
if $fix; then
  uv run ruff check --fix .
  uv run ruff format .
else
  uv run ruff check .
  uv run ruff format --check .
fi
uv run pytest -q "$@"

echo "All checks passed in $((SECONDS - start))s."

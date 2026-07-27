#!/bin/sh
set -eu

project_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python_bin=${PYTHON_BIN:-python3}
artifact_dir=$(mktemp -d "${TMPDIR:-/tmp}/kimi-auto-resume-check.XXXXXX")
cleanup() {
  status=$?
  trap - 0
  rm -rf "$artifact_dir"
  exit "$status"
}
trap cleanup 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

cd "$project_root"

echo "==> Lint"
"$python_bin" -m ruff check src tests

echo "==> Tests"
PYTHONPATH=src "$python_bin" -m unittest discover -s tests -v

echo "==> Package"
"$python_bin" -m build --outdir "$artifact_dir"
"$python_bin" -m twine check "$artifact_dir"/*

echo "All checks passed."

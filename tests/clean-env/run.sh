#!/bin/sh
# Build a throw-away Debian image and run the clean-machine check against the committed HEAD.
# Usage: tests/clean-env/run.sh [python-version]     e.g. tests/clean-env/run.sh 3.11
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(git -C "$HERE" rev-parse --show-toplevel)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git -C "$ROOT" bundle create "$WORK/repo.bundle" --all 2>/dev/null
docker build -q -t ajs-clean-env "$HERE" >/dev/null
docker run --rm -e AJS_TEST_PYTHON="${1:-}" -v "$WORK:/src:ro" ajs-clean-env

#!/bin/sh
# Runs inside the container. /src is a read-only git bundle of the repository.
# Every step must succeed; the script exits non-zero on the first failure.
set -eu
PY="${AJS_TEST_PYTHON:-}"
git clone --quiet /src/repo.bundle agentic-job-search
cd agentic-job-search
echo "== uv sync (python: ${PY:-default})"
if [ -n "$PY" ]; then uv python pin "$PY" >/dev/null; fi
uv sync --group dev --quiet
uv run python --version
echo "== unit and integration tests (no browser, no LaTeX in this image)"
if ! uv run pytest -p no:warnings -m "not browser and not latex" >"$HOME/pytest.log" 2>&1; then
  tail -40 "$HOME/pytest.log"
  echo "CLEAN-ENV FAILED: tests"
  exit 1
fi
tail -1 "$HOME/pytest.log"
echo "== first run"
export AJS_HOME="$HOME/ajs-data"
uv run ajs doctor || true
uv run ajs init >/dev/null
uv run ajs status --brief
echo "== demo data, dashboard, HTML CV fallback"
uv run ajs demo load showcase --home "$HOME/ajs-demo" >/dev/null
AJS_HOME="$HOME/ajs-demo" uv run ajs dashboard start --port 8799 >/dev/null
sleep 2
failed=0
for p in / /offers /applications /approvals /metrics /decisions /profile; do
  code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8799$p")"
  printf '%s %s\n' "$code" "$p"
  [ "$code" = "200" ] || failed=1
done
AJS_HOME="$HOME/ajs-demo" uv run ajs dashboard stop >/dev/null
if [ "$failed" != 0 ]; then echo "CLEAN-ENV FAILED: dashboard pages"; exit 1; fi
echo "== session hook (stdlib python3)"
CLAUDE_PROJECT_DIR="$PWD" python3 -I .claude/hooks/session_start.py >"$HOME/brief.txt"
head -3 "$HOME/brief.txt"
echo "CLEAN-ENV OK"

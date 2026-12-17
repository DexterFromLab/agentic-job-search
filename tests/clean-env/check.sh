#!/bin/sh
# Runs inside the container. /src is a read-only git bundle of the repository.
set -eu
PY="${AJS_TEST_PYTHON:-}"
git clone --quiet /src/repo.bundle agentic-job-search
cd agentic-job-search
echo "== uv sync (python: ${PY:-default})"
if [ -n "$PY" ]; then uv python pin "$PY" >/dev/null; fi
uv sync --group dev --quiet
uv run python --version
echo "== unit and integration tests (no browser, no LaTeX in this image)"
uv run pytest -q -p no:warnings -m "not browser and not latex" 2>&1 | tail -3
echo "== first run"
export AJS_HOME="$HOME/ajs-data"
uv run ajs doctor || true
uv run ajs init >/dev/null
uv run ajs status --brief
echo "== demo data, dashboard, HTML CV fallback"
uv run ajs demo load showcase --home "$HOME/ajs-demo" >/dev/null
AJS_HOME="$HOME/ajs-demo" uv run ajs dashboard start --port 8799 >/dev/null
sleep 2
for p in / /offers /applications /approvals /metrics; do
  printf '%s %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8799$p")" "$p"
done
AJS_HOME="$HOME/ajs-demo" uv run ajs dashboard stop >/dev/null
echo "== session hook (stdlib python3)"
CLAUDE_PROJECT_DIR="$PWD" python3 -I .claude/hooks/session_start.py | head -3
echo "CLEAN-ENV OK"

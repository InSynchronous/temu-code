#!/bin/sh
# Run the test suite. Stops on the first failure. Uses temp files for the UI
# smoke dashboard so live data and processes stay untouched.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PY="harness/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "missing $PY; create harness/.venv and install playwright and mcp" >&2
  exit 1
fi

TEMP_PID=""
TEMP_DIR=""

cleanup() {
  if [ -n "$TEMP_PID" ]; then
    kill "$TEMP_PID" 2>/dev/null || true
    wait "$TEMP_PID" 2>/dev/null || true
    TEMP_PID=""
  fi
  if [ -n "$TEMP_DIR" ]; then
    rm -rf "$TEMP_DIR"
    TEMP_DIR=""
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_step() {
  name=$1
  shift
  printf '\n== %s ==\n' "$name"
  "$@"
}

dashboard_answers() {
  python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8789/api/status", timeout=1).read()' >/dev/null 2>&1
}

run_step "recovery tests" "$PY" tests/harness/test_recovery.py
run_step "rule and heartbeat tests" "$PY" tests/harness/test_rules.py
run_step "backend tests" "$PY" tests/harness/test_backend.py
run_step "outbound tests" "$PY" tests/harness/test_outbound.py
run_step "agent unit tests" "$PY" tests/agent/test_unit.py
run_step "agent end-to-end tests" "$PY" tests/agent/test_agent.py
run_step "fake dm smoke test" "$PY" tests/fake_dm/smoke.py

if dashboard_answers; then
  printf '\n== ui smoke test (using existing dashboard at http://127.0.0.1:8789) ==\n'
  "$PY" tests/ui/smoke.py
else
  printf '\n== ui smoke test (starting temporary dashboard at http://127.0.0.1:8789) ==\n'
  TEMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/dispatch-ui-test.XXXXXX")
  mkdir -p "$TEMP_DIR/logs"
  HARNESS_DB="$TEMP_DIR/harness.db" \
  HARNESS_LOG_DIR="$TEMP_DIR/logs" \
  HARNESS_PID="$TEMP_DIR/logs/harness.pid" \
    "$PY" -c 'import sys; sys.path.insert(0, "harness"); import store; store.init()'

  DASHBOARD_HOST=127.0.0.1 \
  DASHBOARD_PORT=8789 \
  HARNESS_DB="$TEMP_DIR/harness.db" \
  HARNESS_LOG_DIR="$TEMP_DIR/logs" \
  HARNESS_PID="$TEMP_DIR/logs/harness.pid" \
  HARNESS_NOTIFY_DRY=1 \
    python3 dashboard/server.py >"$TEMP_DIR/dashboard.log" 2>&1 &
  TEMP_PID=$!

  i=0
  while [ "$i" -lt 60 ]; do
    if dashboard_answers; then
      break
    fi
    if ! kill -0 "$TEMP_PID" 2>/dev/null; then
      echo "temporary dashboard exited before answering" >&2
      cat "$TEMP_DIR/dashboard.log" >&2 || true
      exit 1
    fi
    sleep 0.25
    i=$((i + 1))
  done

  if ! dashboard_answers; then
    echo "temporary dashboard did not answer on http://127.0.0.1:8789" >&2
    cat "$TEMP_DIR/dashboard.log" >&2 || true
    exit 1
  fi

  "$PY" tests/ui/smoke.py
fi

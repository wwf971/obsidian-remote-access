#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
DIR_BASE="$ROOT_DIR"
BACKEND_PORT="9520"
TEST_CONDA_ENV="${TEST_CONDA_ENV:-${CONDA_DEFAULT_ENV:-}}"

is_dry_run=false
if [[ "${1:-}" == "--dry-run" ]]; then
  is_dry_run=true
fi

free_port_if_needed() {
  local port="$1"
  local isDryRun="$2"
  if [[ -z "$port" ]]; then
    return 0
  fi

  local is_port_bindable
  is_port_bindable() {
    local test_port="$1"
    python3 - <<'PY' "$test_port"
import socket
import sys

port = int(sys.argv[1])
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("0.0.0.0", port))
except OSError:
    sys.exit(1)
finally:
    s.close()
sys.exit(0)
PY
  }

  local try_index=0
  local max_try=8
  while (( try_index < max_try )); do
    if is_port_bindable "$port"; then
      return 0
    fi
    local pidsText
    pidsText="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
    if [[ -z "$pidsText" ]]; then
      pidsText="$(lsof -tiTCP:"$port" 2>/dev/null || true)"
    fi
    if [[ -n "$pidsText" ]]; then
      echo "Port $port is occupied. Existing pid(s):"
      echo "$pidsText"
      if [[ "$isDryRun" == true ]]; then
        echo "Dry run: would kill pid(s) on port $port"
        return 0
      fi
      echo "Killing pid(s) on port $port"
      while IFS= read -r pid; do
        [[ -z "$pid" ]] && continue
        if (( try_index < max_try - 2 )); then
          kill "$pid" >/dev/null 2>&1 || true
        else
          kill -9 "$pid" >/dev/null 2>&1 || true
        fi
      done <<< "$pidsText"
    fi
    sleep 0.25
    try_index=$((try_index + 1))
  done

  if is_port_bindable "$port"; then
    return 0
  fi
  echo "Failed to free port $port after retries."
  return 1
}

backend_cmd="DIR_BASE=\"$DIR_BASE\" PORT=\"$BACKEND_PORT\""
if [[ -n "$TEST_CONDA_ENV" ]]; then
  backend_cmd="$backend_cmd TEST_CONDA_ENV=\"$TEST_CONDA_ENV\" conda run -n \"$TEST_CONDA_ENV\" python \"$BACKEND_DIR/app.py\""
else
  backend_cmd="$backend_cmd python3 \"$BACKEND_DIR/app.py\""
fi

echo "launch-test root: $ROOT_DIR"
echo "DIR_BASE: $DIR_BASE"
[[ -n "$TEST_CONDA_ENV" ]] && echo "TEST_CONDA_ENV: $TEST_CONDA_ENV"
echo "Visit: http://localhost:$BACKEND_PORT"
echo "backend cmd: $backend_cmd"

if [[ "$is_dry_run" == true ]]; then
  free_port_if_needed "$BACKEND_PORT" true
  echo "Dry run: would run frontend build: pnpm --dir \"$FRONTEND_DIR\" run build"
  echo "Dry run only. Nothing started."
  exit 0
fi

pids=()
cleanup() {
  local exit_code=$?
  if [[ ${#pids[@]} -gt 0 ]]; then
    for pid in "${pids[@]}"; do
      kill "$pid" >/dev/null 2>&1 || true
    done
    wait >/dev/null 2>&1 || true
  fi
  exit "$exit_code"
}
trap cleanup INT TERM EXIT

free_port_if_needed "$BACKEND_PORT" false
pnpm --dir "$FRONTEND_DIR" run build
bash -lc "$backend_cmd" &
pids+=("$!")
wait

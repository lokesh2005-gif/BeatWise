#!/usr/bin/env bash
set -euo pipefail

START_TS=$(date +%s)
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK_DIR="$(mktemp -d)"
SERVER_PID=""

cleanup() {
  if [ -n "$SERVER_PID" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

echo "[clean-room] Exporting git HEAD into $WORK_DIR..."
git -C "$REPO_ROOT" archive HEAD | tar -x -C "$WORK_DIR"

cd "$WORK_DIR"
rm -f data/processed/app.db

echo "[clean-room] Starting app via ./run.sh on PORT=8765..."
PORT=8765 bash ./run.sh &
SERVER_PID=$!

for i in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:8765/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "[clean-room] Hitting 5 key endpoints..."
curl -fsS "http://127.0.0.1:8765/api/health" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/bdms" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/bdms/BDM002/beat" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/outlets/OA0215" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/manager/trust-summary" >/dev/null

END_TS=$(date +%s)
echo "[clean-room] PASS in $((END_TS - START_TS))s"

#!/usr/bin/env bash
set -euo pipefail

START_TS=$(date +%s)
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

echo "[clean-room] Copying repo into $WORK_DIR/repo..."
git -C "$REPO_ROOT" archive HEAD | tar -x -C "$WORK_DIR"

cd "$WORK_DIR"
python -m venv .venv
if [ -f ".venv/bin/activate" ]; then
  source .venv/bin/activate
else
  source .venv/Scripts/activate
fi

echo "[clean-room] Installing runtime dependencies from requirements.txt..."
pip install --quiet -r requirements.txt

echo "[clean-room] Removing app.db to test first-run auto-build..."
rm -f data/processed/app.db

echo "[clean-room] Starting BeatWise server..."
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8765 &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null || true; cleanup' EXIT

for i in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:8765/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "[clean-room] Hitting 5 key endpoints..."
curl -fsS "http://127.0.0.1:8765/api/health" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/bdms" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/bdms/BDM002/beat" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/outlets/OA0215" >/dev/null
curl -fsS "http://127.0.0.1:8765/api/manager/trust-summary" >/dev/null

END_TS=$(date +%s)
echo "[clean-room] PASS in $((END_TS - START_TS))s"

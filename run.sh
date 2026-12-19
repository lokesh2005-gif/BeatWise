#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

PORT="${PORT:-8000}"

# 1. Locate Python 3.11+
PYTHON_BIN=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null; then
      PYTHON_BIN="$cand"
      break
    fi
  fi
done

if [ -z "$PYTHON_BIN" ]; then
  echo "Error: Python 3.11+ is required but was not found on PATH."
  echo "Install Python 3.11 or 3.12 and try again."
  exit 1
fi

# 2. Create .venv if missing
if [ ! -d ".venv" ]; then
  echo "[BeatWise] Creating virtual environment in .venv..."
  "$PYTHON_BIN" -m venv .venv
fi

if [ -f ".venv/bin/python" ]; then
  VENV_PY=".venv/bin/python"
else
  VENV_PY=".venv/Scripts/python.exe"
fi

# 3. Install runtime dependencies (idempotent)
MARKER=".venv/.deps_installed"
if [ ! -f "$MARKER" ] || [ "requirements.txt" -nt "$MARKER" ]; then
  echo "[BeatWise] Installing runtime dependencies from requirements.txt..."
  "$VENV_PY" -m pip install --quiet -r requirements.txt
  touch "$MARKER"
fi

# 4. Build data/processed/app.db if missing or raw CSVs are newer
DB_FILE="data/processed/app.db"
NEED_BUILD=0
if [ ! -f "$DB_FILE" ]; then
  NEED_BUILD=1
else
  for csv in data/raw/*.csv; do
    if [ "$csv" -nt "$DB_FILE" ]; then
      NEED_BUILD=1
      break
    fi
  done
fi

if [ "$NEED_BUILD" -eq 1 ]; then
  echo "[BeatWise] Building $DB_FILE from data/raw/..."
  "$VENV_PY" scripts/build_db.py
fi

# 5. Seed demo visits on first run only if app_visits is empty (unless BEATWISE_NO_DEMO=1)
if [ "${BEATWISE_NO_DEMO:-0}" != "1" ]; then
  "$VENV_PY" -c "
from src.api.db import get_db_path, open_connection, run_migrations
from scripts.seed_demo_visits import seed_demo_visits
conn = open_connection(get_db_path())
run_migrations(conn)
cnt = conn.execute('SELECT COUNT(*) FROM app_visits').fetchone()[0]
if cnt == 0:
    n = seed_demo_visits(conn)
    print(f'[BeatWise] Seeded {n} demo visits (set BEATWISE_NO_DEMO=1 to disable).')
conn.close()
"
fi

# 6. Check port availability
if "$VENV_PY" -c "import socket, sys; s=socket.socket(); err=s.connect_ex(('127.0.0.1', int(sys.argv[1]))); s.close(); raise SystemExit(0 if err != 0 else 1)" "$PORT" 2>/dev/null; then
  :
else
  echo "Error: Port $PORT is already in use. Stop the other process or run with PORT=8001 ./run.sh"
  exit 1
fi

echo ""
echo "BeatWise is starting on port $PORT:"
echo "  Base URL:      http://localhost:$PORT"
echo "  BDM App (demo): http://localhost:$PORT/?demo=1"
echo "  Manager View:  http://localhost:$PORT/manager.html"
echo ""

exec "$VENV_PY" -m uvicorn src.api.main:app --host 0.0.0.0 --port "$PORT"

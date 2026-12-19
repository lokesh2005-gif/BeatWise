@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"
if "%PORT%"=="" set PORT=8000

REM 1. Check Python 3.11+
where python >nul 2>nul
if errorlevel 1 (
  echo Error: Python 3.11+ is required but was not found on PATH.
  exit /b 1
)
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 (
  echo Error: Python 3.11+ is required. Please upgrade your Python installation.
  exit /b 1
)

REM 2. Create .venv if missing
if not exist ".venv\Scripts\python.exe" (
  echo [BeatWise] Creating virtual environment in .venv...
  python -m venv .venv
)

set VENV_PY=.venv\Scripts\python.exe

REM 3. Install runtime dependencies
if not exist ".venv\.deps_installed" (
  echo [BeatWise] Installing runtime dependencies from requirements.txt...
  "%VENV_PY%" -m pip install --quiet -r requirements.txt
  type nul > ".venv\.deps_installed"
)

REM 4. Build DB if missing or raw CSVs are newer
"%VENV_PY%" -c "from pathlib import Path; db=Path('data/processed/app.db'); raw=list(Path('data/raw').glob('*.csv')); need=(not db.exists()) or any(c.stat().st_mtime > db.stat().st_mtime for c in raw); raise SystemExit(1 if need else 0)"
if errorlevel 1 (
  echo [BeatWise] Building data/processed/app.db from data/raw/...
  "%VENV_PY%" scripts/build_db.py
)

REM 5. Seed demo visits if app_visits is empty and BEATWISE_NO_DEMO != 1
if not "%BEATWISE_NO_DEMO%"=="1" (
  "%VENV_PY%" -c "from src.api.db import get_db_path, open_connection, run_migrations; from scripts.seed_demo_visits import seed_demo_visits; c=open_connection(get_db_path()); run_migrations(c); cnt=c.execute('SELECT COUNT(*) FROM app_visits').fetchone()[0]; print(f'[BeatWise] Seeded {seed_demo_visits(c)} demo visits.') if cnt==0 else None; c.close()"
)

REM 6. Check port availability
"%VENV_PY%" -c "import socket, sys; s=socket.socket(); err=s.connect_ex(('127.0.0.1', int(sys.argv[1]))); s.close(); raise SystemExit(1 if err == 0 else 0)" %PORT% >nul 2>nul
if errorlevel 1 (
  echo Error: Port %PORT% is already in use. Stop the other process or set PORT=8001 before running run.bat.
  exit /b 1
)

echo.
echo BeatWise is starting on port %PORT%:
echo   Base URL:       http://localhost:%PORT%
echo   BDM App (demo): http://localhost:%PORT%/?demo=1
echo   Manager View:   http://localhost:%PORT%/manager.html
echo.

"%VENV_PY%" -m uvicorn src.api.main:app --host 0.0.0.0 --port %PORT%

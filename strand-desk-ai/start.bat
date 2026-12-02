@echo off
REM One-click launcher for Windows: backend + scheduler on :8000 (serving the PWA), preview on :5173.
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo [strand] creating virtualenv
  python -m venv .venv || goto :error
)
set VPY=.venv\Scripts\python.exe
%VPY% -c "import fastapi, lightgbm, duckdb, polars" 2>nul
if errorlevel 1 (
  echo [strand] installing pinned backend dependencies
  %VPY% -m pip install --upgrade pip >nul
  %VPY% -m pip install --only-binary ":all:" -r backend\requirements.txt || goto :error
)
if not exist backend\storage\market.duckdb (
  echo [strand] first run: downloading genuine market history
  %VPY% -m backend.data.store --bootstrap || goto :error
)
if not exist backend\storage\strategy_status.json (
  echo [strand] running the walk-forward validation audit
  %VPY% -m backend.validation.run_audit || goto :error
)
where npm >nul 2>nul
if not errorlevel 1 if not exist frontend\dist\index.html (
  echo [strand] building the PWA
  pushd frontend && call npm install --no-audit --no-fund && call npm run build && popd
)
start "STRAND DESK backend" %VPY% -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
where npm >nul 2>nul
if not errorlevel 1 if exist frontend\dist\index.html (
  start "STRAND DESK preview" /D frontend cmd /c npx vite preview --port 5173 --strictPort
)
timeout /t 6 /nobreak >nul
start "" http://localhost:8000
echo [strand] STRAND DESK running at http://localhost:8000 (close the backend window to stop)
goto :eof
:error
echo [strand] setup failed - see the messages above
exit /b 1

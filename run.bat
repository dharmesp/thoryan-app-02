@echo off
REM Start the AmpMiner dashboard locally.
REM Frees the port first (kills whatever is listening on it), then runs the backend with auto-reload.
setlocal EnableDelayedExpansion
cd /d "%~dp0"

REM Port: read PORT from .env if set, else 8080.
set "PORT=8080"
if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
    if /i "%%A"=="PORT" set "PORT=%%B"
  )
)

REM First-time setup if the virtual environment is missing.
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv || (echo Python not found. Install Python 3.13+ and retry. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Dependency install failed. & pause & exit /b 1)
)
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env from .env.example. Fill in SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY, then run again.
  pause
  exit /b 1
)

REM Keep dependencies in sync with requirements.txt (quick when nothing changed).
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || (echo Dependency install failed. & pause & exit /b 1)

REM Stop earlier copies of this app's server. On Windows, uvicorn's reload workers keep a copy of
REM the listening socket, so an old copy can keep answering even after the listener PID is killed.
REM Only processes started from this folder's .venv are touched.
echo Stopping old AmpMiner servers...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$venv='%~dp0.venv\'; Get-CimInstance Win32_Process -Filter 'Name=''python.exe''' | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venv,[StringComparison]::OrdinalIgnoreCase) -and $_.CommandLine -match '-m backend' } | ForEach-Object { Write-Host ('  Stopping PID ' + $_.ProcessId); taskkill /F /T /PID $_.ProcessId 2>&1 | Out-Null }"

REM Kill anything else listening on the port (/T also kills child processes, e.g. the reload worker).
echo Freeing port %PORT%...
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:":%PORT% .*LISTENING"') do (
  if not "%%P"=="0" (
    echo   Killing PID %%P
    taskkill /F /T /PID %%P >nul 2>&1
  )
)

echo Starting AmpMiner on http://localhost:%PORT%  (Ctrl+C to stop)
".venv\Scripts\python.exe" -m backend --reload

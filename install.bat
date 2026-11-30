@echo off
setlocal
cd /d "%~dp0"

echo Installing local application dependencies...

if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
    if errorlevel 1 (
      echo ERROR: Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
      goto :error
    )
    py -3 -m venv .venv
    if errorlevel 1 (
      echo ERROR: Could not create the Python virtual environment.
      goto :error
    )
  ) else (
    where python >nul 2>nul
    if errorlevel 1 (
      echo ERROR: Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
      goto :error
    )
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
    if errorlevel 1 (
      echo ERROR: Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
      goto :error
    )
    python -m venv .venv
    if errorlevel 1 (
      echo ERROR: Could not create the Python virtual environment.
      goto :error
    )
  )
)

".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo ERROR: The existing .venv uses Python older than 3.11. Remove only the .venv folder and run install.bat again.
  goto :error
)

where node >nul 2>nul
if errorlevel 1 (
  echo ERROR: Node.js 22.12 or newer is required. Install it from https://nodejs.org/
  goto :error
)
node -e "const [major,minor]=process.versions.node.split('.').map(Number); process.exit(major > 22 || (major === 22 && minor >= 12) ? 0 : 1)"
if errorlevel 1 (
  echo ERROR: Node.js 22.12 or newer is required. Current version:
  node --version
  goto :error
)

echo Installing backend runtime packages...
".venv\Scripts\python.exe" -m pip install -r backend\requirements-runtime.lock
if errorlevel 1 (
  echo ERROR: Backend dependency installation failed.
  goto :error
)

echo Installing frontend packages...
call npm.cmd --prefix frontend ci
if errorlevel 1 (
  echo ERROR: Frontend dependency installation failed.
  goto :error
)

if not exist ".env" (
  copy /Y ".env.example" ".env" >nul
  if errorlevel 1 (
    echo ERROR: Could not create .env from .env.example.
    goto :error
  )
  echo Created .env with local defaults. Live provider access is disabled.
) else (
  echo Keeping your existing .env configuration.
)

echo.
echo Installation complete. Run start.bat to launch the app.
pause
exit /b 0

:error
echo.
echo Installation did not complete. Fix the error above and run install.bat again.
pause
exit /b 1

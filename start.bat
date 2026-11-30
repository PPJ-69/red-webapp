@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Backend dependencies are not installed. Run install.bat first.
  goto :error
)
if not exist "frontend\node_modules\vite\bin\vite.js" (
  echo ERROR: Frontend dependencies are not installed. Run install.bat first.
  goto :error
)
if not exist ".env" (
  echo ERROR: .env is missing. Run install.bat to create it from .env.example.
  goto :error
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\local\start.ps1"
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo The application could not be started. See the message above.
pause
exit /b 1

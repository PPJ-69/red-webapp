@echo off
setlocal
cd /d "%~dp0"

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\local\stop.ps1"
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo The application could not be stopped cleanly. See the message above.
pause
exit /b 1

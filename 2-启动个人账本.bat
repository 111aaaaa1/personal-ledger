@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.deps"
set "PY=C:\Users\Lenovo\AppData\Local\Programs\Python\Python315\python.exe"
if not exist "%PY%" set "PY=python"
echo Starting PersonalLedger...
echo.
echo After you see "Running on http://127.0.0.1:5000",
echo open this address in Edge or Chrome:
echo.
echo     http://127.0.0.1:5000
echo.
echo Keep this black window open while using the app.
echo Press Ctrl+C to stop the server.
echo.
"%PY%" app.py
echo.
echo Server stopped. Press any key to close.
pause >nul

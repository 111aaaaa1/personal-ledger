@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.deps"
set "PY=C:\Users\Lenovo\AppData\Local\Programs\Python\Python315\python.exe"
if not exist "%PY%" set "PY=python"
echo Running tests...
"%PY%" -m pytest -q
echo.
echo Done. If you see "74 passed", tests are OK.
echo Press any key to close this window.
pause >nul

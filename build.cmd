@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe tools\build.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo See README.md for setup instructions.
pause
exit /b 1

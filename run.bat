@echo off
cd /d "%~dp0"
set PY=python
py -3 --version >nul 2>&1 && set PY=py -3
%PY% --version >nul 2>&1
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Could not install the packages. Check your internet connection.
  pause
  exit /b 1
)
.venv\Scripts\python.exe app.py
pause

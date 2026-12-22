@echo off
rem offkey.cmd - runs scripts\offkey.py with this folder's Python environment (.venv).
rem Usage: .\offkey.cmd [options]    (options: .\offkey.cmd --help)
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo error: no Python environment at %~dp0.venv 1>&2
  echo Create it: python -m venv .venv ^&^& .venv\Scripts\python -m pip install -r requirements.txt ^&^& .venv\Scripts\python -m pip install -e . 1>&2
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\offkey.py" %*

@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment not found. Run: py -3.11 -m venv .venv
  pause
  exit /b 1
)
".venv\Scripts\python.exe" code\app.py
if errorlevel 1 pause

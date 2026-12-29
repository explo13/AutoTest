@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto :fail
)
".venv\Scripts\python.exe" -m pip install -r code\requirements-demo.txt
if errorlevel 1 goto :fail
echo.
echo Dependencies installed. Next run build_demo.bat and start.bat.
pause
exit /b 0
:fail
echo Installation failed. Please send the error output.
pause
exit /b 1

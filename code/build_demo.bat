@echo off
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name DeskDemoBug --distpath code\sample_targets\dist --workpath code\sample_targets\build --specpath code\sample_targets code\sample_targets\demo_app.py
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name DeskDemoFixed --distpath code\sample_targets\dist --workpath code\sample_targets\build --specpath code\sample_targets code\sample_targets\demo_app.py
if errorlevel 1 goto :fail
echo.
echo Build complete:
echo code\sample_targets\dist\DeskDemoBug\DeskDemoBug.exe
echo code\sample_targets\dist\DeskDemoFixed\DeskDemoFixed.exe
pause
exit /b 0
:fail
echo Build failed. First install dependencies using install.bat.
pause
exit /b 1

@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
 py -3.13 -m venv .venv || py -3.12 -m venv .venv || py -3 -m venv .venv
)
if not exist .venv\Scripts\python.exe goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Setup complete.
pause
exit /b 0
:fail
echo Setup failed.
pause
exit /b 1

@echo off
cd /d "%~dp0"
py -3 -m pip install -r requirements.txt pyinstaller
py -3 -m PyInstaller --noconfirm --clean --onedir --windowed --name MultiStationVideoEditor --add-data "config.json;." main.py
if errorlevel 1 pause

@echo off
cd /d "%~dp0"
python -m PyInstaller --noconfirm --onefile --windowed --icon="assets/app_icon.ico" --name "NghichThuyHan_AutoPiano" --add-data "ui;ui" app.py
echo.
echo Build xong! File EXE nam trong thu muc: dist\NghichThuyHan_AutoPiano.exe
pause

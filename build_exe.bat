@echo off
REM Build a single-file Windows EXE for Govee Game Sync.
REM Output: dist\GoveeGameSync.exe  (double-click to run; no Python needed)

echo Installing build + runtime dependencies...
pip install -r requirements.txt
pip install pyinstaller

echo.
echo Building EXE...
pyinstaller --onefile --windowed --name GoveeGameSync --icon icon.ico --add-data "icon.ico;." --collect-all dxcam --hidden-import comtypes --hidden-import pystray._win32 --clean app.py

echo.
echo ============================================================
echo  Done. Your app is here:  dist\GoveeGameSync.exe
echo  config.json is created next to the EXE on first save.
echo ============================================================
pause

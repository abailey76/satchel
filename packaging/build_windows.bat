@echo off
REM Builds dist\Satchel.exe — a single self-contained executable (no Python needed to run it).
REM Run from the project folder on Windows with Python 3.10+ installed (python.org build includes Tk).
python -m pip install --upgrade pyinstaller truststore
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Satchel ^
  --hidden-import satchel.gui.app --hidden-import truststore packaging\launcher.py
echo.
echo Built dist\Satchel.exe
echo Portable mode: create a folder named "satchel-data" next to Satchel.exe.

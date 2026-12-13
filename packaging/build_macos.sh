#!/bin/sh
# Builds dist/Satchel.app. Run from the project folder on a Mac with Python 3.10+
# from python.org (its Tk is more reliable than the system or Homebrew one).
set -e
python3 -m pip install --upgrade pyinstaller truststore
python3 -m PyInstaller --noconfirm --clean --windowed --name Satchel \
  --osx-bundle-identifier org.satchel.addonmanager \
  --hidden-import satchel.gui.app --hidden-import truststore packaging/launcher.py
echo
echo "Built dist/Satchel.app"
echo "The app is unsigned. To open it the first time, see the macOS section of TESTING.md."

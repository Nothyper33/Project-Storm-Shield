@echo off
rem Optional: builds "dist\Storm Shield.exe" on your own PC. GitHub builds the same file for you.
cd /d "%~dp0"
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --onefile --noconsole --name "Storm Shield" --icon assets\icon.ico --add-data "assets;assets" --collect-binaries imageio_ffmpeg --collect-all windows_capture stw_app.py
pause

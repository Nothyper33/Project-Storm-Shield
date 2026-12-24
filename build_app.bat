@echo off
cd /d "%~dp0"
echo Installing the packaging tool...
pip install pyinstaller
echo.
echo Building the app (this takes a few minutes)...
pyinstaller --noconsole --noconfirm --name "Storm Shield" --icon assets\icon.ico stw_app.py
if not exist "dist\Storm Shield" goto failed
rem The language data is copied next to the app. Your own settings and webhook are NOT copied.
xcopy /E /I /Y assets "dist\Storm Shield\assets" >nul
if exist tessdata xcopy /E /I /Y tessdata "dist\Storm Shield\tessdata" >nul
echo.
echo Done. Your app is in the folder:  dist\Storm Shield
echo Open "Storm Shield.exe" in that folder. Keep the tessdata folder next to it.
goto end
:failed
echo.
echo The build failed. Scroll up for the error.
:end
pause

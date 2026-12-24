@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul && start "" pythonw stw_app.py || start "" python stw_app.py

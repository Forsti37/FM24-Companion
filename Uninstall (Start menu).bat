@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_app.ps1" -Uninstall
pause

@echo off
rem Adds "FM24 Companion" to your Start menu (no admin rights needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_app.ps1"
pause

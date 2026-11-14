@echo off
rem FM24 Companion: starts the local server and opens the app in your browser.
cd /d "%~dp0"
set FMC_DATA=%~dp0data
set PY=%~dp0python\python.exe
if not exist "%PY%" set PY=python
echo FM24 Companion: http://127.0.0.1:8770  (keep this window open, Ctrl+C stops it)
start "" http://127.0.0.1:8770
"%PY%" -s -m fmcompanion.cli serve
pause

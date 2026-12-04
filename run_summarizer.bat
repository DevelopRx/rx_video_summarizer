@echo off
rem Starts Rx Video Summarizer with the newest Python 3 installed.
rem   run_summarizer.bat --doctor    checks the installed tools and says what to fix
cd /d "%~dp0"
set "PY=python"
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
%PY% rx_video_summarizer.py %*
if errorlevel 1 pause

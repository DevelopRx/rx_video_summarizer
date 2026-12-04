@echo off
rem Builds "Rx Video Summarizer.exe" from rx_video_summarizer.py and the rxvideo folder next to it.
rem Run it again whenever you want the newest yt-dlp inside the .exe.
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "rx_video_summarizer.py" goto missing
if not exist "rxvideo\__init__.py" goto missing

rem The newest Python 3 installed (py picks it), or "python"; it must be 3.11 or newer.
set "PY=python"
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto old_python

echo Updating PyInstaller, yt-dlp (with curl-cffi, for Rumble) and Pillow...
%PY% -m pip install -U pyinstaller -r requirements.txt
if errorlevel 1 goto failed

rem The icon: for the .exe file, and packed inside it for the window and taskbar
set "ICON="
if exist "RxVideoSummarizer.ico" set "ICON=--icon RxVideoSummarizer.ico --add-data RxVideoSummarizer.ico;."

echo Building the .exe (this takes a minute or two)...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "Rx Video Summarizer" %ICON% --add-data "rxvideo\assets;rxvideo\assets" rx_video_summarizer.py
if errorlevel 1 goto failed

rmdir /s /q build >nul 2>nul
del "Rx Video Summarizer.spec" >nul 2>nul
echo.
echo Done: %~dp0dist\Rx Video Summarizer.exe
explorer "%~dp0dist"
goto end

:missing
echo Can't find rx_video_summarizer.py and the rxvideo folder in %~dp0
echo Keep this file in the program's folder.
goto end

:old_python
echo Python 3.11 or newer is needed (current yt-dlp doesn't install on older versions).
echo Install it from https://www.python.org/downloads/ and run this file again.
goto end

:failed
echo.
echo The build failed. See the messages above.

:end
pause
exit /b

@echo off
rem Builds Rx Video Summarizer for Windows from rx_video_summarizer.py and the rxvideo folder next to it:
rem   dist\Rx Video Summarizer\                      the program's folder:
rem       Rx Video Summarizer.exe                      the program (one file, runs without Python)
rem       LICENSE, README.md, _images\                 the license, and the README with its pictures
rem   dist\Rx Video Summarizer <version> portable.zip  that folder, zipped, to hand out
rem Unzip it anywhere and run Rx Video Summarizer.exe: it keeps its settings and recent videos in
rem an app_data folder next to itself. Run this again whenever you want the newest yt-dlp inside.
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

echo Updating PyInstaller, yt-dlp (with curl-cffi, for Rumble), Pillow and fpdf2...
%PY% -m pip install -U pyinstaller -r requirements.txt
if errorlevel 1 goto failed
set "VER="
for /f "delims=" %%V in ('%PY% -c "import rxvideo; print(rxvideo.VERSION)"') do set "VER=%%V"
if not defined VER set "VER=dev"

rem The icon: for the .exe file, and packed inside it for the window and taskbar
set "ICON="
if exist "RxVideoSummarizer.ico" set "ICON=--icon RxVideoSummarizer.ico --add-data RxVideoSummarizer.ico;."

echo Building the .exe, this takes a minute or two...
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "Rx Video Summarizer" %ICON% --add-data "rxvideo\assets;rxvideo\assets" --distpath "build\exe" rx_video_summarizer.py
if errorlevel 1 goto failed

echo Making the program's folder...
set "APPDIR=dist\Rx Video Summarizer"
if exist "%APPDIR%" rmdir /s /q "%APPDIR%"
mkdir "%APPDIR%"
if errorlevel 1 goto failed
move /y "build\exe\Rx Video Summarizer.exe" "%APPDIR%\" >nul
if errorlevel 1 goto failed
copy /y "LICENSE" "%APPDIR%\" >nul
copy /y "README.md" "%APPDIR%\" >nul
if exist "_images" xcopy /e /i /y /q "_images" "%APPDIR%\_images" >nul

echo Packing the portable zip...
set "ZIP=dist\Rx Video Summarizer %VER% portable.zip"
if exist "%ZIP%" del "%ZIP%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Compress-Archive -Path '%APPDIR%' -DestinationPath '%ZIP%'"
if errorlevel 1 goto failed

rmdir /s /q build >nul 2>nul
del "Rx Video Summarizer.spec" >nul 2>nul
echo.
echo Done:
echo   %~dp0%APPDIR%
echo   %~dp0%ZIP%
echo To check it, open the program and use Help, Check Setup. From a command prompt in the program's
echo folder, "Rx Video Summarizer.exe" --doctor prints the same checks.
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

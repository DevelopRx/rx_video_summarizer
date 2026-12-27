@echo off
rem Builds Rx Video Summarizer for Windows from rx_video_summarizer.py and the rxvideo folder next to it:
rem   dist\Rx Video Summarizer\                      the program's folder:
rem       Rx Video Summarizer.exe                      the program (one file, runs without Python)
rem       LICENSE                                      its license, then those of what's inside the .exe
rem       README.md, _images\                          the README with its pictures
rem   dist\Rx Video Summarizer <version> portable.zip  that folder and READ ME FIRST.txt (what to do
rem                                                  about Windows' SmartScreen warning), to hand out
rem Unzip it anywhere and run Rx Video Summarizer.exe: it keeps its settings and recent videos in
rem an app_data folder next to itself. If there is one in dist, this asks whether to delete it; it's
rem kept unless you type Y, and it never goes into the zip. Run this again whenever you want the newest yt-dlp inside.
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "rx_video_summarizer.py" goto missing
if not exist "rxvideo\__init__.py" goto missing
if not exist "build_helper.py" goto missing
rem The program can't be replaced while it runs (from dist, or a copy unzipped elsewhere)
tasklist /FI "IMAGENAME eq Rx Video Summarizer.exe" 2>nul | find /I "Rx Video Summarizer.exe" >nul
if not errorlevel 1 goto running

rem Your library and settings, if you use the program in dist: asked now, deleted only when the build worked
set "APPDIR=dist\Rx Video Summarizer"
set "DELETE_DATA="
if not exist "%APPDIR%\app_data\" goto data_decided
echo.
echo There is an app_data folder in %~dp0%APPDIR%
echo It holds your library, your settings and your own summary styles.
set /p "DELETE_DATA=Delete it and start fresh? Type Y to delete it, or just press Enter to keep it: "
if /i "%DELETE_DATA%"=="Y" goto data_deleted
if /i "%DELETE_DATA%"=="YES" goto data_deleted
set "DELETE_DATA="
echo Keeping app_data.
goto data_decided
:data_deleted
set "DELETE_DATA=1"
echo app_data will be deleted once the new program is built.
:data_decided
echo.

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

rem It's put together in build, so what's in dist stays as it is until the new one is complete
set "NEWDIR=build\new\Rx Video Summarizer"
if exist "build\new" rmdir /s /q "build\new"
if not exist "build\" mkdir "build"
%PY% build_helper.py version "build\version.txt"
if errorlevel 1 goto failed

echo Building the .exe, this takes a minute or two...
rem Left out: AVIF pictures (PIL._avif, 8 MB), which YouTube and Rumble thumbnails don't need, and
rem mutagen (GPL), which yt-dlp only uses to write tags into audio and video files
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name "Rx Video Summarizer" %ICON% --version-file "build\version.txt" --exclude-module PIL._avif --exclude-module mutagen --add-data "rxvideo\assets;rxvideo\assets" --distpath "%NEWDIR%" rx_video_summarizer.py
if errorlevel 1 goto failed

echo Making the program's folder...
%PY% build_helper.py license "%NEWDIR%"
if errorlevel 1 goto failed
copy /y "README.md" "%NEWDIR%\" >nul
if exist "_images" xcopy /e /i /y /q "_images" "%NEWDIR%\_images" >nul
rem Take the old program out of dist, but not app_data (unless you said so), and put the new one in
if defined DELETE_DATA rmdir /s /q "%APPDIR%\app_data"
if defined DELETE_DATA if exist "%APPDIR%\app_data\" goto data_in_use
if exist "%APPDIR%\" del /q "%APPDIR%\*" >nul 2>nul
for /d %%D in ("%APPDIR%\*") do if /i not "%%~nxD"=="app_data" rmdir /s /q "%%D"
xcopy /e /i /y /q "%NEWDIR%" "%APPDIR%" >nul
if errorlevel 1 goto failed

echo Packing the portable zip...
set "ZIP=dist\Rx Video Summarizer %VER% portable.zip"
if exist "%ZIP%" del "%ZIP%"
rem Windows Defender (or another virus scanner) checks a new .exe first and holds it open while
rem it does ("being used by another process"), so the zip is tried again for up to half a minute.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; for ($try = 1; $try -le 10; $try++) { try { if (Test-Path -LiteralPath '%ZIP%') { Remove-Item -LiteralPath '%ZIP%' }; Compress-Archive -Path '%NEWDIR%', 'READ ME FIRST.txt' -DestinationPath '%ZIP%'; exit 0 } catch { if ($try -eq 10) { Write-Host $_.Exception.Message; exit 1 }; Write-Host 'The .exe is still being checked (by a virus scanner?). Trying again in 3 seconds...'; Start-Sleep -Seconds 3 } }"
if errorlevel 1 goto zip_failed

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
echo Can't find rx_video_summarizer.py, build_helper.py and the rxvideo folder in %~dp0
echo Keep this file in the program's folder.
goto end

:old_python
echo Python 3.11 or newer is needed (current yt-dlp doesn't install on older versions).
echo Install it from https://www.python.org/downloads/ and run this file again.
goto end

:running
echo Rx Video Summarizer is open. Close it, then run this again: the program in dist can't be
echo replaced while it runs.
goto end

:data_in_use
echo.
echo app_data couldn't be deleted completely: another program is using a file in it. Close that
echo program, then run this again.
goto end

:zip_failed
echo.
echo The program was built in %~dp0%APPDIR%
echo but the zip couldn't be made: a virus scanner or another program is still using the .exe.
echo Wait a minute and run this again, or zip that folder yourself.
goto end

:failed
echo.
echo The build failed. See the messages above.

:end
pause
exit /b

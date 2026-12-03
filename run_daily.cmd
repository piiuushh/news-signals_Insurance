@echo off
REM Daily local run: fetch -> classify -> score -> push to the Google Sheet.
REM Settings (sheet ID, key path, state file) live in %USERPROFILE%\.config\news-signals\settings.cmd,
REM outside the repo and outside OneDrive. Log: %USERPROFILE%\.config\news-signals\run.log
setlocal
cd /d "%~dp0"
set "SETTINGS=%USERPROFILE%\.config\news-signals\settings.cmd"
if not exist "%SETTINGS%" (
    echo Missing %SETTINGS% - see README "Run it daily on your own machine".
    exit /b 1
)
call "%SETTINGS%"
python run.py %* >> "%USERPROFILE%\.config\news-signals\run.log" 2>&1

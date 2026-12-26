@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0companion\setup.ps1"
set "SETUP_EXIT=%ERRORLEVEL%"
echo.
if "%SETUP_EXIT%"=="0" (
    echo Setup finished. Run companion\start.bat before playing.
) else (
    echo Setup failed or requires a restart. Read the message above.
)
pause
exit /b %SETUP_EXIT%

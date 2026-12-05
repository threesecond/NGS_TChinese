@echo off
chcp 65001 >nul
setlocal
where pwsh >nul 2>nul
if %errorlevel%==0 (
    pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1" %*
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1" %*
)
set "RC=%errorlevel%"
echo.
if not "%~1"=="-Yes" pause
exit /b %RC%

@echo off
setlocal
title xKiller Palworld Server Manager
for %%P in ("py -3" "python") do (
  %%~P -c "" >nul 2>nul && (
    %%~P "%~dp0launch.py" %*
    exit /b
  )
)
echo This app needs Python, and it was not found on this computer.
echo The download page opens now. Install the newest version, then open this file again.
start "" "https://www.python.org/downloads/"
pause

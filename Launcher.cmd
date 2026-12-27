@echo off
setlocal
title xKiller Palworld Server Manager
if "%~1"=="--new-python" goto new_python

:open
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
exit /b

rem The app starts this file with: --new-python 3.15 1234
rem The first number is the Python to get. The second is the app itself, which has to close first.
:new_python
echo Waiting for the app to close.
:wait
tasklist /nh /fi "PID eq %~3" 2>nul | find " %~3 " >nul && (
  ping -n 2 127.0.0.1 >nul
  goto wait
)
rem Python's own installer is called pymanager. Windows can fetch it when it is not here yet.
where pymanager >nul 2>nul || (
  echo Getting Python's own installer.
  winget install 9NQ7512CXL7T -e --accept-package-agreements --accept-source-agreements --disable-interactivity
)
set "PATH=%PATH%;%LocalAppData%\Microsoft\WindowsApps"
echo Getting Python %~2.
pymanager install --update --yes %~2 || (
  echo.
  echo That did not work. The download page opens now, and the app opens with the Python it had.
  start "" "https://www.python.org/downloads/"
)
shift
shift
shift
py -3 -c "" >nul 2>nul && (
  py -3 "%~dp0launch.py"
  exit /b
)
python "%~dp0launch.py"
exit /b

@echo off
setlocal
set "logdir=%LOCALAPPDATA%\MrALWClip"
if not exist "%logdir%" mkdir "%logdir%"
echo Starting MrALW Clip. Leave this window open until the app exits.
>>"%logdir%\exit-code.log" echo %DATE% %TIME% start
start "" /wait "%~dp0MrALWClip.exe"
set "result=%ERRORLEVEL%"
>>"%logdir%\exit-code.log" echo %DATE% %TIME% exit=%result%
echo MrALW Clip exited with code %result%.
echo Log location: "%logdir%\exit-code.log"
if not defined CI pause
exit /b %result%

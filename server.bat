@echo off
rem PDF Workbench server control.   server.bat [start|stop|restart|status|open|logs]
rem Double-click (no argument) for a menu.  Port can be changed with:  set PORT=9000 ^& server.bat start
setlocal EnableDelayedExpansion
cd /d "%~dp0"
if not defined PORT set PORT=8765
set "URL=http://localhost:%PORT%"
if not exist logs mkdir logs

set "ACTION=%~1"
if "%ACTION%"=="" goto menu
if /i "%ACTION%"=="start"   goto start
if /i "%ACTION%"=="stop"    goto stop
if /i "%ACTION%"=="restart" goto restart
if /i "%ACTION%"=="status"  goto status
if /i "%ACTION%"=="open"    goto open
if /i "%ACTION%"=="logs"    goto logs
echo Unknown command "%ACTION%".  Use: start ^| stop ^| restart ^| status ^| open ^| logs
exit /b 2

:menu
set "PID="
call :findpid
if defined PID (echo PDF Workbench is RUNNING on %URL%  ^(pid !PID!^)) else (echo PDF Workbench is STOPPED)
echo.
echo   [S] Start     [X] Stop     [R] Restart     [O] Open in browser     [L] Show log     [Q] Quit
choice /c SXROLQ /n /m "Choose: "
if errorlevel 6 exit /b 0
if errorlevel 5 goto logs
if errorlevel 4 goto open
if errorlevel 3 goto restart
if errorlevel 2 goto stop
if errorlevel 1 goto start
exit /b 0

:findpid
set "PID="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:":%PORT% .*LISTENING"') do set "PID=%%p"
exit /b 0

:start
call :findpid
if defined PID (
  echo Already running on %URL%  ^(pid !PID!^)
  if "%ACTION%"=="" start "" "%URL%"
  goto :eof
)
where python >nul 2>&1 || (echo Python was not found on PATH. & exit /b 1)
echo Starting PDF Workbench on %URL% ...
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath cmd.exe -ArgumentList '/c','python -m uvicorn workbench.server:app --port %PORT% >> logs\server.log 2>&1'"
set /a tries=0
:waitup
ping -n 2 127.0.0.1 >nul
call :findpid
if defined PID goto up
set /a tries+=1
if !tries! lss 30 goto waitup
echo The server did not come up in 30 s.  Last log lines:
powershell -NoProfile -Command "Get-Content logs\server.log -Tail 15"
exit /b 1
:up
echo Running on %URL%  ^(pid !PID!^).  Log: logs\server.log
if "%ACTION%"=="" start "" "%URL%"
goto :eof

:stop
call :findpid
if not defined PID (
  echo Not running.
  goto :eof
)
taskkill /PID !PID! /T /F >nul 2>&1
ping -n 2 127.0.0.1 >nul
call :findpid
if defined PID (echo Could not stop pid !PID!. & exit /b 1) else echo Stopped.
goto :eof

:restart
call :stop
call :start
goto :eof

:status
call :findpid
if defined PID (echo RUNNING on %URL%  ^(pid !PID!^)) else (echo STOPPED & exit /b 1)
goto :eof

:open
start "" "%URL%"
goto :eof

:logs
if not exist logs\server.log (echo No log yet. & goto :eof)
powershell -NoProfile -Command "Get-Content logs\server.log -Tail 40"
if "%ACTION%"=="" pause
goto :eof

@echo off
rem Archery game launcher: DB(4000) -> App(3000) -> Web(8080)
rem Double-click to start. Press any key in this window to stop all servers.
setlocal
cd /d "%~dp0"

where node >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js not found. Install Node.js 22.5 or later.
    pause
    exit /b 1
)

if not exist "web\node_modules" (
    echo Installing web dependencies...
    pushd web
    call npm install
    popd
)

rem Stop anything already using the ports
call :stop_servers

echo Starting DB  (4000)...
start "archery-db"  /min /d "%~dp0db"  node server.js
timeout /t 1 /nobreak >nul
echo Starting App (3000)...
start "archery-app" /min /d "%~dp0app" node server.js
echo Starting Web (8080)...
start "archery-web" /min /d "%~dp0web" node server.js
timeout /t 2 /nobreak >nul

start "" http://localhost:8080

echo.
echo Game running at http://localhost:8080
echo Press any key to stop all servers...
pause >nul

call :stop_servers
echo Servers stopped.
timeout /t 2 /nobreak >nul
exit /b 0

:stop_servers
for %%P in (3000 4000 8080) do (
    for /f "tokens=5" %%I in ('netstat -ano ^| findstr /r /c:":%%P .*LISTENING"') do (
        taskkill /PID %%I /F >nul 2>nul
    )
)
exit /b 0

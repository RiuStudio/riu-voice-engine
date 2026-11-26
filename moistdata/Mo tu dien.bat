@echo off
setlocal
cd /d "%~dp0.."
set "PORT=8001"
if exist "data\engine.port" set /p PORT=<"data\engine.port"
start "" "http://127.0.0.1:%PORT%/settings#dictionary"

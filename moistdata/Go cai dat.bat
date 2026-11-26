@echo off
setlocal
cd /d "%~dp0.."
echo  Go cai Riu Voice Engine
echo  - Xoa tu khoi dong cung may
echo  - Tat engine
echo  - GIU LAI du lieu va tu dien
echo.
choice /c YN /m " Tiep tuc go cai dat"
if errorlevel 2 exit /b 0
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\uninstall.ps1"
echo.
choice /c YN /m " Xoa luon du lieu va tu dien"
if errorlevel 2 goto done
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\uninstall.ps1" -Purge

:done
echo.
pause

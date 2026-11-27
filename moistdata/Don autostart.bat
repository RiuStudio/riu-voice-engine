@echo off
chcp 65001 >nul
title Riu Voice Engine - don autostart
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\scripts\cleanup.ps1"
echo.
pause

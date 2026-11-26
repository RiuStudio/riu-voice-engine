@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

title Riu Voice Engine - cai dat
echo.
echo  ============================================
echo    Riu Voice Engine - cai dat tu khoi dong
echo  ============================================
echo.

set "PY=runtime\python.exe"
if exist "%PY%" goto havepython

rem ---- No bundled runtime yet: fetch portable Python + deps (first run only). ----
echo  Chua co Python portable. Dang tai ve (chi lan dau)...
set "PYDIR=%TEMP%\riu-py"
rem Always a fresh download: python-build-standalone ships pip, the official
rem "embeddable" zip does not.
set "PYZIP=%TEMP%\riu-python-pbs.tar.gz"
del /q "%PYZIP%" 2>nul

powershell.exe -NoProfile -Command ^
  "$ErrorActionPreference='Stop';" ^
  "$rel = Invoke-RestMethod -Headers @{'User-Agent'='riu'} 'https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest';" ^
  "$a = $rel.assets | Where-Object { $_.name -like 'cpython-3.12.*-x86_64-pc-windows-msvc-install_only.tar.gz' } | Select-Object -First 1;" ^
  "if (-not $a) { exit 1 };" ^
  "Invoke-WebRequest -Uri $a.browser_download_url -OutFile '%PYZIP%'"
if errorlevel 1 (
  echo  [x] Khong tai duoc Python. Kiem tra ket noi mang roi chay lai.
  pause
  exit /b 1
)

echo  Giai nen Python...
if exist "%PYDIR%" rmdir /s /q "%PYDIR%"
if exist "runtime" rmdir /s /q "runtime"
mkdir "%PYDIR%"
tar -xzf "%PYZIP%" -C "%PYDIR%"
if errorlevel 1 (
  echo  [x] Giai nen Python that bai.
  pause
  exit /b 1
)
move /y "%PYDIR%\python" "runtime" >nul
rmdir /s /q "%PYDIR%"

if not exist "%PY%" (
  echo  [x] Python portable khong hop le.
  pause
  exit /b 1
)

echo  Cai thu vien (vieneu, fastapi...). Buoc nay mat vai phut lan dau.
"%PY%" -m pip install --quiet --no-warn-script-location --upgrade pip
"%PY%" -m pip install --quiet --no-warn-script-location -r requirements.txt
if errorlevel 1 (
  echo  [x] Cai thu vien that bai. Xem thong bao phia tren.
  pause
  exit /b 1
)
del /q "%PYZIP%" 2>nul

:havepython
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\install.ps1"
if errorlevel 1 (
  echo.
  echo  [x] Cai dat that bai. Xem thong bao phia tren.
  pause
  exit /b 1
)

echo.
echo  Dang cho engine san sang (lan dau co the tai model)...
set "PORT=8001"
for /l %%i in (1,1,180) do (
  powershell.exe -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:%PORT%/health'; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>&1
  if not errorlevel 1 goto ready
  ping -n 2 127.0.0.1 >nul
)
echo  [!] Engine chua phan hoi - xem data\logs\engine.log
echo.
pause
exit /b 1

:ready
start "" "http://127.0.0.1:%PORT%/settings"
echo.
echo  [OK] Engine chay tai http://127.0.0.1:%PORT%
echo       Tu lan sau, engine tu chay moi khi mo may.
echo       Mo lai cai dat: Start Menu - Riu Voice Engine
echo.
ping -n 7 127.0.0.1 >nul
exit /b 0

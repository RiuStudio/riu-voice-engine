@echo off
rem ============================================================
rem  Riu Voice Engine - go autostart khi thu muc da bi xoa
rem
rem  Tai file nay va bam dup. Khong can cai dat gi.
rem  Chi xoa muc khoi dong CUA ENGINE NAY + tat tien trinh cua no.
rem ============================================================
chcp 65001 >nul
title Riu Voice Engine - don dep autostart

echo Dang don dep autostart cua Riu Voice Engine...
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='SilentlyContinue';" ^
  "$Startup=[Environment]::GetFolderPath('Startup');" ^
  "$lnk=Join-Path $Startup 'Riu Voice Engine.lnk';" ^
  "if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Host '  [removed] Shortcut khoi dong' -ForegroundColor Green } else { Write-Host '  [absent]  Shortcut khoi dong' };" ^
  "$app=Join-Path ([Environment]::GetFolderPath('Programs')) 'Riu Voice Engine';" ^
  "if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force; Write-Host '  [removed] Thu muc Start Menu' -ForegroundColor Green };" ^
  "foreach ($port in @(8001, $env:RIU_PORT)) {" ^
  "  if (-not $port) { continue };" ^
  "  try {" ^
  "    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop;" ^
  "    foreach ($c in $conns) {" ^
  "      $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue;" ^
  "      if ($p -and $p.ProcessName -match 'python|wscript') {" ^
  "        Stop-Process -Id $p.Id -Force; Write-Host ('  [stopped] ' + $p.ProcessName + ' (pid ' + $p.Id + ')') -ForegroundColor Green } } } catch {} };"

echo.
echo Xong. Lan dang nhap tiep theo se khong con loi.
echo.
pause

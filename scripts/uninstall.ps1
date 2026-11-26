<#
  Riu Voice Engine - go cai dat: xoa autostart, tat engine, GIU LAI data\ va models\.
  Dung tham so -Purge de xoa luon du lieu.
#>
param([switch]$Purge)

$ErrorActionPreference = "SilentlyContinue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

& (Join-Path $PSScriptRoot "stop.ps1")

$Startup = [Environment]::GetFolderPath("Startup")
Remove-Item -Force (Join-Path $Startup "Riu Voice Engine.lnk") -ErrorAction SilentlyContinue

$AppFolder = Join-Path ([Environment]::GetFolderPath("Programs")) "Riu Voice Engine"
if (Test-Path $AppFolder) { Remove-Item -Recurse -Force $AppFolder }

if ($Purge) {
  Remove-Item -Recurse -Force (Join-Path $Root "data") -ErrorAction SilentlyContinue
  Write-Host "Da xoa du lieu cai dat va tu dien." -ForegroundColor Yellow
}

Write-Host "Da go autostart cua Riu Voice Engine." -ForegroundColor Green

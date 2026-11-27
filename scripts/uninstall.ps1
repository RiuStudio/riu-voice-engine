<#
  Riu Voice Engine - go cai dat: xoa autostart, tat engine, GIU LAI data\ va models\.
  Dung tham so -Purge de xoa luon du lieu.

  Van chay duoc khi thu muc bi xoa mot phan: khong dung Resolve-Path cho -Root,
  va bo qua stop.ps1 neu file do khong con.
#>
param([switch]$Purge)

$ErrorActionPreference = "SilentlyContinue"

# Do NOT Resolve-Path here: if the folder was deleted mid-way this script would
# abort before cleaning the autostart, which is the part that matters.
$Root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))

$stopScript = Join-Path $PSScriptRoot "stop.ps1"
if (Test-Path -LiteralPath $stopScript) { & $stopScript }

$Startup = [Environment]::GetFolderPath("Startup")
if ($Startup) {
  Remove-Item -LiteralPath (Join-Path $Startup "Riu Voice Engine.lnk") -Force
}

$AppFolder = Join-Path ([Environment]::GetFolderPath("Programs")) "Riu Voice Engine"
if (Test-Path -LiteralPath $AppFolder) { Remove-Item -LiteralPath $AppFolder -Recurse -Force }

if ($Purge) {
  Remove-Item -LiteralPath (Join-Path $Root "data") -Recurse -Force
  Write-Host "Da xoa du lieu cai dat va tu dien." -ForegroundColor Yellow
}

Write-Host "Da go autostart cua Riu Voice Engine." -ForegroundColor Green

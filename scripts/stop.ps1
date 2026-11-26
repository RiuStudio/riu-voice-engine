# Riu Voice Engine - tat engine dang chay (giu nguyen cai dat va tu dien).
# Cong lay tu data\engine.port (engine ghi khi khoi dong), mac dinh 8001,
# de test tren cong khac chi can dat $env:RIU_PORT.
$ErrorActionPreference = "SilentlyContinue"

$Root = Split-Path -Parent $PSScriptRoot
$Port = 8001
if ($env:RIU_PORT) { $Port = [int]$env:RIU_PORT }
else {
  $PortFile = Join-Path $Root "data\engine.port"
  if (Test-Path $PortFile) { $Port = [int]((Get-Content $PortFile -Raw).Trim()) }
}

$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($conn) {
  foreach ($pidValue in ($conn | Select-Object -ExpandProperty OwningProcess -Unique)) {
    Stop-Process -Id $pidValue -Force -ErrorAction SilentlyContinue
    Write-Host "Da tat process $pidValue (cong $Port)."
  }
} else {
  Write-Host "Engine khong chay."
}

$PidFile = Join-Path $Root "data\engine.pid"
if (Test-Path $PidFile) { Remove-Item $PidFile -Force -ErrorAction SilentlyContinue }

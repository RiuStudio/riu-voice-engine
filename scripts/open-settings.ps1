# Mo trang cai dat Riu Voice Engine; khoi dong engine neu chua chay.
$ErrorActionPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot

$Port = "8001"
$PortFile = Join-Path $Root "data\engine.port"
if (Test-Path $PortFile) { $Port = (Get-Content $PortFile -Raw).Trim() }

$alive = $false
try {
  $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$Port/health"
  $alive = $r.StatusCode -eq 200
} catch { $alive = $false }

if (-not $alive) {
  $Vbs = Join-Path $Root "data\start-engine.vbs"
  Start-Process -FilePath "wscript.exe" -ArgumentList ("`"" + $Vbs + "`"") -WorkingDirectory $Root
  Start-Sleep -Seconds 3
}

Start-Process "http://127.0.0.1:$Port/settings"

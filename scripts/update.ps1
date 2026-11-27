#requires -Version 5.1
<#
  Riu Voice Engine - cai ban moi ghi de len ban dang chay.

  Do app/updater.py goi sau khi da tai + giai nen + kiem tra checksum. Engine
  dang chay giu file nen khong the tu ghi de: script nay doi engine thoat, chep
  cay moi (app/, scripts/, runtime/, file goc) len thu muc cai, GIU NGUYEN data/
  (cai dat, tu dien), roi chay lai install.ps1 de khoi dong engine.

  Chay tu data/updates/update.ps1 (khong phai scripts/) vi scripts/ sap bi thay.
#>
param(
  [Parameter(Mandatory = $true)][string]$Root,
  [Parameter(Mandatory = $true)][string]$Staging,
  [Parameter(Mandatory = $true)][string]$Version
)

$ErrorActionPreference = "Stop"

$Data = Join-Path $Root "data"
$Updates = Join-Path $Data "updates"
$StatusFile = Join-Path $Updates "status.json"

function Set-Status {
  param([string]$State, [string]$Message)
  try {
    New-Item -ItemType Directory -Force -Path $Updates | Out-Null
    $payload = [ordered]@{
      state   = $State
      message = $Message
      version = $Version
      at      = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    } | ConvertTo-Json -Compress
    # .NET writer: Set-Content -Encoding UTF8 adds a BOM on PowerShell 5.1.
    [System.IO.File]::WriteAllText($StatusFile, $payload, (New-Object System.Text.UTF8Encoding($false)))
  } catch {
    # A status file we cannot write must never abort the update.
  }
}

function Stop-OurProcesses {
  # Only python processes running from THIS folder: another copy of the engine
  # elsewhere on the machine must keep running.
  $count = 0
  foreach ($proc in (Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue)) {
    $cmd = $proc.CommandLine
    if (-not $cmd) { continue }
    if ($cmd.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -lt 0) { continue }
    try {
      Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
      $count++
    } catch {}
  }
  return $count
}

function Get-EnginePort {
  $port = 8001
  $portFile = Join-Path $Data "engine.port"
  if (Test-Path -LiteralPath $portFile) {
    $raw = (Get-Content -LiteralPath $portFile -Raw -ErrorAction SilentlyContinue)
    if ($raw -and $raw.Trim() -match '^\d+$') { $port = [int]$raw.Trim() }
  }
  return $port
}

try {
  Set-Status "stopping" "Dang dung engine..."

  $stopped = Stop-OurProcesses
  $port = Get-EnginePort
  for ($i = 0; $i -lt 60; $i++) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $busy) { break }
    Stop-OurProcesses | Out-Null
    Start-Sleep -Milliseconds 250
  }
  # Give the OS a moment to release the runtime binaries we are about to replace.
  Start-Sleep -Milliseconds 400

  if (-not (Test-Path -LiteralPath (Join-Path $Staging "app"))) {
    throw "Goi cap nhat khong hop le (thieu app/): $Staging"
  }

  Set-Status "copying" "Dang cai ban $Version..."

  # app/ and scripts/ are mirrored so modules removed upstream disappear too.
  foreach ($sub in @("app", "scripts")) {
    $from = Join-Path $Staging $sub
    if (Test-Path -LiteralPath $from) {
      robocopy $from (Join-Path $Root $sub) /MIR /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
      if ($LASTEXITCODE -ge 8) { throw "robocopy $sub that bai (exit $LASTEXITCODE)" }
    }
  }

  # runtime/ is additive: never delete anything a running build may still need.
  $runtimeFrom = Join-Path $Staging "runtime"
  if (Test-Path -LiteralPath $runtimeFrom) {
    robocopy $runtimeFrom (Join-Path $Root "runtime") /E /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy runtime that bai (exit $LASTEXITCODE)" }
  }

  # Top-level files (launchers, README, VERSION.txt, notices...). data/ is a
  # folder and is skipped on purpose: settings, dictionary and logs survive.
  foreach ($file in (Get-ChildItem -LiteralPath $Staging -File -ErrorAction SilentlyContinue)) {
    Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $Root $file.Name) -Force
  }

  Set-Status "starting" "Dang khoi dong lai engine..."
  $installer = Join-Path $Root "scripts\install.ps1"
  if (Test-Path -LiteralPath $installer) {
    # install.ps1 refreshes the Startup shortcut + Start Menu entries and starts
    # the engine, so autostart keeps working after the update.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer *> $null
    if ($LASTEXITCODE -ne 0) { throw "install.ps1 that bai (exit $LASTEXITCODE)" }
  } else {
    $vbs = Join-Path $Data "start-engine.vbs"
    if (Test-Path -LiteralPath $vbs) {
      Start-Process -FilePath "wscript.exe" -ArgumentList ('"' + $vbs + '"') -WorkingDirectory $Root
    }
  }

  # Drop the downloaded bundle and the unpacked copy; data/updates now only
  # holds status.json, which the new engine reads and the page clears.
  try {
    if (Test-Path -LiteralPath $Staging) { Remove-Item -LiteralPath $Staging -Recurse -Force }
    Get-ChildItem -LiteralPath $Updates -Filter *.zip -ErrorAction SilentlyContinue |
      Remove-Item -Force -ErrorAction SilentlyContinue
  } catch {}

  Set-Status "done" "Da cap nhat len $Version"
} catch {
  Set-Status "error" "$($_.Exception.Message)"
  # Put the engine back up even when the copy failed, so the user is not left
  # without TTS and can retry from the same page.
  try {
    $vbs = Join-Path $Data "start-engine.vbs"
    if (Test-Path -LiteralPath $vbs) {
      Start-Process -FilePath "wscript.exe" -ArgumentList ('"' + $vbs + '"') -WorkingDirectory $Root
    }
  } catch {}
  exit 1
}

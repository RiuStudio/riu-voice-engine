<#
  Verify the published zip end to end, the way a customer would use it.

  Why a zip and not the source tree: the bug that shipped was a fixed
  install.ps1 in the source while dist\ still held an old unpacked folder.
  Testing the source tree would have passed. So this script:

    1. unzips into a throw-away temp directory
    2. checks VERSION.txt matches the zip name
    3. runs install.ps1 (must print "Da cai", must not raise PositionalParameterNotFound)
    4. waits for /health, then calls the dictionary preview endpoint
    5. uninstalls and cleans up

  Usage:  pwsh scripts/verify-portable.ps1 [-Zip <path>] [-Port 8831]
  Exit 0 = verified, 1 = failed (details printed).
#>
param(
  [string]$Zip = "",
  [int]$Port = 8831,
  [switch]$Keep
)

$ErrorActionPreference = "Stop"
$script:Failures = New-Object System.Collections.Generic.List[string]
$script:Report = New-Object System.Collections.Generic.List[string]
# A plain-text report as well: PowerShell progress/CLIXML noise can bury console
# output when the script is driven by a scheduler or another script.
function Say([string]$message, [string]$color = "") {
  $script:Report.Add($message)
  if ($color) { Write-Host $message -ForegroundColor $color } else { Write-Host $message }
}
function Pass([string]$message) { Say -message ("  [OK] " + $message) -color "Green" }
function Fail([string]$message) {
  $script:Failures.Add($message)
  Say -message ("  [x] " + $message) -color "Red"
}

if (-not $Zip) {
  $Dist = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..")).Path "dist"
  $Zip = (Get-ChildItem -Path $Dist -Filter "Riu-Voice-Engine-v*-win-x64.zip" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
}
if (-not $Zip -or -not (Test-Path $Zip)) { Say -message "Khong tim thay zip." -color "Red"; exit 1 }

# A resident engine on this port would answer /health for us and we would grade
# a different build. Refuse to run instead of reporting a false pass.
$occupied = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($occupied) {
  $owner = ($occupied | Select-Object -First 1).OwningProcess
  Say -message "Cong $Port dang bi process $owner chiem - dung lai de khong kiem tra nham." -color "Red"
  Say -message "Tat process do (hoac doi -Port) roi chay lai." -color "Red"
  exit 1
}

Say -message "Kiem tra: $Zip" -color "Cyan"
$zipVersion = (Split-Path $Zip -Leaf) -replace '^Riu-Voice-Engine-v', '' -replace '-win-x64\.zip$', ''

$Sandbox = Join-Path $env:TEMP ("riu-verify-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $Sandbox | Out-Null

try {
  Expand-Archive -Path $Zip -DestinationPath $Sandbox

  # --- 1. Shape -------------------------------------------------------------
  foreach ($required in @("app\api.py", "scripts\install.ps1", "scripts\supervise.py", "requirements.txt",
                          "VERSION.txt", "runtime\python.exe", "data\start-engine.vbs")) {
    if (Test-Path (Join-Path $Sandbox $required)) { Pass "co $required" } else { Fail "thieu $required" }
  }

  # --- 2. Stamp -------------------------------------------------------------
  $stamp = Get-Content (Join-Path $Sandbox "VERSION.txt") -Raw
  if ($stamp -match [regex]::Escape($zipVersion)) { Pass "VERSION.txt khop ten zip ($zipVersion)" }
  else { Fail "VERSION.txt khong khop ten zip ($zipVersion)" }
  $stampLine = ($stamp -split "`n" | Where-Object { $_ -match 'commit:' })
  Say -message "      $($stampLine.Trim())"

  # --- 3. The shipped install.ps1 must be the fixed one ---------------------
  $installText = Get-Content (Join-Path $Sandbox "scripts\install.ps1") -Raw
  if ($installText -match '-[A-Za-z]+\s+""""\s*\+') { Fail "install.ps1 con mau loi -ArgumentList ... +" }
  else { Pass "install.ps1 khong con mau loi noi chuoi" }

  # --- 4. Install (this is what failed for the customer) --------------------
  Say -message "  Chay install.ps1..." -color "Cyan"
  $env:RIU_PORT = "$Port"
  $installLog = Join-Path $Sandbox "install.out.txt"
  $psArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Sandbox "scripts\install.ps1"))
  # -Wait is deliberately NOT used: install.ps1 starts the engine via wscript and
  # that child keeps running, so -Wait would block on the whole process tree.
  # Poll for the marker line instead.
  $proc = Start-Process -FilePath "powershell.exe" -ArgumentList $psArgs -WorkingDirectory $Sandbox `
    -RedirectStandardOutput $installLog -RedirectStandardError (Join-Path $Sandbox "install.err.txt") `
    -WindowStyle Hidden -PassThru
  $deadline = (Get-Date).AddMinutes(3)
  $installOut = ""
  while ((Get-Date) -lt $deadline) {
    if (Test-Path $installLog) { $installOut = Get-Content $installLog -Raw -ErrorAction SilentlyContinue }
    if ($installOut -match 'Da cai Riu Voice Engine') { break }
    if ($proc.HasExited) {
      Start-Sleep -Milliseconds 500
      if (Test-Path $installLog) { $installOut = Get-Content $installLog -Raw -ErrorAction SilentlyContinue }
      break
    }
    Start-Sleep -Milliseconds 500
  }
  if (-not $proc.HasExited) { $proc.WaitForExit(20000) | Out-Null }

  if ($installOut -match 'PositionalParameterNotFound') { Fail "install.ps1 loi PositionalParameterNotFound" }
  elseif ($installOut -match 'Da cai Riu Voice Engine') { Pass "install.ps1 bao cai dat thanh cong" }
  else { Fail "install.ps1 khong bao thanh cong (xem $installLog)" }

  $startupLnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Riu Voice Engine.lnk"
  if (Test-Path $startupLnk) { Pass "da tao shortcut Startup" } else { Fail "khong tao duoc shortcut Startup" }

  # --- 5. Health + dictionary ----------------------------------------------
  Say -message "  Cho /health..." -color "Cyan"
  $health = $null
  for ($i = 0; $i -lt 90; $i++) {
    try { $health = Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2; if ($health.ok) { break } }
    catch { Start-Sleep -Seconds 1 }
  }
  if ($health -and $health.ok) { Pass "health ok (ready=$($health.ready), device=$($health.device))" }
  else { Fail "health khong phan hoi tren cong $Port" }

  if ($health -and $health.ok) {
    $info = Invoke-RestMethod "http://127.0.0.1:$Port/api/system/info" -TimeoutSec 5
    if ($info.version -eq $zipVersion) { Pass "api/system/info version=$($info.version)" }
    else { Fail "api/system/info version='$($info.version)' khac zip '$zipVersion'" }
    if ($info.commit) { Pass "api/system/info commit=$($info.commit)" } else { Fail "api/system/info thieu commit" }

    $body = [System.Text.Encoding]::UTF8.GetBytes('{"text":"Nha o Q.7, gia 2 ty dong."}')
    $preview = Invoke-RestMethod "http://127.0.0.1:$Port/api/dictionary/apply-preview" -Method POST -Body $body -ContentType "application/json; charset=utf-8" -TimeoutSec 10
    if ($preview.hits -and ($preview.hits | Where-Object { $_.term -eq "Q.7" })) { Pass "tu dien ap dung (Q.7)" }
    else { Fail "tu dien khong ap dung trong zip" }
  }

  # --- 6. Uninstall ---------------------------------------------------------
  Say -message "  Go cai dat..." -color "Cyan"
  $env:RIU_PORT = "$Port"
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Sandbox "scripts\uninstall.ps1") *> $null
  Start-Sleep -Seconds 2
  if (Test-Path $startupLnk) { Fail "shortcut Startup van con sau khi go" } else { Pass "da xoa shortcut Startup" }

  $listening = $false
  try { $null = Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2; $listening = $true } catch { }
  if ($listening) { Fail "engine van chay sau khi go" } else { Pass "engine da tat" }
}
finally {
  Remove-Item Env:\RIU_PORT -ErrorAction SilentlyContinue
  if (-not $Keep) { Remove-Item -Recurse -Force $Sandbox -ErrorAction SilentlyContinue }
  else { Say -message "Sandbox giu lai: $Sandbox" -color "Yellow" }
}

$reportPath = Join-Path $PSScriptRoot "..\dist\verify-report.txt"
try {
  $verdict = if ($script:Failures.Count -gt 0) { "THAT BAI" } else { "OK" }
  Set-Content -Path $reportPath -Encoding UTF8 -Value (@("[$verdict] $zipVersion", "") + $script:Report)
} catch { }

if ($script:Failures.Count -gt 0) {
  Say -message "THAT BAI ($($script:Failures.Count)):" -color "Red"
  $script:Failures | ForEach-Object { Say -message "  - $_" }
  Say -message "Bao cao: $reportPath"
  exit 1
}
Say -message "Zip OK: $zipVersion" -color "Green"
Say -message "Bao cao: $reportPath"
exit 0

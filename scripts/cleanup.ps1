#requires -Version 5.1
<#
  Riu Voice Engine — clean up autostart even when the folder is already gone.

  Use this when a user deleted (or moved) the Riu Voice Engine folder without
  running "Go cai dat" first. The Startup shortcut survives and Windows shows a
  script error at every login.

  Run it by pasting into PowerShell, or save as cleanup.ps1 and run it:

    irm https://raw.githubusercontent.com/RiuStudio/riu-voice-engine/main/scripts/cleanup.ps1 | iex

  It only touches OUR entries: the "Riu Voice Engine.lnk" shortcut in the user's
  Startup folder and the "Riu Voice Engine" Start Menu folder. Nothing else is
  removed, and no data of other apps is read.
#>
$ErrorActionPreference = "Continue"

function Remove-OurEntry {
  param([string]$Label, [scriptblock]$Action)
  try {
    $did = & $Action
    if ($did) { Write-Host "  [removed] $Label" -ForegroundColor Green }
    else { Write-Host "  [absent]  $Label" -ForegroundColor DarkGray }
  } catch {
    Write-Host "  [failed]  $Label :: $($_.Exception.Message)" -ForegroundColor Yellow
  }
}

Write-Host "Riu Voice Engine - don dep autostart"
Write-Host ""

# 1. Startup shortcut (what makes Windows complain at login).
$startup = [Environment]::GetFolderPath("Startup")
$shortcut = Join-Path $startup "Riu Voice Engine.lnk"
Remove-OurEntry "Startup shortcut: $shortcut" {
  if (Test-Path -LiteralPath $shortcut) {
    Remove-Item -LiteralPath $shortcut -Force
    return $true
  }
  return $false
}

# 2. Start Menu folder (Mo cai dat / Tat engine shortcuts).
$appFolder = Join-Path ([Environment]::GetFolderPath("Programs")) "Riu Voice Engine"
Remove-OurEntry "Start Menu folder: $appFolder" {
  if (Test-Path -LiteralPath $appFolder) {
    Remove-Item -LiteralPath $appFolder -Recurse -Force
    return $true
  }
  return $false
}

# 3. A stray engine still holding the port (folder may be gone, process is not).
# data\engine.port normally died with the folder, so ask the supervisor process
# itself: its command line always carries "--port N". Fall back to 8001.
$ports = @()
if ($env:RIU_PORT -match '^\d+$') { $ports += [int]$env:RIU_PORT }
if ($env:RIU_DATA_DIR) {
  $portFile = Join-Path $env:RIU_DATA_DIR "engine.port"
  if (Test-Path -LiteralPath $portFile) {
    $raw = (Get-Content -LiteralPath $portFile -Raw).Trim()
    if ($raw -match '^\d+$') { $ports += [int]$raw }
  }
}
foreach ($proc in (Get-Process -Name python, pythonw -ErrorAction SilentlyContinue)) {
  # Reading a command line needs CIM; ignore processes we cannot inspect.
  $cmdLine = (Get-CimInstance Win32_Process -Filter "ProcessId = $($proc.Id)" -ErrorAction SilentlyContinue).CommandLine
  if ($cmdLine -match 'supervise\.py' -and $cmdLine -match '--port[= ](\d{2,5})') {
    $ports += [int]$Matches[1]
  }
}
$ports += 8001
$ports = $ports | Select-Object -Unique

$stopped = 0
foreach ($port in $ports) {
  $listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
  if (-not $listening) { continue }
  Write-Host "  [found]   something is listening on port $port" -ForegroundColor Yellow
  foreach ($procId in ($listening | Select-Object -ExpandProperty OwningProcess -Unique)) {
    $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if (-not $proc) { continue }
    if ($proc.ProcessName -match '^(python|pythonw|wscript)$') {
      Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
      Write-Host "  [stopped] pid $procId ($($proc.ProcessName))" -ForegroundColor Green
      $stopped++
    } else {
      Write-Host "  [skipped] pid $procId ($($proc.ProcessName)) - not ours" -ForegroundColor DarkGray
    }
  }
}
if ($stopped -eq 0) {
  Write-Host "  [absent]  no Riu Voice Engine process running" -ForegroundColor DarkGray
}

# 4. Report anything left behind so the user can decide.
# The engine keeps its state in <folder>\data, so when the folder is gone there
# is normally nothing of ours left. Only mention the old per-user locations in
# case an early build wrote there.
Write-Host ""
$leftover = @()
foreach ($candidate in @(
  (Join-Path $env:LOCALAPPDATA "RiuVoiceEngine"),
  (Join-Path $env:APPDATA "RiuVoiceEngine"),
  (Join-Path $env:LOCALAPPDATA "HuggingFace")   # model cache downloaded by vieneu
)) {
  if ($candidate -and (Test-Path -LiteralPath $candidate)) { $leftover += $candidate }
}
if ($leftover.Count -gt 0) {
  Write-Host "Co the con du lieu (chi xoa neu ban chac):" -ForegroundColor Yellow
  $leftover | ForEach-Object { Write-Host "  $_" }
  Write-Host "  (HuggingFace cache co the dung chung voi app khac - kiem tra truoc khi xoa)"
} else {
  Write-Host "Khong con thu muc nao cua Riu Voice Engine." -ForegroundColor Green
}

Write-Host ""
Write-Host "Xong. Lan dang nhap tiep theo se khong con loi." -ForegroundColor Green

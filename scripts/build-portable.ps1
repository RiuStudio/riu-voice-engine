<#
  Build a portable Riu Voice Engine folder (Windows x64 CPU).

  Output: dist\Riu-Voice-Engine-v<version>-win-x64.zip  (the ONLY published artifact)
  Intermediates live in dist\.build\ and are deleted afterwards, so a stale
  unpacked folder can never be mistaken for a fresh build (that happened once:
  a fixed install.ps1 shipped with an old dist\ folder next to it).

  Pipeline:
    1. lint every .ps1 shipped to users
    2. stage into a freshly deleted directory
    3. stamp VERSION.txt with version + git commit + build time
    4. zip, delete the stage
    5. self-check by reading install.ps1 / requirements.txt back OUT of the zip

  Requires: internet (python-build-standalone) and pip on the build machine.
#>
param(
  [string]$PythonVersion = "3.12",
  [string]$Version = "",
  [switch]$SkipLint
)

$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Dist = Join-Path $Root "dist"
$Work = Join-Path $Dist ".build"
$Stage = Join-Path $Work "Riu-Voice-Engine"
$Cache = Join-Path $Dist ".cache"

if (-not $Version) {
  $VersionFile = Join-Path $Root "VERSION.txt"
  $Version = if (Test-Path $VersionFile) { (Get-Content $VersionFile -TotalCount 1).Trim() } else { "1.0.0" }
}
if (-not $Version) { $Version = "1.0.0" }
$ZipName = "Riu-Voice-Engine-v$Version-win-x64.zip"
$ZipPath = Join-Path $Dist $ZipName

function Get-GitCommit {
  try {
    $out = & git -C $Root rev-parse --short HEAD 2>$null
    if ($LASTEXITCODE -eq 0 -and $out) { return $out.Trim() }
  } catch { }
  return $null
}

Write-Host "== Riu Voice Engine $Version (win-x64) ==" -ForegroundColor Cyan

# 0. Lint: a broken launcher must never reach the zip.
if (-not $SkipLint) {
  Write-Host "Lint PowerShell..."
  & (Join-Path $PSScriptRoot "lint-ps1.ps1") -Path $Root
  if ($LASTEXITCODE -ne 0) { throw "Lint that bai ? khong dong goi." }
}

# 1. Fresh stage. Always delete: copying over an old tree keeps removed files alive.
if (Test-Path $Work) { Remove-Item -Recurse -Force $Work }
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

# 2. Portable Python (python-build-standalone install_only: ships pip + ssl).
New-Item -ItemType Directory -Force -Path $Cache | Out-Null
$Triple = "x86_64-pc-windows-msvc"

Write-Host "Tim ban Python $PythonVersion moi nhat..."
$release = Invoke-RestMethod -Uri "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest" -Headers @{ "User-Agent" = "riu-voice-engine-build" }
$asset = $release.assets | Where-Object { $_.name -like "cpython-$PythonVersion.*-$Triple-install_only_stripped.tar.gz" } | Select-Object -First 1
if (-not $asset) { throw "Khong tim thay asset Python $PythonVersion cho $Triple" }

$RuntimeArchive = Join-Path $Cache $asset.name
if (-not (Test-Path $RuntimeArchive)) {
  Write-Host "Tai $($asset.name) ..."
  Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $RuntimeArchive
}

Write-Host "Giai nen runtime..."
$Extracted = Join-Path $Work "runtime-src"
New-Item -ItemType Directory -Force -Path $Extracted | Out-Null
# The `tar` on PATH is GNU tar from Git for Windows (bsdtar on some images). It
# reads a drive letter in an absolute path as an rsh host ("Cannot connect to
# D: resolve failed"), so keep the archive path local-explicit and never rely on
# PowerShell's argument quoting for backslashes.
$TarArchive = $RuntimeArchive.Replace('\', '/')
$TarDir = $Extracted.Replace('\', '/')
& tar --force-local -xzf $TarArchive -C $TarDir
if ($LASTEXITCODE -ne 0) {
  # --force-local is GNU-only; bsdtar rejects it, so retry without it.
  & tar -xzf $TarArchive -C $TarDir
  if ($LASTEXITCODE -ne 0) { throw "Giai nen runtime that bai (tar exit $LASTEXITCODE)." }
}
Move-Item (Join-Path $Extracted "python") (Join-Path $Stage "runtime")

# 3. Dependencies (CPU, torch-free). Model weights download on first use.
$Py = Join-Path $Stage "runtime\python.exe"
Write-Host "Cai thu vien..."

# pip writes warnings ("dependency resolver does not currently take into account
# all the packages already installed") to stderr. Under $ErrorActionPreference =
# "Stop" PowerShell raises a terminating NativeCommandError for that line even
# though the install succeeded. Lowering the preference just for this call (and
# judging success by exit code) is the fix; `2>&1 | Out-String` alone is not
# enough because the redirect happens before the preference is consulted.
function Invoke-Pip {
  param([string[]]$PipArgs)
  $previous = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try {
    $output = & $Py -m pip @PipArgs 2>&1 | Out-String
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $previous
  }
  if ($code -ne 0) {
    throw "pip $($PipArgs -join ' ') that bai:`n$output"
  }
  return $output
}

Invoke-Pip @("install", "--no-warn-script-location", "--quiet", "--upgrade", "pip") | Out-Null

# vieneu declares gradio (~76 MB) + librosa (~420 MB with numba/llvmlite/scipy/
# scikit-learn/pandas). The engine is headless and never analyses audio:
# app/tests/test_no_gradio.py and test_no_librosa.py prove neither is imported.
# Install vieneu without its dependency tree, then only what the engine uses.
Invoke-Pip @("install", "--no-warn-script-location", "--quiet", "--no-deps", "vieneu>=3.8.5") | Out-Null
$Reqs = Join-Path $Stage ".reqs.txt"
(Get-Content (Join-Path $Root "requirements.txt") | Where-Object { $_ -notmatch '^\s*vieneu' }) |
  Set-Content -Path $Reqs -Encoding ASCII
Invoke-Pip @("install", "--no-warn-script-location", "--quiet", "-r", $Reqs) | Out-Null
Remove-Item -Force $Reqs

# Fail the build here, not on the customer's machine.
Write-Host "Kiem tra thu vien..."
$deps = & $Py -c "import vieneu, fastapi, uvicorn, numpy, soundfile, regex; print('deps OK')" 2>&1
Write-Host "  $deps"
if ($LASTEXITCODE -ne 0) { throw "Thieu thu vien trong runtime dong goi: $deps" }

# Trim: build tooling, caches and packages we proved are unused.
Write-Host "Trim runtime..."
# Same stderr trap as Invoke-Pip: a pip warning on stderr would abort the script.
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
  & $Py -m pip uninstall -y --quiet pip setuptools wheel 2>&1 | Out-Null
  $Site = (& $Py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])" 2>&1 | Out-String).Trim()
} finally {
  $ErrorActionPreference = $prev
}
if (-not (Test-Path $Site)) { throw "Khong tim thay site-packages: $Site" }
foreach ($pkg in @("gradio", "gradio_client", "librosa", "numba", "llvmlite", "scipy", "sklearn", "pandas")) {
  Get-ChildItem -Path $Site -Filter "$pkg*" -Directory -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}
Get-ChildItem -Path $Site -Recurse -Directory -ErrorAction SilentlyContinue |
  Where-Object { $_.Name -in @("tests", "test", "__pycache__") } |
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
$trimmed = & $Py -c "import vieneu, fastapi, uvicorn, numpy, soundfile, regex; print('deps OK sau trim')" 2>&1
Write-Host "  $trimmed"
if ($LASTEXITCODE -ne 0) { throw "Trim lam hong runtime: $trimmed" }

# 4. App files (scripts/ minus build-only tooling).
Write-Host "Sao chep ma nguon..."
foreach ($item in @("app", "scripts", "data", "moistdata")) {
  if (Test-Path (Join-Path $Root $item)) {
    Copy-Item -Recurse -Force (Join-Path $Root $item) (Join-Path $Stage $item)
  }
}
foreach ($item in @("Riu Voice Engine.bat", "Riu Voice Engine.command", "cleanup.bat", "README.txt", "requirements.txt",
                    "setup.sh", "THIRD-PARTY-NOTICES.txt")) {
  if (-not (Test-Path (Join-Path $Root $item))) { throw "Thieu $item trong source." }
  Copy-Item -Force (Join-Path $Root $item) (Join-Path $Stage $item)
}

# Apache-2.0 (vieneu) requires shipping the license text with the distribution.
$LicenseDir = Join-Path $Root "LICENSES"
if (-not (Test-Path (Join-Path $LicenseDir "Apache-2.0.txt"))) {
  throw "Thieu LICENSES/Apache-2.0.txt (yeu cau cua Apache-2.0)."
}
Copy-Item -Recurse -Force $LicenseDir (Join-Path $Stage "LICENSES")

# Build-only scripts stay out of the shipped folder.
foreach ($name in @("build-portable.ps1", "build-portable.sh", "lint-ps1.ps1", "verify-portable.ps1")) {
  $p = Join-Path $Stage "scripts\$name"
  if (Test-Path $p) { Remove-Item -Force $p }
}
# Scratch helpers (".tmp-*") must never ship.
Get-ChildItem -Path (Join-Path $Stage "scripts") -Filter ".tmp-*" -ErrorAction SilentlyContinue |
  Remove-Item -Force -ErrorAction SilentlyContinue

# No caches, no per-machine state, no leftover runtime scripts.
Get-ChildItem -Recurse -Directory -Filter "__pycache__" $Stage | Remove-Item -Recurse -Force
$ShippedData = Join-Path $Stage "data"
foreach ($pattern in @("logs", "*.pid", "engine.port", "settings.json", "dictionary.json")) {
  Get-ChildItem -Path $ShippedData -Filter $pattern -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}

# The launcher template is regenerated by install.ps1 at install time.
$Vbs = Join-Path $ShippedData "start-engine.vbs"
if (-not (Test-Path $Vbs)) { throw "Thieu data\start-engine.vbs trong stage." }

# Engine code + stdlib-only scripts must import with the staged runtime and
# nothing else (this is what catches a dependency missing from requirements.txt).
Write-Host "Kiem tra engine import..."
$probe = & $Py -c "import sys; sys.path.insert(0, r'$Stage'); import app.api, scripts.supervise; print('engine imports OK')" 2>&1
Write-Host "  $probe"
if ($LASTEXITCODE -ne 0) { throw "Engine khong import duoc: $probe" }

# 5. Version stamp: version + commit + build time, readable from inside the app.
$commit = Get-GitCommit
$built = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$stamp = @($Version)
if ($commit) { $stamp += "commit: $commit" } else { $stamp += "commit: (unknown)" }
$stamp += "built:  $built"
# UTF8 without BOM: Set-Content -Encoding UTF8 writes a BOM on Windows PowerShell
# 5.1, which would leak into the version string ("\ufeff1.0.0").
[System.IO.File]::WriteAllText((Join-Path $Stage "VERSION.txt"), ($stamp -join "`r`n") + "`r`n",
  (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Stamp: $Version / $commit / $built"

# 6. Zip, then remove the stage so only the zip remains.
New-Item -ItemType Directory -Force -Path $Dist | Out-Null
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Write-Host "Dong goi $ZipName ..."
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ZipPath -CompressionLevel Optimal
Remove-Item -Recurse -Force $Work

# 7. Self-check: read the shipped files back OUT of the zip.
# Note: Compress-Archive on Windows PowerShell 5.1 stores entry names with
# backslashes ("scripts\install.ps1"), so lookups must normalise separators.
Write-Host "Kiem tra zip..."
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
function Get-ZipEntry([object]$archive, [string]$name) {
  return $archive.Entries | Where-Object { $_.FullName.Replace('\', '/') -eq $name } | Select-Object -First 1
}
function Read-ZipEntry([object]$entry) {
  $reader = New-Object System.IO.StreamReader($entry.Open(), [System.Text.Encoding]::UTF8)
  try { return $reader.ReadToEnd() } finally { $reader.Dispose() }
}
try {
  $installEntry = Get-ZipEntry $archive "scripts/install.ps1"
  if (-not $installEntry) { throw "Zip thieu scripts/install.ps1" }
  $installText = Read-ZipEntry $installEntry
  if ($installText -match '-[A-Za-z]+\s+""""\s*\+') {
    throw "install.ps1 trong zip con mau loi -ArgumentList ... + (build cu?)"
  }
  if ($installText -notmatch 'VbsArgument') {
    throw "install.ps1 trong zip khong phai ban da sua (thieu VbsArgument)"
  }

  $reqEntry = Get-ZipEntry $archive "requirements.txt"
  if (-not $reqEntry) { throw "Zip thieu requirements.txt" }
  $reqText = Read-ZipEntry $reqEntry
  if ($reqText -notmatch '(?m)^\s*regex') { throw "requirements.txt trong zip thieu regex" }

  $versionEntry = Get-ZipEntry $archive "VERSION.txt"
  if (-not $versionEntry) { throw "Zip thieu VERSION.txt" }
  $versionText = Read-ZipEntry $versionEntry
  if ($versionText -notmatch [regex]::Escape($Version)) { throw "VERSION.txt trong zip sai version" }
  if ($commit -and $versionText -notmatch [regex]::Escape($commit)) { throw "VERSION.txt trong zip sai commit" }

  foreach ($required in @("app/api.py", "scripts/supervise.py", "scripts/stop.sh", "scripts/stop.ps1",
                          "scripts/cleanup.ps1", "scripts/cleanup.sh", "scripts/uninstall.ps1",
                          "cleanup.bat", "moistdata/Don autostart.bat", "moistdata/Don autostart.command",
                          "runtime/python.exe", "data/start-engine.vbs", "setup.sh",
                          "THIRD-PARTY-NOTICES.txt", "LICENSES/Apache-2.0.txt")) {
    if (-not (Get-ZipEntry $archive $required)) { throw "Zip thieu $required" }
  }
} finally {
  $archive.Dispose()
}

$sizeMb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
Write-Host ""
Write-Host "Xong: $ZipPath ($sizeMb MB)" -ForegroundColor Green
Write-Host "Ban nay: $Version / $commit / $built"
Write-Host "dist\ chi con:" -NoNewline
Get-ChildItem $Dist | ForEach-Object { Write-Host " $($_.Name)" -NoNewline }
Write-Host ""

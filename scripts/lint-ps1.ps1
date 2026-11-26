<#
  Lint the PowerShell scripts shipped to users.

  Catches mistakes that only explode at run time on a customer machine — the
  failure that shipped once was:

      Start-Process -FilePath "wscript.exe" -ArgumentList """" + $Vbs + """"

  which PowerShell parses as several positional parameters:

      "A positional parameter cannot be found that accepts argument '+'."

  Exit code 0 = clean, 1 = findings (printed as `file:line: rule: text`).
#>
param(
  [string]$Path = (Join-Path $PSScriptRoot "..")
)

$ErrorActionPreference = "Stop"

# rule -> regex. Keep these specific: a lint that cries wolf gets ignored.
$Rules = [ordered]@{
  # String concatenation inside a parameter value, e.g. -ArgumentList """" + $Vbs
  "concat-in-param"      = '-[A-Za-z]+\s+("[^"]*"\s*\+|\$\w+\s*\+\s*")'
  # Quoted empty string followed by concatenation (the exact shipped bug).
  "empty-quote-concat"   = '-[A-Za-z]+\s+""""\s*\+'
  # $env: inside a generated script body without escaping is usually a mistake.
  "unquoted-env-in-copy" = 'Copy-Item[^\r\n]*\$env:[A-Za-z_]+[^\r\n]*"[^"\r\n]*\$env:'
}

$findings = New-Object System.Collections.Generic.List[string]

$files = Get-ChildItem -Path $Path -Recurse -File -Filter *.ps1 |
  Where-Object { $_.FullName -notmatch '\\dist\\' -and $_.FullName -notmatch '\\node_modules\\' }

foreach ($file in $files) {
  $raw = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8
  # Strip block comments and line comments while keeping line numbers stable,
  # so this script's own documentation (which shows the bad pattern) is ignored.
  $stripped = [regex]::Replace($raw, '(?s)<#.*?#>', { param($m) ($m.Value -replace '[^\r\n]', ' ') })
  $lineNumber = 0
  foreach ($line in ($stripped -split "\r?\n")) {
    $lineNumber++
    # Skip comments: they legitimately show the bad pattern (this file, install.ps1).
    $code = ($line -replace '#.*$', '')
    if (-not $code.Trim()) { continue }
    foreach ($rule in $Rules.Keys) {
      if ($code -match $Rules[$rule]) {
        $rel = $file.FullName.Substring((Resolve-Path $Path).Path.Length).TrimStart('\')
        $findings.Add("${rel}:${lineNumber}: ${rule}: $($line.Trim())")
      }
    }
  }
}

if ($findings.Count -gt 0) {
  Write-Host "LOI PowerShell ($($findings.Count) dong):" -ForegroundColor Red
  $findings | ForEach-Object { Write-Host "  $_" }
  Write-Host ""
  Write-Host "Goi y: tinh ra bien truoc roi truyen bien, vi du:" -ForegroundColor Yellow
  Write-Host '  $VbsArgument = ''"'' + $Vbs + ''"'''
  Write-Host '  Start-Process -FilePath "wscript.exe" -ArgumentList $VbsArgument'
  exit 1
}

Write-Host "Lint PowerShell OK ($($files.Count) file)." -ForegroundColor Green
exit 0

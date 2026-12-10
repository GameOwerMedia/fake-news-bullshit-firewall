# FNBF one-line installer for Windows (PowerShell 5.1 or 7). Detects the AI agents on this machine and wires FNBF into them.
#   irm https://raw.githubusercontent.com/GameOwerMedia/fake-news-bullshit-firewall/main/install.ps1 | iex
#   .\install.ps1 --agents claude,cursor --project .      (from a clone; options go to fnbf_install.py, --dry-run changes nothing)
# This script never calls `exit`, so it is safe to run with "irm | iex" in your own session.
# With "irm | iex" set options first:  $env:FNBF_INSTALL_ARGS = "--agents all"
$ErrorActionPreference = 'Stop'
$RepoUrl   = if ($env:FNBF_REPO_URL) { $env:FNBF_REPO_URL } else { 'https://github.com/GameOwerMedia/fake-news-bullshit-firewall' }
$Installer = 'skills/fake-news-bullshit-firewall/scripts/fnbf_install.py'

function Find-Python {
  $candidates = @(@('py', '-3'), @('python'), @('python3'))
  foreach ($c in $candidates) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @($c | Select-Object -Skip 1)
    & $c[0] @rest -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>$null
    if ($LASTEXITCODE -eq 0) { return ,$c }
  }
  return $null
}

$py = Find-Python
if (-not $py) { throw 'FNBF needs Python 3.11 or newer (py, python or python3 not found or too old).' }

$selfDir = if ($PSScriptRoot) { $PSScriptRoot } else { $null }
if ($selfDir -and (Test-Path (Join-Path $selfDir $Installer))) {
  $src = $selfDir
} else {
  $root = if ($env:FNBF_HOME) { $env:FNBF_HOME } else { Join-Path $HOME '.fnbf' }
  $src = Join-Path $root 'src'
  New-Item -ItemType Directory -Force $root | Out-Null
  if (Get-Command git -ErrorAction SilentlyContinue) {
    if (Test-Path (Join-Path $src '.git')) { git -C $src pull --ff-only --quiet }
    else { if (Test-Path $src) { Remove-Item -Recurse -Force $src }; git clone --depth 1 --quiet $RepoUrl $src }
  } else {
    $zip = Join-Path $root 'fnbf-main.zip'; $tmp = Join-Path $root 'unzip'
    Invoke-WebRequest -UseBasicParsing "$RepoUrl/archive/refs/heads/main.zip" -OutFile $zip
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    Expand-Archive $zip -DestinationPath $tmp -Force
    if (Test-Path $src) { Remove-Item -Recurse -Force $src }
    Move-Item (Get-ChildItem $tmp | Select-Object -First 1).FullName $src
    Remove-Item -Recurse -Force $tmp, $zip
  }
}

$extra = @()
if ($env:FNBF_INSTALL_ARGS) { $extra += $env:FNBF_INSTALL_ARGS -split '\s+' | Where-Object { $_ } }
$extra += $args
$pyRest = @($py | Select-Object -Skip 1)
& $py[0] @pyRest (Join-Path $src $Installer) @extra
$code = $LASTEXITCODE
# No `exit` here: with `irm | iex` it would close the user's own shell. Report failure as an error instead.
if ($code -ne 0) { throw "The FNBF installer failed (exit code $code)." }

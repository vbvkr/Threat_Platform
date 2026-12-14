<#
.SYNOPSIS
  Prepare ThreatPlatform on this computer. Safe to run again: finished steps are skipped or repeated without loss.

.DESCRIPTION
  Creates the Python environment, installs both dependency sets, creates the local PostgreSQL cluster on the first run,
  updates the database and builds the web interface. Needs Python 3.11, Node.js 20.9 or newer and the PostgreSQL binaries.
  It needs no administrator rights and changes nothing outside this folder.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#>
param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'

function Invoke-Step([string]$Title, [scriptblock]$Action) {
    Write-Host "== $Title" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "$Title failed with code $LASTEXITCODE." }
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js was not found. Install version 20.9 or newer from https://nodejs.org.' }
if ([version]((node --version).TrimStart('v')) -lt [version]'20.9') { throw "Node.js 20.9 or newer is needed. Found $(node --version)." }

if (-not (Test-Path $Python)) {
    Invoke-Step 'Creating the Python environment' {
        if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'The Python launcher was not found. Install Python 3.11 from https://www.python.org.' }
        py -3.11 -m venv (Join-Path $Root '.venv')
    }
}
Invoke-Step 'Installing Python packages' { & $Python -m pip install --disable-pip-version-check -q -r (Join-Path $Root 'requirements.txt') }

$hasCluster = Test-Path (Join-Path $Root 'storage\postgres\data\PG_VERSION')
$hasSettings = Test-Path (Join-Path $Root '.env')
if (-not $hasSettings -and -not $hasCluster) { Invoke-Step 'Creating the database cluster and .env' { & (Join-Path $PSScriptRoot 'db.ps1') init } }
elseif (-not $hasSettings) { throw 'A database cluster exists, but .env with its password is missing. Restore .env from your backup.' }
Invoke-Step 'Starting PostgreSQL' { if ($hasCluster -or -not $hasSettings) { & (Join-Path $PSScriptRoot 'db.ps1') start } else { Write-Host 'Using the server from .env.' } }
Invoke-Step 'Updating the database' { & (Join-Path $PSScriptRoot 'migrate.ps1') -NoBackup:(-not $hasCluster) }

Push-Location (Join-Path $Root 'frontend')
try {
    if (-not (Test-Path 'node_modules')) { Invoke-Step 'Installing web packages' { npm ci --no-audit --no-fund } }
    if (-not $SkipBuild) { Invoke-Step 'Building the web interface' { npm run build } }
} finally { Pop-Location }

$models = @(Get-ChildItem (Join-Path $Root 'storage\models') -Recurse -Filter '*.joblib' -ErrorAction SilentlyContinue).Count
if ($models) { Write-Host "$models model files found." }
else { Write-Warning 'No model files found in storage\models. Copy storage and the database from a prepared computer, or train models. See docs\INSTALLATION.md.' }
Write-Host 'Ready. Start with: powershell -ExecutionPolicy Bypass -File scripts\start.ps1' -ForegroundColor Green

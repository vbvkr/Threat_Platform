<#
.SYNOPSIS
  Bring the database to the schema of this version. Makes a backup first when something will change.
#>
param([switch]$NoBackup)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
Push-Location (Join-Path $Root 'backend')
try {
    # Alembic writes its progress to stderr, which Windows PowerShell would report as an error.
    $ErrorActionPreference = 'Continue'
    $current = ((& $Python -m alembic current 2>$null) | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'The database does not answer. Start it with scripts\db.ps1 start.' }
    if ($current -match '\(head\)') { Write-Host "The database is up to date: $current"; exit 0 }
    if (-not $NoBackup -and $current) { & (Join-Path $PSScriptRoot 'db.ps1') backup }
    & $Python -m alembic upgrade head 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'The migration failed. Run it by hand in backend to see why: ..\.venv\Scripts\python.exe -m alembic upgrade head' }
    Write-Host 'The database was updated.'
} finally { Pop-Location }

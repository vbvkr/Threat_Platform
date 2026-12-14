<#
.SYNOPSIS
  Stop what scripts\start.ps1 started. Stored data stays. PostgreSQL keeps running unless -Database is given.
#>
param([switch]$Database, [switch]$Force)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Run = Join-Path $Root 'storage\run'

if (-not $Force) {
    $busy = 0
    try { $busy = (Invoke-RestMethod -TimeoutSec 5 -Uri 'http://127.0.0.1:8000/api/v1/jobs?status=running&page_size=1').total } catch { }
    if ($busy) { Write-Warning "A background job is running, for example a training run. It would be ended. Stop anyway with -Force."; exit 1 }
}
foreach ($name in 'frontend', 'backend') {
    $file = Join-Path $Run "$name.pid"
    if (-not (Test-Path $file)) { Write-Host "The $name was not started by start.ps1."; continue }
    $id, $started = (Get-Content $file -TotalCount 1).Split(' ')
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p -and $p.StartTime.ToFileTimeUtc() -eq [long]$started) {
        & taskkill.exe /PID $id /T /F | Out-Null
        Write-Host "The $name was stopped."
    } else { Write-Host "The $name was not running." }
    Remove-Item $file
}
if ($Database) { & (Join-Path $PSScriptRoot 'db.ps1') stop }

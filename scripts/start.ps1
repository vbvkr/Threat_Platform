<#
.SYNOPSIS
  Start ThreatPlatform: PostgreSQL, the API on 127.0.0.1:8000 and the web interface on 127.0.0.1:3000.

.DESCRIPTION
  Both servers run in the background and listen only on this computer. Their output goes to storage\logs.
  Stop them with scripts\stop.ps1.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\start.ps1
  powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Service backend
#>
param([ValidateSet('all', 'backend', 'frontend')][string]$Service = 'all', [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Run = Join-Path $Root 'storage\run'
$Logs = Join-Path $Root 'storage\logs'
New-Item -ItemType Directory -Force -Path $Run, $Logs | Out-Null

function Test-Url([string]$Url) {
    try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri $Url).StatusCode -eq 200 } catch { return $false }
}
function Start-Service([string]$Name, [int]$Port, [string]$Url, [string]$File, [string]$Arguments, [string]$Folder) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        if (Test-Url $Url) { Write-Host "The $Name already runs on port $Port."; return }
        throw "Port $Port is used by another program. Close it and start again."
    }
    $p = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Folder -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $Logs "$Name.out.log") -RedirectStandardError (Join-Path $Logs "$Name.err.log")
    # The start time goes with the id, so that stop.ps1 never ends another program that got the same id later.
    "$($p.Id) $($p.StartTime.ToFileTimeUtc())" | Out-File -Encoding ascii (Join-Path $Run "$Name.pid")
    for ($i = 0; $i -lt 90; $i++) {
        if ($p.HasExited) { throw "The $Name stopped while starting. See storage\logs\$Name.err.log." }
        if (Test-Url $Url) { Write-Host "The $Name is ready: $Url"; return }
        Start-Sleep -Seconds 1
    }
    throw "The $Name did not answer within 90 seconds. See storage\logs\$Name.err.log."
}

if ($Service -ne 'frontend') {
    if (Test-Path (Join-Path $Root 'storage\postgres\data\PG_VERSION')) { & (Join-Path $PSScriptRoot 'db.ps1') start }
    & (Join-Path $PSScriptRoot 'migrate.ps1')
    Start-Service 'backend' 8000 'http://127.0.0.1:8000/api/v1/ml/deployments' (Join-Path $Root '.venv\Scripts\python.exe') '-m uvicorn main:app --host 127.0.0.1 --port 8000' (Join-Path $Root 'backend')
}
if ($Service -ne 'backend') {
    $Web = Join-Path $Root 'frontend'
    if (-not (Test-Path (Join-Path $Web '.next\BUILD_ID'))) { throw 'The web interface is not built. Run scripts\setup.ps1 first.' }
    Start-Service 'frontend' 3000 'http://127.0.0.1:3000' (Get-Command node).Source 'node_modules\next\dist\bin\next start -H 127.0.0.1 -p 3000' $Web
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:3000' }
}

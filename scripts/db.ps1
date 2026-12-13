<#
.SYNOPSIS
  Manage the project-local PostgreSQL cluster used by ThreatPlatform.

.DESCRIPTION
  Runs a private cluster in storage\postgres using the PostgreSQL binaries already
  installed on this computer. It needs no administrator rights, listens only on
  127.0.0.1 and is independent of any installed PostgreSQL Windows service.

.EXAMPLE
  .\scripts\db.ps1 init     # first time only: cluster, role, database and .env
  .\scripts\db.ps1 start
  .\scripts\db.ps1 status
  .\scripts\db.ps1 backup   # pg_dump into storage\backups
  .\scripts\db.ps1 stop
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('init', 'start', 'stop', 'status', 'backup')][string]$Action,
    [int]$Port = 5433
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Cluster = Join-Path $Root 'storage\postgres'
$Data = Join-Path $Cluster 'data'
$Log = Join-Path $Cluster 'server.log'
$EnvFile = Join-Path $Root '.env'
$Role = 'threatplatform'
$Database = 'threatplatform'

function Find-PgBin {
    if ($env:PG_BIN) { return $env:PG_BIN }
    $found = Get-ChildItem 'C:\Program Files\PostgreSQL' -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Path (Join-Path $_.FullName 'bin\initdb.exe') } |
        Sort-Object { [double]$_.Name } -Descending | Select-Object -First 1
    if (-not $found) { throw 'PostgreSQL binaries not found. Install PostgreSQL or set PG_BIN.' }
    return Join-Path $found.FullName 'bin'
}
function New-Password {
    $bytes = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes); $rng.Dispose()
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}
function Test-Running {
    & "$Bin\pg_ctl.exe" status -D "$Data" | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function Start-Cluster {
    if (Test-Running) { Write-Output 'PostgreSQL is already running.'; return }
    # Start-Process keeps the server from inheriting (and holding open) this console's handles.
    $p = Start-Process -FilePath "$Bin\pg_ctl.exe" -WindowStyle Hidden -PassThru -Wait:$false `
        -ArgumentList @('start', '-D', "`"$Data`"", '-l', "`"$Log`"", '-w', '-t', '60')
    if (-not $p.WaitForExit(70000)) { throw 'PostgreSQL start timed out.' }
    if (-not (Test-Running)) { throw "PostgreSQL did not start. See $Log" }
    Write-Output 'PostgreSQL started.'
}

$Bin = Find-PgBin

switch ($Action) {
    'init' {
        if (Test-Path (Join-Path $Data 'PG_VERSION')) { throw "Cluster already exists at $Data. Nothing changed." }
        if (Test-Path $EnvFile) { throw '.env already exists. Move it aside before initialising a new cluster.' }
        New-Item -ItemType Directory -Force -Path $Cluster | Out-Null
        $superPassword = New-Password
        $appPassword = New-Password
        $pwFile = Join-Path $Cluster 'superuser_password.txt'
        [IO.File]::WriteAllText($pwFile, $superPassword)
        & "$Bin\initdb.exe" -D "$Data" -U postgres --pwfile="$pwFile" -A scram-sha-256 -E UTF8 --locale=C | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'initdb failed.' }
        $conf = @"

# --- ThreatPlatform local settings (16 GB RAM laptop, single developer) ---
listen_addresses = '127.0.0.1'
port = $Port
max_connections = 40
shared_buffers = 256MB
work_mem = 16MB
maintenance_work_mem = 128MB
effective_cache_size = 2GB
timezone = 'UTC'
log_timezone = 'UTC'
"@
        [IO.File]::AppendAllText((Join-Path $Data 'postgresql.conf'), $conf)
        Start-Cluster
        $env:PGPASSWORD = $superPassword
        # CREATEDB lets the automated tests create and drop their own isolated databases.
        "CREATE ROLE $Role LOGIN CREATEDB PASSWORD '$appPassword';`nCREATE DATABASE $Database OWNER $Role;" |
            & "$Bin\psql.exe" -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $Port -U postgres -d postgres
        $code = $LASTEXITCODE
        $env:PGPASSWORD = $null
        if ($code -ne 0) { throw 'Role or database creation failed.' }
        $template = [IO.File]::ReadAllText((Join-Path $Root '.env.example'))
        $url = "postgresql+psycopg://${Role}:${appPassword}@127.0.0.1:$Port/$Database"
        $template = $template -replace '(?m)^TP_DATABASE_URL=.*$', "TP_DATABASE_URL=$url"
        [IO.File]::WriteAllText($EnvFile, $template)
        Write-Output "Initialised $Database on 127.0.0.1:$Port. Connection settings were written to .env."
    }
    'start' { Start-Cluster }
    'stop' {
        if (-not (Test-Running)) { Write-Output 'PostgreSQL is not running.'; break }
        & "$Bin\pg_ctl.exe" stop -D "$Data" -m fast -w
    }
    'status' { if (Test-Running) { Write-Output 'running' } else { Write-Output 'stopped' } }
    'backup' {
        $line = Get-Content $EnvFile | Where-Object { $_ -match '^TP_DATABASE_URL=' } | Select-Object -First 1
        $url = ($line -replace '^TP_DATABASE_URL=', '') -replace '^postgresql\+psycopg:', 'postgresql:'
        $dir = Join-Path $Root 'storage\backups'
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $file = Join-Path $dir ("threatplatform-{0}.dump" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
        & "$Bin\pg_dump.exe" --format=custom --file="$file" --dbname="$url"
        if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed.' }
        Write-Output "Backup written to $file"
    }
}

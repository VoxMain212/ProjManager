param([int]$Port = 8000, [string]$Listen = '0.0.0.0')
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$DataDir = if ($env:PROJMANAGER_DATA_DIR) { $env:PROJMANAGER_DATA_DIR } else { Join-Path $ProjectRoot 'data' }
if (-not (Test-Path (Join-Path $DataDir 'config.json')) -and -not $env:PROJMANAGER_SECRET_KEY) { throw 'Сначала выполните scripts\setup.ps1 и настройте приложение.' }
& '.\.venv\Scripts\python.exe' -m waitress --listen="$($Listen):$($Port)" config.wsgi:application
exit $LASTEXITCODE

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw "Python виртуального окружения не найден: $Python" }
Set-Location $ProjectRoot
& $Python manage.py backup_data --keep 3
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

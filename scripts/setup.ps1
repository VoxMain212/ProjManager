param([Parameter(Mandatory=$true)][string]$Hosts)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
if (-not (Test-Path '.venv\Scripts\python.exe')) { py -3 -m venv .venv; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
& $Python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python scripts/configure.py --hosts $Hosts
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python manage.py collectstatic --noinput
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'Создайте администратора: .\.venv\Scripts\python.exe manage.py createsuperuser'
Write-Host 'Запуск: .\scripts\start.ps1'

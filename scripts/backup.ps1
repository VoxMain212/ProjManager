param([ValidateRange(1, 2147483647)][int]$Keep = 3)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "Python виртуального окружения не найден: $Python" }
Set-Location -LiteralPath $ProjectRoot
$DataDir = if ($env:PROJMANAGER_DATA_DIR) { $env:PROJMANAGER_DATA_DIR } else { Join-Path $ProjectRoot 'data' }
if (-not (Test-Path -LiteralPath (Join-Path $DataDir 'db.sqlite3') -PathType Leaf)) {
    throw "Не найдена база данных. Проверьте каталог: $DataDir"
}
& $Python manage.py backup_data --keep $Keep
exit $LASTEXITCODE

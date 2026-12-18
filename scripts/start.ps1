param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [ValidateNotNullOrEmpty()][string]$Listen = '0.0.0.0',
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "Сначала выполните scripts\setup.ps1. Не найден: $Python" }
$ServerArgs = @((Join-Path $PSScriptRoot 'serve.py'), '--listen', $Listen, '--port', $Port)
if ($CheckOnly) { $ServerArgs += '--check' }
& $Python @ServerArgs
exit $LASTEXITCODE

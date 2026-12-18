param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [ValidatePattern('^[a-zA-Z0-9._:\[\]*-]+$')][string]$Listen = '0.0.0.0'
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Start = Join-Path $PSScriptRoot 'start.ps1'
$TaskName = 'ProjManager-Start'
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { throw "Задание $TaskName уже существует и не было изменено." }
$Arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Start`" -Listen `"$Listen`" -Port $Port"
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $ProjectRoot -Argument $Arguments
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
# Веб-сервер не должен останавливаться по стандартному лимиту 72 часа.
$Settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description 'Запуск ProjManager при входе пользователя Windows' | Out-Null
Write-Host "Задание $TaskName создано. Программа запустится при входе текущего пользователя Windows."

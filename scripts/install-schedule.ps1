param(
    [string]$Time = '02:00',
    [ValidateRange(1, 2147483647)][int]$Keep = 3
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Backup = Join-Path $PSScriptRoot 'backup.ps1'
$TaskName = 'ProjManager-Backup'
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { throw "Задание $TaskName уже существует и не было изменено." }
$Arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Backup`" -Keep $Keep"
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $ProjectRoot -Argument $Arguments
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description 'Ежедневное резервное копирование ProjManager' | Out-Null
Write-Host "Задание $TaskName создано. Проверьте запуск от нужной учётной записи в планировщике Windows."

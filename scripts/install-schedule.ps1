param([string]$Time = '02:00')
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Backup = Join-Path $ProjectRoot 'scripts\backup.ps1'
$TaskName = 'ProjManager-Backup'
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { throw "Задание $TaskName уже существует и не было изменено." }
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Backup`""
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Description 'Ежедневное резервное копирование ProjManager' | Out-Null
Write-Host "Задание $TaskName создано. Проверьте запуск от нужной учётной записи в планировщике Windows."

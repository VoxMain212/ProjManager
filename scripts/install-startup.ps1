$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Start = Join-Path $ProjectRoot 'scripts\start.ps1'
$TaskName = 'ProjManager-Start'
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { throw "Задание $TaskName уже существует и не было изменено." }
$Action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Start`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Description 'Запуск ProjManager при входе пользователя Windows' | Out-Null
Write-Host "Задание $TaskName создано. Программа запустится при входе текущего пользователя Windows."

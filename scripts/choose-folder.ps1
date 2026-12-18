# Run locally on the employee's PC, under their own Windows account.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$picker = New-Object System.Windows.Forms.FolderBrowserDialog
$picker.Description = 'Выберите сетевую папку проекта. Полный путь будет скопирован в буфер обмена.'
$picker.ShowNewFolderButton = $false
try {
    if ($picker.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { return }
    $path = $picker.SelectedPath
    if ($path -match '^[A-Za-z]:\\') {
        $letter = $path.Substring(0, 1)
        $drive = Get-PSDrive -Name $letter -PSProvider FileSystem
        if ($drive.DisplayRoot -notlike '\\*') {
            throw 'Выбран локальный диск. Откройте нужную общую папку через «Сеть» или подключённый сетевой диск.'
        }
        $path = $drive.DisplayRoot.TrimEnd('\') + $path.Substring(2)
    }
    if ($path -notmatch '^\\\\[^\\]+\\[^\\]+') {
        throw 'Выберите общую папку, а не компьютер или локальный диск.'
    }
    Set-Clipboard -Value $path
    Write-Host "Скопировано в буфер. Вставьте в ProjManager: $path"
}
finally {
    $picker.Dispose()
}

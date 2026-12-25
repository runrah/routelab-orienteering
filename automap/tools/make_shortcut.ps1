param([string]$Venv, [string]$Program)
# Desktop shortcut "AutOmap" that starts the window without a console.
$Program = $Program.TrimEnd('\')
$desktop = [Environment]::GetFolderPath('Desktop')
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path $desktop 'AutOmap.lnk'))
$lnk.TargetPath = Join-Path $Venv 'Scripts\pythonw.exe'
$lnk.Arguments = '-m automap.gui'
$lnk.WorkingDirectory = $Program
$ico = Join-Path $Program 'automap\data\logo.ico'
if (Test-Path $ico) { $lnk.IconLocation = $ico }
$lnk.Description = 'AutOmap - orienteering map generator'
$lnk.Save()

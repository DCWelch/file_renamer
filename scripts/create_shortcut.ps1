param(
    [Parameter(Mandatory = $true)]
    [string]$ExecutablePath
)

$ErrorActionPreference = 'Stop'
$targetPath = (Resolve-Path -LiteralPath $ExecutablePath).Path
if (-not (Test-Path -LiteralPath $targetPath -PathType Leaf)) {
    throw "Executable not found: $targetPath"
}
$desktopPath = [Environment]::GetFolderPath('DesktopDirectory')
if (-not $desktopPath) { throw 'Could not locate your Desktop folder.' }
$shortcutPath = Join-Path $desktopPath 'File Renamer.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $targetPath
$shortcut.WorkingDirectory = Split-Path -Parent $targetPath
$shortcut.IconLocation = "$targetPath,0"
$shortcut.Description = 'Rename photos and videos by date'
$shortcut.Save()
Write-Output "Desktop shortcut created: $shortcutPath"

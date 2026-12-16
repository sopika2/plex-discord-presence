# Points the Start-menu "Plex" entry at the Discord-status launcher in this
# folder, so opening Plex from search also starts the presence.
# setup.bat runs this for you (it asks for admin rights when the shortcut is
# shared by all users). Run with -Restore to put the original shortcut back.
param([switch]$Restore)

$candidates = @(
    "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Plex\Plex.lnk",
    "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Plex.lnk",
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Plex\Plex.lnk",
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Plex.lnk"
)
$lnk      = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$backup   = Join-Path $PSScriptRoot 'Plex (original).lnk'
$launcher = Join-Path $PSScriptRoot 'Plex with Discord status.vbs'

if (-not $lnk) { Write-Host 'No Plex Start-menu shortcut found - is the Plex desktop app installed?'; exit 1 }

if ($Restore) {
    Copy-Item $backup $lnk -Force
    Write-Host 'Original Plex shortcut restored.'
    return
}

$shell = New-Object -ComObject WScript.Shell
if (-not (Test-Path $backup)) { Copy-Item $lnk $backup }
$plexExe = $shell.CreateShortcut($backup).TargetPath

$s = $shell.CreateShortcut($lnk)
$s.TargetPath       = "$env:WINDIR\System32\wscript.exe"
$s.Arguments        = "`"$launcher`""
$s.WorkingDirectory = Split-Path $plexExe
$s.IconLocation     = "$plexExe,0"
$s.Save()
Write-Host 'Done. Opening Plex from the Start menu or search now also starts the Discord status.'

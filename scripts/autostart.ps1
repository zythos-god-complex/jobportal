# Creates or removes the Startup-folder shortcut that starts the job portal at login (no admin rights needed).
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File autostart.ps1 -Action on|off -Root "C:\path\to\jobportal"
param(
    [Parameter(Mandatory = $true)][ValidateSet('on', 'off')][string]$Action,
    [Parameter(Mandatory = $true)][string]$Root
)
$ErrorActionPreference = 'Stop'
$startup = [Environment]::GetFolderPath('Startup')
$link = Join-Path $startup 'JobPortal.lnk'

if ($Action -eq 'off') {
    if (Test-Path -LiteralPath $link) {
        Remove-Item -LiteralPath $link -Force
        Write-Host "Removed the start-at-login shortcut."
    } else {
        Write-Host "There was no start-at-login shortcut."
    }
    exit 0
}

$vbs = Join-Path $Root 'start_hidden.vbs'
if (-not (Test-Path -LiteralPath $vbs)) { throw "Not found: $vbs" }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = Join-Path $env:WINDIR 'System32\wscript.exe'
# --no-browser: at login the app starts quietly; the dashboard is opened from a bookmark or start.bat.
$shortcut.Arguments = '//nologo "' + $vbs + '" --no-browser'
$shortcut.WorkingDirectory = $Root
$shortcut.WindowStyle = 7
$shortcut.Description = 'Job portal (starts hidden at login)'
$shortcut.Save()
Write-Host "Created: $link"

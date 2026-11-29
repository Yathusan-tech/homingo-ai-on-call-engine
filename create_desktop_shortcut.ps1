<#
.SYNOPSIS
    Creates or updates the "Homingo — AI On-Call Engineer" shortcut on the current user's Desktop.

.DESCRIPTION
    Safe and idempotent to run multiple times. Never modifies or overwrites unrelated Desktop shortcuts.
    Run via:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path $PSScriptRoot).Path
$LauncherBat = Join-Path $ProjectRoot "run_homingo.bat"

if (-not (Test-Path $LauncherBat)) {
    throw "Launcher file not found at '$LauncherBat'."
}

$DesktopDir = [Environment]::GetFolderPath("Desktop")
if ([string]::IsNullOrWhiteSpace($DesktopDir) -or -not (Test-Path $DesktopDir)) {
    throw "Could not resolve current Windows user's Desktop folder ('$DesktopDir')."
}

# Construct exact shortcut name using Unicode codepoint 0x2014 (em-dash) so PowerShell 5.1
# file encoding never mangles the character: "Homingo — AI On-Call Engineer.lnk"
$EmDash = [char]0x2014
$ShortcutName = "Homingo $EmDash AI On-Call Engineer.lnk"
$ShortcutPath = Join-Path $DesktopDir $ShortcutName

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $LauncherBat
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "Start Homingo - The AI On-Call Engineer (Backend + React Dashboard)"
$Shortcut.IconLocation = "$env:SystemRoot\System32\SHELL32.dll,21"
$Shortcut.Save()

Write-Host "Desktop shortcut created/updated successfully:" -ForegroundColor Green
Write-Host "  Shortcut Path    : $ShortcutPath"
Write-Host "  Target           : $($Shortcut.TargetPath)"
Write-Host "  WorkingDirectory : $($Shortcut.WorkingDirectory)"

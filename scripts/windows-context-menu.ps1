<#
.SYNOPSIS
  Adds (or removes) a converter to the Explorer right-click menu for TIFF files.

.DESCRIPTION
  Adds two entries for the current user (no admin rights needed):
    * Right-click a .tif/.tiff -> "Convert to JPEG (jpegli)". On Windows 11 it is
      under "Show more options". Each selected file starts its own copy of the
      converter, so use this for a handful of files.
    * Right-click -> Send to -> "Convert to JPEG (jpegli)". Passes the whole
      selection to one copy, which converts `workers` files at a time. Use this
      for big batches.

  Usage (from the folder you unzipped):
    powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1
    powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1 -Exe .\TIFF-to-JXL.exe
    powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1 -Uninstall

  The entries point at the exe where it is now: run this again if you move it.
  Keep this file ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without a BOM.
#>
param(
  [string] $Exe,
  [switch] $Uninstall
)
$ErrorActionPreference = "Stop"

if (-not $Exe) {
  # Next to this script (release zip), or in ..\dist (a source checkout).
  $Exe = @("$PSScriptRoot\TIFF-to-JPEGli.exe", "$PSScriptRoot\..\dist\TIFF-to-JPEGli.exe") |
         Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  if (-not $Exe) { throw "TIFF-to-JPEGli.exe not found. Pass its location with -Exe." }
}
$Exe = (Resolve-Path -LiteralPath $Exe).Path
$name = [IO.Path]::GetFileNameWithoutExtension($Exe)
$label = switch ($name) {
  "TIFF-to-JPEGli" { "Convert to JPEG (jpegli)" }
  "TIFF-to-JXL"    { "Convert to JPEG XL" }
  "TIFF-to-HEIF"   { "Convert to HEIC" }
  default          { "Convert with $name" }
}
$sendTo = Join-Path ([Environment]::GetFolderPath("SendTo")) "$label.lnk"
$verbKey = $name -replace "[^A-Za-z0-9]", ""

foreach ($ext in ".tif", ".tiff") {
  $key = "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\$verbKey"
  if ($Uninstall) {
    if (Test-Path $key) { Remove-Item -Recurse -Force $key }
    continue
  }
  New-Item -Path "$key\command" -Force | Out-Null
  Set-ItemProperty -Path $key -Name "(default)" -Value $label
  Set-ItemProperty -Path $key -Name "Icon" -Value $Exe
  Set-ItemProperty -Path $key -Name "MultiSelectModel" -Value "Player"  # allow more than 15 files
  Set-ItemProperty -Path "$key\command" -Name "(default)" -Value "`"$Exe`" `"%1`""
}

if ($Uninstall) {
  if (Test-Path -LiteralPath $sendTo) { Remove-Item -LiteralPath $sendTo -Force }
  Write-Host "Removed '$label' from the right-click menu and Send to."
  exit 0
}

$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($sendTo)
$link.TargetPath = $Exe
$link.IconLocation = "$Exe,0"
$link.Description = $label
$link.Save()

Write-Host "Added '$label':"
Write-Host "  A few files:   right-click a TIFF (Windows 11: Show more options)"
Write-Host "  Big batches:   right-click -> Send to -> $label"
Write-Host "Converter: $Exe"

<#
.SYNOPSIS
  Adds (or removes) "Convert to JPEG-li" and "Apply date/time fix" in Explorer's
  right-click menu.

.DESCRIPTION
  For the current user (no admin rights needed):

    Convert to JPEG-li    right-click .tif/.tiff files, and Send to
    Apply date/time fix   right-click images or folders, and Send to

  On Windows 11 the right-click entries are under "Show more options".
  Right-click starts one copy of the app per selected file, so for big batches
  use Send to, which hands the whole selection to one copy.

  Usage, from the folder with the exes (or a source checkout):
    powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1
    powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1 -Uninstall

  The entries point at the exes where they are now: run this again if you move them.
  Keep this file ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without a BOM.
#>
param(
  [string] $Folder,      # where the exes are (default: next to this script, or ..\dist)
  [switch] $Uninstall
)
$ErrorActionPreference = "Stop"

$imageTypes = ".jpg .jpeg .jpe .tif .tiff .png .webp .psd .heic .heif .hif .avif .jxl " +
              ".dng .raf .cr2 .cr3 .crw .nef .nrw .arw .srf .sr2 .orf .rw2 .pef .srw .x3f .3fr .fff .iiq .erf .mef .mos .rwl"
$entries = @(
  @{ Key = "TIFFtoJPEGli";  Exe = "TIFF-to-JPEGli.exe";  Label = "Convert to JPEG-li";
     Link = "Convert to JPEG-li"; Types = @(".tif", ".tiff"); Folders = $false },
  @{ Key = "FixImageDates"; Exe = "Fix-Image-Dates.exe"; Label = "Apply date/time fix";
     Link = "Apply date-time fix"; Types = $imageTypes -split " "; Folders = $true }
)
$sendTo = [Environment]::GetFolderPath("SendTo")
$classes = "HKCU:\Software\Classes"

if (-not $Folder) {
  $Folder = @($PSScriptRoot, "$PSScriptRoot\..\dist") |
            Where-Object { Test-Path -LiteralPath "$_\TIFF-to-JPEGli.exe" } | Select-Object -First 1
  if (-not $Folder) { throw "Couldn't find the exes. Pass their folder with -Folder." }
}
$Folder = (Resolve-Path -LiteralPath $Folder).Path

# Names used by earlier versions
Remove-Item -LiteralPath (Join-Path $sendTo "Convert to JPEG (jpegli).lnk") -ErrorAction SilentlyContinue

foreach ($e in $entries) {
  $keys = @($e.Types | ForEach-Object { "$classes\SystemFileAssociations\$_\shell\$($e.Key)" })
  if ($e.Folders) { $keys += "$classes\Directory\shell\$($e.Key)" }
  $link = Join-Path $sendTo "$($e.Link).lnk"

  if ($Uninstall) {
    $keys | Where-Object { Test-Path $_ } | ForEach-Object { Remove-Item -Recurse -Force $_ }
    Remove-Item -LiteralPath $link -ErrorAction SilentlyContinue
    Write-Host "Removed '$($e.Label)'"
    continue
  }

  $exe = Join-Path $Folder $e.Exe
  if (-not (Test-Path -LiteralPath $exe)) { Write-Warning "Skipping '$($e.Label)': $exe not found"; continue }
  foreach ($key in $keys) {
    New-Item -Path "$key\command" -Force | Out-Null
    Set-ItemProperty -Path $key -Name "(default)" -Value $e.Label
    Set-ItemProperty -Path $key -Name "Icon" -Value $exe
    Set-ItemProperty -Path $key -Name "MultiSelectModel" -Value "Player"  # allow more than 15 files
    Set-ItemProperty -Path "$key\command" -Name "(default)" -Value "`"$exe`" `"%1`""
  }
  $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
  $shortcut.TargetPath = $exe
  $shortcut.IconLocation = "$exe,0"
  $shortcut.Description = $e.Label
  $shortcut.Save()
  Write-Host "Added '$($e.Label)' (right-click and Send to) -> $exe"
}
if (-not $Uninstall) {
  Write-Host ""
  Write-Host "Windows 11: the right-click entries are under 'Show more options'."
  Write-Host "For big batches use Send to, which converts in one go instead of one app per file."
}

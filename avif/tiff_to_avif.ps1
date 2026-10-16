<#
.SYNOPSIS
  Converts TIFFs to 10-bit AVIF with avifenc, copies their metadata, then deletes the TIFFs.

.DESCRIPTION
  Drop TIFF files or folders onto TIFF-to-AVIF.exe (built with ps2exe, see build.ps1), or run:
    pwsh -File tiff_to_avif.ps1 [-KeepOriginal] <files or folders>

  Colour handling:
    * sRGB and Display P3 images keep their ICC profile and get matching CICP tags.
    * Untagged images are treated as sRGB.
    * Anything else (Adobe RGB, ProPhoto, ...) is converted to $NonStandardTarget first.
  Apps that read only the CICP tags and ignore the ICC profile therefore
  still show the right colours.

  Requires ImageMagick (magick), libavif (avifenc) and, for metadata, ExifTool.
  Keep this file ASCII-only: Windows PowerShell 5.1 misreads UTF-8 without a BOM.
#>
param(
  [switch] $KeepOriginal,   # keep the TIFFs instead of deleting them
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]] $Paths
)

# ===== SETTINGS =====
$Quality  = 84          # avifenc quality (0-100)
$BitDepth = "auto"      # 8, 10 or "auto": 8-bit for Display P3, 10-bit otherwise.
                        # Windows guesses the YCbCr matrix of 8-bit AVIFs from the profile and
                        # only gets P3 + BT.601 right; libheif-based viewers (XnView) tint
                        # 10-bit files slightly green when showing them.
$Speed    = 6           # avifenc speed (0 = slowest/smallest, 10 = fastest)
$Yuv      = "420"       # chroma subsampling: 444, 422 or 420

# Profiles other than sRGB / Display P3 are converted to this: "sRGB" or "DisplayP3"
$NonStandardTarget = "sRGB"

$ColorDir = Join-Path $env:WINDIR "System32\spool\drivers\color"
$Profiles = @{
  sRGB      = Join-Path $ColorDir "sRGB Color Space Profile.icm"
  DisplayP3 = Join-Path $ColorDir "Display P3.icc"
}
# CICP = colour primaries / transfer characteristics / matrix coefficients
$Cicp = @{
  sRGB      = "1/13/1"     # BT.709 primaries, sRGB transfer, BT.709 matrix
  DisplayP3 = "12/13/6"    # P3-D65 primaries, sRGB transfer, BT.601 matrix (as iPhones use)
}
# ====================

if (-not $Paths) {
  Write-Host "Drag & drop TIFF files or folders onto this app."
  Start-Sleep -Seconds 3
  exit 0
}

foreach ($tool in "magick", "avifenc") {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    Write-Host "Error: '$tool' not found in PATH." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
  }
}
$exiftool = Get-Command exiftool -ErrorAction SilentlyContinue
if (-not $exiftool) {
  Write-Host "ExifTool not found in PATH - will encode but NOT copy metadata (TIFFs are kept)." -ForegroundColor Yellow
}

function Get-WorkingSpace([string]$inPath) {
  # %[profile:icc] is the ICC profile's description, or empty if there isn't one.
  $desc = ((& magick identify -quiet -format "%[profile:icc]" "$inPath[0]" 2>$null) -join "").Trim()
  $d = $desc.ToLowerInvariant()
  $space = if (-not $desc) { "Untagged" }
           elseif ($d -match "srgb") { "sRGB" }
           elseif ($d -match "display p3|p3-d65") { "DisplayP3" }   # not DCI-P3: different white point and gamma
           else { "Other" }
  return [PSCustomObject]@{ Space = $space; Description = $desc }
}

function Convert-File([string]$inPath) {
  $outPath = [IO.Path]::ChangeExtension($inPath, ".AVIF")
  # Work in %TEMP%, not next to the TIFF, so OneDrive / photo apps don't grab the file.
  $tempPng = Join-Path ([IO.Path]::GetTempPath()) ("tiff2avif-" + [guid]::NewGuid() + ".png")

  Write-Host ""
  Write-Host "Converting $inPath"

  # 1) Decide colour handling
  $cs = Get-WorkingSpace $inPath
  $convertTo = $null
  switch ($cs.Space) {
    "sRGB"      { $target = "sRGB" }
    "DisplayP3" { $target = "DisplayP3" }
    "Untagged"  { $target = "sRGB"; $convertTo = "sRGB" }               # assigns sRGB (no conversion)
    default     { $target = $NonStandardTarget; $convertTo = $NonStandardTarget }
  }
  if ($convertTo -and -not (Test-Path -LiteralPath $Profiles[$convertTo])) {
    Write-Host "  Profile not found: $($Profiles[$convertTo])" -ForegroundColor Red
    return $false
  }
  $label = if ($cs.Description) { $cs.Description } else { "none" }
  $action = if ($cs.Space -eq "Untagged") { "assigning sRGB" }
            elseif ($convertTo) { "converting to $convertTo" }
            else { "kept" }
  Write-Host "  ICC profile: '$label' ($action), CICP $($Cicp[$target])"

  # 2) TIFF -> 16-bit PNG (first page, no alpha). The PNG carries a Display P3
  #    profile through to avifenc; sRGB is passed explicitly in step 3, because
  #    ImageMagick writes an sRGB chunk to the PNG instead of the profile itself.
  $magickArgs = @("$inPath[0]", "-alpha", "off")
  if ($convertTo) {
    $magickArgs += @("-intent", "Relative", "-black-point-compensation", "-profile", $Profiles[$convertTo])
  }
  $magickArgs += @("-depth", "16", $tempPng)
  & magick -quiet @magickArgs
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tempPng)) {
    Write-Host "  PNG intermediate failed." -ForegroundColor Red
    Remove-Item -LiteralPath $tempPng -Force -ErrorAction SilentlyContinue
    return $false
  }

  # 3) PNG -> AVIF
  $depth = if ("$BitDepth" -ne "auto") { $BitDepth } elseif ($target -eq "DisplayP3") { 8 } else { 10 }
  Write-Host "  $depth-bit"
  $avifArgs = @(
    "-q", $Quality, "-s", $Speed, "--depth", $depth, "--yuv", $Yuv,
    "--range", "full", "--jobs", "all", "--cicp", $Cicp[$target]
  )
  if ($target -eq "sRGB" -and (Test-Path -LiteralPath $Profiles.sRGB)) {
    $avifArgs += @("--icc", $Profiles.sRGB)
  }
  $avifArgs += @($tempPng, $outPath)
  & avifenc @avifArgs | Out-Null
  $encoded = ($LASTEXITCODE -eq 0) -and (Test-Path -LiteralPath $outPath)
  Remove-Item -LiteralPath $tempPng -Force -ErrorAction SilentlyContinue
  if (-not $encoded) {
    Write-Host "  avifenc failed." -ForegroundColor Red
    Remove-Item -LiteralPath $outPath -Force -ErrorAction SilentlyContinue
    return $false
  }

  # 4) Copy EXIF/XMP/IPTC from the TIFF. Leave the ICC profile and CICP that
  #    avifenc wrote alone: they now describe the pixels correctly.
  if (-not $exiftool) {
    Write-Host "  Encoded without metadata. Original kept."
    return $true
  }
  & exiftool -q -q -overwrite_original -tagsFromFile "$inPath" -all:all --ICC_Profile:all --CICP:all `
    "-FileCreateDate<DateTimeOriginal" "-FileModifyDate<DateTimeOriginal" "$outPath"
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  Metadata copy failed. Keeping both files." -ForegroundColor Yellow
    return $false
  }

  $size = "$([math]::Round((Get-Item -LiteralPath $outPath).Length / 1KB)) KB"
  if ($KeepOriginal) {
    Write-Host "  Done: $([IO.Path]::GetFileName($outPath)) ($size), original kept."
  } else {
    # -LiteralPath matters: names like "IMG[1].tif" would otherwise be treated as wildcards.
    Remove-Item -LiteralPath $inPath -Force
    Write-Host "  Done: $([IO.Path]::GetFileName($outPath)) ($size), original deleted."
  }
  return $true
}

$files = foreach ($p in $Paths) {
  if (-not (Test-Path -LiteralPath $p)) { continue }
  $item = Get-Item -LiteralPath $p
  if ($item.PSIsContainer) {
    Get-ChildItem -LiteralPath $p -Recurse -File | Where-Object { $_.Extension -in ".tif", ".tiff" }
  } elseif ($item.Extension -in ".tif", ".tiff") {
    $item
  }
}

$failed = @($files | Where-Object { -not (Convert-File $_.FullName) })

Write-Host ""
if ($failed.Count -gt 0) {
  Write-Host "$($failed.Count) file(s) failed:" -ForegroundColor Red
  $failed | ForEach-Object { Write-Host "  $($_.FullName)" }
  Read-Host "Press Enter to close"
  exit 1
}
Write-Host "All done. This window will close in 2 seconds..."
Start-Sleep -Seconds 2

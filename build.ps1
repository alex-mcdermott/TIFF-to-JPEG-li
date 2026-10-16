# Builds dist\TIFF-to-JPEGli.exe, TIFF-to-HEIF.exe and TIFF-to-JXL.exe (and TIFF-to-AVIF.exe with -Avif).
#   .\build.ps1          # JPEGli, HEIF and JXL exes
#   .\build.ps1 -Avif    # also the AVIF exe (needs: Install-Module ps2exe)
param([switch] $Avif)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m PyInstaller --noconfirm --clean tiff_to_jpegli.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if ($Avif) {
  Import-Module ps2exe
  Invoke-ps2exe -inputFile avif\tiff_to_avif.ps1 -outputFile dist\TIFF-to-AVIF.exe -title "TIFF-to-AVIF"
}

Write-Host "`nBuilt:" -ForegroundColor Green
Get-ChildItem dist\*.exe | ForEach-Object { Write-Host "  $($_.FullName)" }
Write-Host "Put a TIFF-to-JPEGli.toml / TIFF-to-HEIF.toml / TIFF-to-JXL.toml next to an exe to change its settings (see tiff_to_jpegli.example.toml)."

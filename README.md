# TIFF-to-JPEGli

Turn the 16-bit TIFFs you export from Capture One or Lightroom into JPEGs (or
[HEICs](#tiff-to-heif)) that are a fraction of the size and still look like
the TIFF.

Drop TIFFs onto the app (or make it the "open with" step of an export) and each one is:

1. **Encoded with [jpegli](https://github.com/google/jpegli)**, Google's JPEG
   encoder. It reads the full 16-bit data, so it gives smoother gradients and
   smaller files than a normal 8-bit JPEG export, and the result opens in any
   JPEG viewer.
2. **Given all its metadata back**: EXIF, IPTC, XMP and the ICC colour
   profile (wide-gamut exports like Display P3 stay wide-gamut). The file date
   is set to when the photo was taken.
3. **Signed with [Content Credentials](docs/content-credentials.md)** (C2PA),
   chained to any provenance already in the TIFF.
4. **Swapped in for the TIFF**, which is deleted, sent to the Recycle Bin or kept, as you choose.

Quality is picked by size: images under 28 MP get quality 87 with full-resolution
colour (4:4:4); larger ones get quality 84 with 4:2:0. A 40 MP Fujifilm TIFF of
~240 MB typically ends up around 3 MB.

## Requirements

These command-line tools must be on your `PATH`:

| Tool | Used for | Get it |
|---|---|---|
| `magick` | reading the TIFF | [ImageMagick 7](https://imagemagick.org/script/download.php) (`winget install ImageMagick.ImageMagick`) |
| `cjpegli` | encoding | [libjxl releases](https://github.com/libjxl/libjxl/releases) (`jxl-x64-windows-static.zip`) |
| `exiftool` | metadata | [ExifTool](https://exiftool.org) (`winget install OliverBetz.ExifTool`) |
| `c2patool` | Content Credentials (optional) | [c2pa-rs releases](https://github.com/contentauth/c2pa-rs/releases) |
| `heif-enc`, `heif-info` | HEIC output only | [libheif](https://github.com/strukturag/libheif): on Windows via [MSYS2](https://www.msys2.org) (`pacman -S mingw-w64-x86_64-libheif`, then add `C:\msys64\mingw64\bin` to `PATH`) |

On macOS: `brew install imagemagick jpeg-xl exiftool c2patool libheif`.

Tested with ImageMagick 7.1.2, ExifTool 13.33, c2patool 0.9.12 and libheif
1.20.2. Running from source needs Python 3.11 or newer.

## Using it

**Windows:** download `TIFF-to-JPEGli.exe` from the Releases page (or
[build it](#building)), then either drag TIFFs or folders onto it, or point an
export at it:

- **Capture One:** Output recipe → *Open With* → choose `TIFF-to-JPEGli.exe`.
- **Lightroom:** Export → *Post-Processing* → *After Export: Open in Other
  Application...* → choose the exe.

**macOS:** create an Automator *Application* with a *Run Shell Script* action
(shell `/bin/zsh`, pass input *as arguments*), then drop TIFFs on it or use it
as the *Open With* app:

```sh
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
python3 "/path/to/tiff-to-jpegli/tiff_to_jpegli.py" "$@"
```

**Terminal (any OS):**

```sh
python tiff_to_jpegli.py photo.tif "a folder of tiffs"
```

The app has no window. If anything fails you get a message saying which files,
and their TIFFs are left untouched. Details go to a log:

- Windows: `%LOCALAPPDATA%\TIFF-to-JPEGli\TIFF-to-JPEGli.log`
- macOS: `~/Library/Logs/TIFF-to-JPEGli/TIFF-to-JPEGli.log`

(`TIFF-to-HEIF` logs to the same places under its own name.)

> **Heads-up:** by default the TIFF is **permanently deleted** once its JPEG is
> safely written. Set `original = "recycle"` or `"keep"` if you'd rather not.

## Settings

Copy [`tiff_to_jpegli.example.toml`](tiff_to_jpegli.example.toml) next to the
program and give it the same name as the program:
`TIFF-to-JPEGli.exe` reads `TIFF-to-JPEGli.toml`, and `tiff_to_jpegli.py`
reads `tiff_to_jpegli.toml`. You can also pass `--config FILE`.

```toml
author = "Your Name"
sharpen = []            # optional output sharpening passes

[jpeg]
small = { quality = 87, subsampling = "444" }
large = { quality = 84, subsampling = "420" }

[heic]
quality = 57

[c2pa]
private_key = "c2pa-keys/signer.key"
sign_cert = "c2pa-keys/chain.pem"

[output]
original = "recycle"    # delete | recycle | keep
```

**Variants without rebuilding:** copy the exe under another name, e.g.
`TIFF-to-JPEGli-Sharpen.exe`, and give it its own
`TIFF-to-JPEGli-Sharpen.toml`. Another person can use the same exe with
their own name in the config.

## Content Credentials

Without a key of your own, c2patool signs with its built-in **test**
certificate, and viewers show the signer as "C2PA Test Signing Cert".
[docs/content-credentials.md](docs/content-credentials.md) explains how to make
your own certificate with `scripts/make-signing-cert.sh`.

## TIFF to HEIF

`TIFF-to-HEIF.exe` (or `tiff_to_heif.py`) runs the same pipeline but writes
10-bit HEICs with libheif/x265. It has the same settings, Content Credentials
and safe replacement. It reads `TIFF-to-HEIF.toml`, and its quality is set
under `[heic]`.

HEIC colour is easy to get wrong because every decoder handles the colour
signalling differently. The layout used here was checked against libheif (used
by XnView, GIMP and ImageMagick), Windows' own decoder (Photos, Explorer) and a
real iPhone HEIC:

- **One colour box holding the TIFF's ICC profile**, as iPhones write it.
  Colour-managed apps use the profile, so Display P3, Adobe RGB and ProPhoto
  exports all display correctly.
- **YCbCr with the BT.601 matrix at full range**, the JPEG and iPhone
  convention.
- **10-bit.** Windows' decoder ignores the signalled matrix in *8-bit* HEICs
  (and AVIFs) and guesses one from the ICC profile, which is only right for
  Display P3. In 10-bit files it reads the matrix correctly every time.
- **Metadata goes in before encoding.** EXIF and XMP are written into the
  intermediate PNG, and heif-enc carries them across. Editing the HEIC
  afterwards with ExifTool leaves it in a form that c2patool 0.9 corrupts
  while signing. Each signed HEIC is read back to check it still opens.

The test details are in [docs/heic-colour.md](docs/heic-colour.md).

**Is HEIC smaller?** Not by much. Scored with
[SSIMULACRA 2](https://github.com/cloudinary/ssimulacra2) against the TIFF,
HEICs that match the JPEG converter's quality came out between 7% smaller
and 2% larger than the jpegli JPEG (that takes HEIC quality ≈43–52). The
default `quality = 57` scores well above the JPEGs (about 85 against 74–80), and its files
are 1.4–3.9× their size. Lower it to around 48 for JPEG-like quality.

## TIFF to AVIF

[`avif/tiff_to_avif.ps1`](avif/tiff_to_avif.ps1) is a PowerShell sibling that
makes 10-bit AVIFs with `avifenc` ([libavif](https://github.com/AOMediaCodec/libavif/releases)).
Fewer apps and websites accept AVIF than JPEG or HEIC, and this script doesn't
add Content Credentials. sRGB and Display P3 images keep their profile and get
matching CICP colour tags. Other profiles (Adobe RGB, ProPhoto) are converted
to sRGB first. Settings are at the top of the script.

```powershell
pwsh -File avif\tiff_to_avif.ps1 photo.tif
```

## Building

```powershell
pip install pyinstaller
.\build.ps1          # -> dist\TIFF-to-JPEGli.exe and dist\TIFF-to-HEIF.exe
.\build.ps1 -Avif    # also dist\TIFF-to-AVIF.exe (Install-Module ps2exe first)
```

## Development

```sh
pip install pytest
python -m pytest tests
```

The end-to-end tests run the real tools when they're installed and are skipped
otherwise.

## License

[MIT](LICENSE)

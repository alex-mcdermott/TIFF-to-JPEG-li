# TIFF-to-JPEGli

Turn the 16-bit TIFFs you export from Capture One or Lightroom into JPEGs (or
[JPEG XLs](#tiff-to-jpeg-xl) or [HEICs](#tiff-to-heif)) that are a fraction
of the size and still look like the TIFF.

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
| `cjxl`, `jxlinfo` | JPEG XL output only | same libjxl download as `cjpegli` |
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

(`TIFF-to-HEIF` and `TIFF-to-JXL` log to the same places under their own names.)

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

## TIFF to JPEG XL

`TIFF-to-JXL.exe` (or `tiff_to_jxl.py`) runs the same pipeline but writes
lossy JPEG XL with `cjxl`. It reads `TIFF-to-JXL.toml`, and its settings are
under `[jxl]`.

JPEG XL is the format here that's actually smaller. Its default distances
follow the JPEG converter's size split and are matched to its quality, scored
with [SSIMULACRA 2](https://github.com/cloudinary/ssimulacra2) against the TIFF:

| Photo | JPEG | JPEG XL, same quality | Saving |
|---|---|---|---|
| Canon M3, 24 MP | 1.98 MB | 1.41 MB (distance 1.5) | 29% |
| X-T3, 24 MP | 3.11 MB | 2.22 MB (distance 1.5) | 29% |
| X-T5, 40 MP | 1.69 MB | 1.26 MB (distance 2.3) | 25% |

Colour: sRGB and Display P3 are stored as JPEG XL's built-in colour spaces,
and any other profile as the ICC profile itself. Decoded with libjxl (used by
XnView MP and most apps) and colour-managed, the test charts came back
correct for sRGB, P3 and ProPhoto.

Things to know:

- **Support varies more than for JPEG.** Use the [platform test
  set](#testing-on-other-platforms) before relying on it.
- **XnView MP clips Display P3 JPEG XL to sRGB.** Lossy JXLs store colour in
  JPEG XL's own perceptual space, and XnView (1.10.5, and [since
  1.6.2](https://newsgroup.xnview.com/viewtopic.php?p=197408)) converts them
  to sRGB instead of P3. The files are fine: libjxl decodes them in full P3,
  and lossless P3 JXLs show correctly in XnView. cjxl 0.10 can't write lossy
  files without the perceptual colour space.
- **Windows' JPEG XL extension** returns Display P3 files *without* their
  colour profile, so apps that rely on it may show them oversaturated. For
  other profiles it converts to sRGB, which is correct but clips the wider
  gamut.
- **No Content Credentials yet.** c2patool 0.9 can't embed them in JPEG XL:
  it writes a separate `.c2pa` file instead. The converter notices, discards
  that and keeps the JXL unsigned. Set `[c2pa] enabled = false` to skip the
  attempt. ExifTool can't write JPEG XL either, so metadata goes in through
  the intermediate PNG, as for HEIC.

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
- **8-bit for Display P3, 10-bit for everything else** (`bit_depth = "auto"`).
  Windows' decoder ignores the signalled matrix in *8-bit* HEICs (and AVIFs)
  and guesses one from the ICC profile, a guess that's only right for Display
  P3 with BT.601, the iPhone layout. 10-bit files it decodes correctly every
  time. But libheif-based viewers such as XnView tint 10-bit files very
  slightly green (about +0.3 green, −0.4 red and blue) when reducing them
  for display. So P3 files use the 8-bit iPhone layout, which is exact in
  both, and others stay 10-bit.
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

## Testing on other platforms

Colour handling differs a lot between apps, phones and websites, so test the
formats you plan to use on the places you'll view or upload them:

1. `python scripts/make_test_chart.py charts` makes a 16-bit colour test chart
   in Display P3 and in sRGB.
2. Export a few of your own photos as TIFF in both Display P3 and sRGB.
3. Run them all through each converter with `[output] original = "keep"` (and
   `tiff_to_avif.ps1 -KeepOriginal`).

On each platform, the P3 and sRGB versions of a photo should look the same
(on a wide-gamut screen the P3 one can look slightly richer). If the P3 one is
clearly more saturated, the app ignores colour profiles. On the chart, a
dull or orange "Red" patch means a wrong YCbCr matrix.

## Building

```powershell
pip install pyinstaller
.\build.ps1          # -> dist\TIFF-to-JPEGli.exe, TIFF-to-HEIF.exe and TIFF-to-JXL.exe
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

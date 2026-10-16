# HEIC colour: what was tested and why the converter does what it does

HEIC stores colour as YCbCr, so every decoder has to undo the RGB→YCbCr
conversion with the same matrix the encoder used. The file can describe its
colour in three places: an ICC profile (`colr`/`prof` box), CICP codes
(`colr`/`nclx` box) and the HEVC stream's own VUI codes. Decoders disagree
about which of these they read.

## Test setup

A chart of saturated patches (pure red, green and blue, plus a skin tone) was
encoded with heif-enc 1.20.2 (x265) under every combination of ICC profile,
CICP primaries, matrix and bit depth. Each file was decoded two ways and
compared with the source values:

- **libheif**, as used by XnView MP, GIMP, ImageMagick and most Linux apps.
- **Windows Imaging Component** with the HEIF and HEVC extensions, as used by
  Photos and Explorer.

A wrong matrix has a recognisable fingerprint on pure red:

| Encoded with | Decoded as | Pure red comes back as |
|---|---|---|
| BT.709 | BT.601 | (232, 0, 3): duller |
| BT.601 | BT.709 | (255, 25, 0): orange-shifted, greens drop to 216 |

## Results

libheif decoded **every** combination correctly.

Windows decoded every **10-bit** file correctly. For **8-bit** files it ignores
the signalled matrix and guesses one:

| 8-bit file | Matrix Windows uses |
|---|---|
| Display P3 ICC profile | always BT.601 |
| sRGB or ProPhoto ICC profile | always BT.709 |
| No ICC, CICP primaries P3 | the signalled one (correct) |
| No ICC, CICP primaries BT.709 | always BT.709 |
| No ICC, CICP primaries unspecified | the opposite of the signalled one |

Windows' AVIF decoder behaves the same way: 10-bit is always right, 8-bit
guesses from the profile.

A real iPhone 17 Pro Max HEIC (iOS 26) has: 8-bit 4:2:0, full range, a Display
P3 ICC profile as the only colour box on the main image, and BT.601. libheif
and Windows decode it identically (0.3 % mean difference). Windows' guessing
is tuned for exactly that layout.

## Viewing through XnView MP

XnView MP decodes HEIC and AVIF with libheif, then reduces them to 8 bits for
display. With 10-bit files that reduction tints the picture very slightly
green. Measured on a 40 MP X-T5 photo against its TIFF, in XnView:

| File | Red | Green | Blue |
|---|---|---|---|
| HEIC 10-bit | −0.40 | +0.33 | −0.49 |
| HEIC 8-bit | +0.01 | −0.01 | +0.04 |
| AVIF 10-bit | −0.34 | +0.23 | −0.41 |
| AVIF 8-bit | +0.15 | +0.15 | +0.19 |

(Average difference in 8-bit levels. Decoded at full precision, the 10-bit
files themselves are within 0.1 of the TIFF on every channel.)

For comparison, a jpegli JPEG decoded by libjpeg-turbo (as in XnView and most
apps) comes out about +0.4 red / +0.5 blue. jpegli's own decoder reproduces
the TIFF exactly.

## What the converter writes

- 8-bit for Display P3, the iPhone layout, which XnView and Windows both decode
  exactly. 10-bit for every other profile, because Windows decodes those
  wrongly at 8-bit (see above). XnView shows them with the faint tint.
- BT.601, full range: the iPhone and JPEG convention, and the default that
  decoders fall back to when a file says nothing.
- The TIFF's own ICC profile in a single `prof` box, as iPhones write it.
  An extra `nclx` box (`--enable-two-colr-boxes`, or the old `add_nclx.py`
  patch) gives colour-managed apps nothing they need.
- Untagged and greyscale TIFFs get an `nclx` box saying sRGB.

## What was wrong with the old script

- It encoded with BT.709, so 8-bit Display P3 files decoded with the wrong
  matrix in Windows.
- ImageMagick writes an 8-bit PNG when the 16-bit values fit in 8 bits, so
  some files became 8-bit without warning. The converter now forces 16-bit
  (`PNG48:`).
- sRGB exports ended up with no ICC profile, only CICP tags.
- Typical 16-bit camera exports came out 10-bit, and those displayed
  correctly in XnView MP and Windows, within 0.3 % of the TIFF after
  colour-managed conversion.

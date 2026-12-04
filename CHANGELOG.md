# Changelog

## 2.3.2 (2026-12-04)

- macOS installer: `--apps-dir FOLDER` puts the two apps somewhere other than
  `~/Applications` (e.g. `/Applications/Tools`), removing copies left in the
  old place; `--uninstall` finds them wherever they are. Explains how to
  create a folder only an administrator can, and no longer prints
  osacompile's "replacing existing signature" lines.

## 2.3.1 (2026-12-04)

macOS fixes, from following the macOS guide on a Mac (macOS 26.6).

- **Finder Quick Actions now appear under Quick Actions.** The workflows the
  installer wrote lacked the metadata Automator saves, so Finder listed them
  only under Services. The installer now also switches them on (new Quick
  Actions start switched off) and refreshes Finder's menu; `--uninstall`
  removes that setting again.
- No more second, vague error after a failure: the Quick Actions and apps no
  longer pass the script's exit code to Automator / AppleScript, which added
  "The action 'Run Shell Script' encountered an error" or "The command exited
  with a non-zero status". They also say so if Python is older than 3.11.
- The apps get a bundle identifier (and are re-signed), so macOS remembers the
  folder access you give them.
- Created dates on macOS are set directly instead of through Apple's
  `setfile`, so the Xcode command-line tools aren't needed, there's no "install
  the developer tools?" prompt, and a created date can also move forward.
- HEIC: 8-bit (Display P3) output works with libheif 1.21+, whose `heif-enc`
  no longer accepts `-b 8`.
- Content Credentials name TIFF-to-JPEGli as the claim generator with
  c2patool 0.2x too (it ignored the old `claim_generator` field).
- README: `cjpegli` isn't in Homebrew's `jpeg-xl`; the guide now builds it from
  google/jpegli. Corrected the Quick Action and Xcode notes, and how to run the
  tests with Homebrew's Python.
- Tests: the colour tests run on macOS with its own profiles; the C2PA checks
  accept c2patool 0.2x's ingredient format; new test for macOS created dates.

## 2.3.0 (2026-12-04)

**New: Fix-Image-Dates** (`fix_image_dates.py`). Sets each image's modified
and created dates to its EXIF date taken, without changing the file's
contents. Works on JPEG, TIFF, PNG, HEIC, AVIF, JPEG XL and raw files, and on
folders. Runs from drag and drop, the right-click menu, or a Capture One /
Lightroom export.

- Right-click entries renamed and extended. `windows-context-menu.ps1` now adds
  **Convert to JPEG-li** (TIFFs) and **Apply date/time fix** (images and
  folders) to the menu and Send to.
- New `macos/install_macos.py` adds both as Finder Quick Actions, plus apps for
  Capture One's and Lightroom's "Open With".

## 2.2.1 (2026-10-16)

- HEIC and AVIF: Display P3 images are now 8-bit (`bit_depth = "auto"`, the
  new default). 10-bit files showed a faint green tint in libheif-based
  viewers such as XnView. 8-bit P3 with BT.601 is the iPhone layout, which
  XnView and Windows both decode exactly. Other profiles stay 10-bit, because
  Windows mis-decodes them at 8-bit.
- AVIF: Display P3 now uses the BT.601 matrix (CICP 12/13/6).
- Documented that XnView MP clips lossy Display P3 JPEG XL to sRGB (an XnView
  bug; the files are correct).
- README rewritten as a step-by-step guide for Windows and macOS.
- `scripts/windows-context-menu.ps1` adds the converter to Explorer's right-click
  menu and Send to (and `-Uninstall` removes it).
- Releases: pushing a `v*` tag builds the Windows exes and publishes a zip.
- The repository now uses SHA-256 object IDs; the workflows clone with plain git.

## 2.2.0 (2026-10-16)

**New: TIFF-to-JXL**, lossy JPEG XL output on the same engine (`cjxl`).
Its default distances follow the JPEG converter's size split and match its
quality, giving files 25–30% smaller than the JPEGs (SSIMULACRA 2 against the
TIFF). Metadata and colour go through the intermediate PNG. c2patool 0.9 can't
embed Content Credentials in JPEG XL, so those files stay unsigned (the
`.c2pa` sidecar it writes is discarded).

- Signing now checks the credentials were really embedded, not written to a sidecar.
- `tiff_to_avif.ps1 -KeepOriginal` keeps the TIFFs.
- `scripts/make_test_chart.py` builds the sRGB / Display P3 colour test chart.

## 2.1.0 (2026-10-16)

**New: TIFF-to-HEIF**, a rebuild of the old `TIFtoHEIF-normal.ps1` on the same
engine as the JPEG converter. It gets the same settings, Content Credentials,
safe replacement and error reporting.

Colour fixes compared with the old script:

- Encodes with the BT.601 YCbCr matrix (was BT.709). Windows' HEIF decoder
  ignores the signalled matrix in 8-bit files, so 8-bit Display P3 HEICs from
  the old script showed shifted, desaturated reds, greens and blues in Photos
  and Explorer.
- Always 16-bit into the encoder. ImageMagick writes an 8-bit PNG when the
  16-bit values happen to fit in 8 bits, which silently produced 8-bit HEICs.
- sRGB exports now carry an ICC profile. Before, they only had CICP tags.
- A single ICC colour box, the layout iPhones use, replaces the
  `add_nclx.py` binary patch that re-inserted a second box.
- Metadata is written before encoding, so the HEIC can be signed with
  Content Credentials (c2patool 0.9 corrupts HEICs that ExifTool has edited).
  The signed file is read back before it replaces anything.

**Settings changes:** JPEG quality moved from `[encoding]` to `[jpeg]`;
`encoding.unsharp` is now top-level `sharpen`; new `[heic]` section and
`output.format`. `output.extension` now defaults to `.JPG` / `.HEIC` by
format.

## 2.0.0 (2026-10-16)

First release as a repo. The image output is identical to 1.x (same encoder
settings, same metadata); the changes are about reliability and setup.

**JPEGli converter**

- Settings file (`<program name>.toml`) for author, quality, sharpening,
  crop factors, signing key and what happens to the TIFF. Replaces the
  separate per-person and per-variant copies of the script.
- Intermediate files are built in a private temp folder instead of hidden
  `.temp_*` files next to the TIFF, so OneDrive, Capture One and antivirus no
  longer lock them ([WinError 32]).
- The finished JPEG is swapped in in one step, retrying for a few seconds if
  the old JPEG is open in a viewer. Re-exports no longer fail with
  "being used by another process".
- The JPEG is checked for completeness before the TIFF is removed. The TIFF
  is only removed after every essential step has succeeded.
- New `original = "recycle" | "keep"` options alongside `"delete"`.
- Error dialog listing failed files (the app has no window, so failures used
  to be visible only in the log).
- Own signing key/certificate supported, with a helper script and docs.
  Optional `required = true` to never produce unsigned JPEGs. The manifest
  title is now the real file name (was `..._signed.JPG`).
- One fewer ExifTool launch per file (~0.7 s faster) and a sensible default
  for parallel jobs (was up to 32 at once).
- Folders can be dropped (TIFFs inside are found recursively); duplicates and
  hidden/sidecar files are skipped.
- The log is UTF-8 (emoji were written as `❌`), rotates at 2 MB instead of
  growing forever, and lives in `%LOCALAPPDATA%` / `~/Library/Logs`.

**AVIF script**

- Fixed colour tagging: the ICC detection never matched, so every AVIF was
  tagged as sRGB (CICP 1/13/1) even when it contained Display P3 or ProPhoto
  data, and apps that read only CICP showed the wrong colours. P3 is now tagged
  as P3; other wide-gamut profiles are converted to sRGB.
- File names containing `[` `]` are handled. Before, they were treated as
  wildcards: dropping `IMG[1].tif` converted and deleted `IMG1.tif` instead.
- Runs under Windows PowerShell 5.1 as well as PowerShell 7 (non-ASCII
  characters broke parsing in 5.1).
- Temp PNG goes in `%TEMP%`; failures are listed at the end.

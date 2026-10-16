# Changelog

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

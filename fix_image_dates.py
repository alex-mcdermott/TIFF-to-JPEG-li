#!/usr/bin/env python3
"""Fix-Image-Dates: set each image's file dates to when the photo was taken.

Copies the EXIF "date taken" (DateTimeOriginal) to the file's modified and
created dates, so Explorer, Finder and photo apps sort by capture time. The
image itself isn't touched: only the file-system dates change, so pixels,
metadata and Content Credentials stay exactly as they were.

Drop images (or folders) onto the app, use it as an "Open With" step in a
Capture One / Lightroom export, or run:

    python fix_image_dates.py PATH [PATH ...]

Needs ExifTool on PATH. On macOS, setting the created date also needs Apple's
command-line tools (xcode-select --install).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import tiff_to_jpegli as engine
from tiff_to_jpegli import StepError, log, notify, run

APP_NAME = "Fix-Image-Dates"
IMAGE_SUFFIXES = {
    ".jpg", ".jpeg", ".jpe", ".tif", ".tiff", ".png", ".webp", ".psd", ".psb",
    ".heic", ".heif", ".hif", ".avif", ".jxl",
    # Raw files
    ".dng", ".raf", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".orf", ".rw2",
    ".pef", ".srw", ".x3f", ".3fr", ".fff", ".iiq", ".erf", ".mef", ".mos", ".rwl",
}


def exiftool_batch(args: list[str], files: list[Path], what: str) -> str:
    """Run ExifTool once over many files (via an argument file, so any number of
    files and non-ASCII names work)."""
    with tempfile.NamedTemporaryFile("w", suffix=".args", delete=False, encoding="utf-8") as f:
        f.write("\n".join(str(p) for p in files) + "\n")
        argfile = f.name
    try:
        return run(["exiftool", "-charset", "filename=utf8", *args, "-@", argfile], what)
    finally:
        os.unlink(argfile)


def fix_dates(files: list[Path]) -> tuple[list[Path], list[Path]]:
    """Returns (fixed, files without a date taken). Raises StepError if ExifTool fails."""
    out = exiftool_batch(["-j", "-DateTimeOriginal"], files, "ExifTool (read dates)")
    try:
        records = json.loads(out) if out else []
    except ValueError as e:
        raise StepError(f"couldn't read ExifTool's output: {e}") from e
    by_name = {os.path.normcase(str(Path(r["SourceFile"]).resolve())): r for r in records}
    dated, undated = [], []
    for p in files:
        record = by_name.get(os.path.normcase(str(p)), {})
        (dated if record.get("DateTimeOriginal") else undated).append(p)

    if dated:
        # File-system tags only: ExifTool changes the dates without rewriting the file.
        exiftool_batch(["-FileModifyDate<DateTimeOriginal", "-FileCreateDate<DateTimeOriginal"],
                       dated, "ExifTool (set dates)")
    for p in dated:
        log.info("[%s] 📅 Dates set from date taken", p.name)
    for p in undated:
        log.warning("[%s] ⚠️ No date taken in the file; dates left as they were", p.name)
    return dated, undated


def main(argv: list[str] | None = None) -> int:
    engine.APP_NAME = APP_NAME  # log file and dialog titles
    parser = argparse.ArgumentParser(prog=APP_NAME, description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", type=Path, help="images or folders")
    parser.add_argument("--version", action="version", version=f"%(prog)s {engine.__version__}")
    args = parser.parse_args(argv)

    log_path = engine.default_log_path()
    engine.setup_logging(log_path)
    log.info("🚀 %s %s started with %s", APP_NAME, engine.__version__, [str(p) for p in args.paths])

    if engine.shutil.which("exiftool") is None:
        notify(f"{APP_NAME}: missing tools", "Please install or fix: exiftool")
        return 1
    if not args.paths:
        notify(APP_NAME, "Drop images or folders onto this app, or set it as an 'Open With' app "
               "in Capture One or Lightroom. It sets each file's dates to the date the photo "
               f"was taken, without changing the image.\n\nLog: {log_path}", error=False)
        return 0

    files = engine.collect_tiffs(args.paths, IMAGE_SUFFIXES)
    if not files:
        log.info("No images to fix")
        return 0
    try:
        fixed, undated = fix_dates(files)
    except StepError as e:
        notify(f"{APP_NAME}: failed", f"{e}\n\nNo dates were changed. Details are in the log:\n{log_path}")
        return 1

    log.info("🏁 Finished: %d fixed, %d without a date taken", len(fixed), len(undated))
    if undated:
        shown = "\n".join(p.name for p in undated[:10])
        more = f"\n...and {len(undated) - 10} more" if len(undated) > 10 else ""
        notify(f"{APP_NAME}: {len(undated)} of {len(files)} have no date taken",
               f"{shown}{more}\n\nTheir dates were left as they were. The rest were fixed.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

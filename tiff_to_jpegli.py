#!/usr/bin/env python3
"""TIFF-to-JPEGli: replace TIFF exports with small, high-quality JPEGs (or HEICs / JPEG XLs).

Each TIFF is encoded (JPEG with Google's jpegli, HEIC with libheif/x265, or
JPEG XL with cjxl), gets its metadata and colour profile copied across, is
signed with Content Credentials (C2PA) that chain to any provenance already in
the TIFF, and then replaces the TIFF.

Drop TIFFs (or folders) onto the app, set it as an "Open With" target in
Capture One / Lightroom, or run it from a terminal:

    python tiff_to_jpegli.py [--config FILE] PATH [PATH ...]
    python tiff_to_heif.py   [--config FILE] PATH [PATH ...]
    python tiff_to_jxl.py    [--config FILE] PATH [PATH ...]

Settings are read from a TOML file next to the program with the same name
(TIFF-to-JPEGli.exe -> TIFF-to-JPEGli.toml). See tiff_to_jpegli.example.toml.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import ctypes
import json
import logging
import logging.handlers
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

__version__ = "2.3.1"

APP_NAME = "TIFF-to-JPEGli"  # main() switches this for the HEIF and JXL builds
OS_TYPE = platform.system()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if OS_TYPE == "Windows" else 0
TIFF_SUFFIXES = {".tif", ".tiff"}
ORIGINAL_MODES = {"delete", "recycle", "keep"}
FORMATS = {
    "jpeg": {"extension": ".JPG", "tools": ["magick", "cjpegli", "exiftool"]},
    "heic": {"extension": ".HEIC", "tools": ["magick", "heif-enc", "heif-info", "exiftool"]},
    "jxl": {"extension": ".JXL", "tools": ["magick", "cjxl", "jxlinfo", "exiftool"]},
}
# Reads a finished file back to prove it still opens (c2patool can damage some formats).
READBACK = {"heic": "heif-info", "jxl": "jxlinfo"}

# Running from a terminal -> messages go to the console. Launched from
# Explorer, Capture One or Automator -> there's no console, so use dialogs.
INTERACTIVE = sys.stderr is not None and sys.stderr.isatty()

DEFAULT_CONFIG = {
    "author": "",
    "workers": 0,
    "sharpen": [],
    "jpeg": {
        "small_image_mp": 28,
        "small": {"quality": 87, "subsampling": "444"},
        "large": {"quality": 84, "subsampling": "420"},
    },
    "heic": {
        "quality": 57,
        "bit_depth": "auto",
        "sharp_yuv": True,
    },
    "jxl": {
        # Same split as [jpeg], and matched to its quality (SSIMULACRA 2), so a
        # JXL looks like the JPEG would but is ~25-30% smaller.
        "small_image_mp": 28,
        "small_distance": 1.5,
        "large_distance": 2.3,
        "effort": 7,
    },
    "metadata": {
        # These bodies don't record FocalLengthIn35mmFormat themselves.
        "crop_factors": {"Canon EOS M50": 1.6, "Canon EOS M3": 1.6},
    },
    "c2pa": {
        "enabled": True,
        "required": False,
        "private_key": "",
        "sign_cert": "",
        "alg": "es256",
        "timestamp_url": "",
    },
    "output": {
        "format": "",
        "extension": "",
        "original": "delete",
    },
}
# Tables whose keys are user data rather than settings: replaced, not merged.
FREE_FORM_TABLES = {"crop_factors"}

log = logging.getLogger("tiff_to_jpegli")


class StepError(Exception):
    """A pipeline step failed; the message says which and why."""


class ConfigError(Exception):
    pass


class _FileLog(logging.LoggerAdapter):
    """Prefixes each line with the file name so parallel conversions stay readable."""

    def process(self, msg, kwargs):
        return f"[{self.extra['file']}] {msg}", kwargs


# --------------------------------------------------------------------------
# Setup
# --------------------------------------------------------------------------

def program_path() -> Path:
    # argv[0] rather than __file__, so tiff_to_heif.py finds tiff_to_heif.toml.
    return Path(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]).resolve()


def default_log_path() -> Path:
    if OS_TYPE == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    elif OS_TYPE == "Darwin":
        base = Path.home() / "Library" / "Logs"
    else:
        base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return base / APP_NAME / f"{APP_NAME}.log"


def setup_logging(log_path: Path) -> None:
    if log.handlers:  # already set up (main() called more than once, e.g. in tests)
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Capped at ~6 MB in total instead of growing forever.
    file_handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    log.addHandler(file_handler)
    if INTERACTIVE:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(message)s"))
        console.setLevel(logging.INFO)
        log.addHandler(console)
    log.setLevel(logging.DEBUG)


def merge_config(defaults: dict, overrides: dict, where: str = "") -> dict:
    merged = copy.deepcopy(defaults)
    for key, value in overrides.items():
        name = f"{where}{key}"
        if key not in defaults:
            raise ConfigError(f"Unknown setting '{name}'")
        if isinstance(defaults[key], dict) and key not in FREE_FORM_TABLES:
            if not isinstance(value, dict):
                raise ConfigError(f"'{name}' should be a table, e.g. [{name}]")
            merged[key] = merge_config(defaults[key], value, f"{name}.")
        else:
            merged[key] = value
    return merged


def load_config(path: Path | None, default_format: str = "jpeg") -> tuple[dict, Path | None]:
    """Load settings from `path`, or from <program name>.toml beside the program."""
    explicit = path is not None
    path = path or program_path().with_suffix(".toml")
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if path.is_file():
        try:
            with open(path, "rb") as f:
                cfg = merge_config(DEFAULT_CONFIG, tomllib.load(f))
        except (tomllib.TOMLDecodeError, ConfigError) as e:
            raise ConfigError(f"{path.name}: {e}") from e
    elif explicit:
        raise ConfigError(f"Config file not found: {path}")
    else:
        path = None

    where = f"{path.name}: " if path else ""
    out = cfg["output"]
    out["format"] = (out["format"] or default_format).lower()
    if out["format"] not in FORMATS:
        raise ConfigError(f"{where}output.format must be one of {sorted(FORMATS)}")
    out["extension"] = out["extension"] or FORMATS[out["format"]]["extension"]
    if out["original"] not in ORIGINAL_MODES:
        raise ConfigError(f"{where}output.original must be one of {sorted(ORIGINAL_MODES)}")
    if str(cfg["heic"]["bit_depth"]).lower() not in ("8", "10", "auto"):
        raise ConfigError(f'{where}heic.bit_depth must be 8, 10 or "auto"')
    for key in ("small_distance", "large_distance"):
        if not 0 < float(cfg["jxl"][key]) <= 25:
            raise ConfigError(f"{where}jxl.{key} must be above 0 and at most 25")
    if int(cfg["jxl"]["effort"]) not in range(1, 11):
        raise ConfigError(f"{where}jxl.effort must be 1-10")
    # Key/cert paths are relative to the config file.
    for key in ("private_key", "sign_cert"):
        if cfg["c2pa"][key] and path:
            cfg["c2pa"][key] = str((path.parent / Path(cfg["c2pa"][key]).expanduser()).resolve())
    return cfg, path


def missing_tools(cfg: dict) -> list[str]:
    tools = list(FORMATS[cfg["output"]["format"]]["tools"])
    if cfg["c2pa"]["enabled"]:
        tools.append("c2patool")
    missing = [t for t in tools if shutil.which(t) is None]
    for key in ("private_key", "sign_cert"):
        if cfg["c2pa"]["enabled"] and cfg["c2pa"][key] and not Path(cfg["c2pa"][key]).is_file():
            missing.append(cfg["c2pa"][key])
    return missing


def default_workers() -> int:
    # Each job holds a full-size 16-bit image in memory and ImageMagick is
    # already multi-threaded, so running one job per core just thrashes.
    return min(8, max(1, (os.cpu_count() or 2) // 2))


def notify(title: str, message: str, error: bool = True) -> None:
    (log.error if error else log.info)("%s: %s", title, message)
    if INTERACTIVE:
        return
    try:
        if OS_TYPE == "Windows":
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10 if error else 0x40)
        elif OS_TYPE == "Darwin":
            subprocess.run(["osascript", "-e", "on run argv",
                            "-e", "display alert (item 1 of argv) message (item 2 of argv)",
                            "-e", "end run", title, message], check=False)
    except Exception:
        log.exception("Could not show dialog")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def run(cmd: list, what: str) -> str:
    cmd = [str(c) for c in cmd]
    log.debug("$ %s", subprocess.list2cmdline(cmd))
    result = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
    stdout = result.stdout.decode(errors="replace").strip()
    stderr = result.stderr.decode(errors="replace").strip()
    if result.returncode != 0:
        raise StepError(f"{what} failed (exit {result.returncode}): {stderr or stdout}")
    if stderr:
        log.debug("%s: %s", what, stderr)
    return stdout


def retry(fn, *args, attempts: int = 8, delay: float = 0.25):
    """Call fn, retrying on PermissionError.

    On Windows, Defender, OneDrive, search indexing, thumbnailers and photo
    apps briefly lock files they notice ([WinError 32]); waiting usually works.
    """
    for attempt in range(1, attempts + 1):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == attempts:
                raise
            time.sleep(delay * attempt)


def discard(path: Path) -> None:
    """Delete a temp file now to free disk space; the temp folder cleanup retries later."""
    with contextlib.suppress(OSError):
        retry(path.unlink)


def read_tags(path: Path, tags: list[str]) -> dict:
    out = run(["exiftool", "-j", "-n", *[f"-{t}" for t in tags], path], "ExifTool (read)")
    try:
        return json.loads(out)[0]
    except (ValueError, IndexError):
        return {}


def choose_encoding(megapixels: float | None, jpeg: dict) -> tuple[int, str]:
    """Smaller images get higher quality and full-resolution colour."""
    if megapixels is not None and megapixels < jpeg["small_image_mp"]:
        tier = jpeg["small"]
    else:
        tier = jpeg["large"]
    return int(tier["quality"]), str(tier["subsampling"])


def heic_cicp(profile_description: str | None) -> tuple[int, int]:
    """CICP colour primaries and transfer characteristics for the HEVC stream.

    Colour-managed apps use the embedded ICC profile; these codes are a hint
    for everything else. 2 means "unspecified": the ICC profile says it all.
    """
    desc = (profile_description or "").lower()
    if not desc or "srgb" in desc:
        return 1, 13    # BT.709 primaries, sRGB transfer
    if "dci" not in desc and ("display p3" in desc or "p3-d65" in desc):
        return 12, 13   # P3-D65 primaries, sRGB transfer
    return 2, 2


def heic_bit_depth(setting, profile_description: str | None) -> int:
    """"auto": 8-bit for Display P3, 10-bit for everything else.

    8-bit Display P3 with BT.601 is the iPhone layout, which every decoder
    tested gets exactly right. libheif-based viewers such as XnView tint 10-bit
    files slightly green when reducing them to 8 bits for display. Other 8-bit
    profiles aren't safe, though: Windows then guesses the YCbCr matrix wrongly.
    """
    if str(setting).lower() == "auto":
        return 8 if heic_cicp(profile_description)[0] == 12 else 10
    return int(setting)


def equivalent_focal_length(model, focal_length, crop_factors: dict) -> int | None:
    factor = crop_factors.get(str(model or "").strip())
    if not factor or focal_length in (None, ""):
        return None
    try:
        return round(float(focal_length) * float(factor))
    except (TypeError, ValueError):
        return None


def looks_complete(path: Path, fmt: str) -> bool:
    """Cheap structural check before the TIFF is thrown away."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        if fmt == "jpeg":
            if size < 4:
                return False
            start = f.read(2)
            f.seek(-2, os.SEEK_END)
            return start == b"\xff\xd8" and f.read(2) == b"\xff\xd9"
        if fmt == "jxl" and f.read(2) == b"\xff\x0a":
            return size > 16  # bare codestream, no boxes to check; the read-back covers it
        # HEIC, or JPEG XL in its container: ISO BMFF boxes, starting with
        # ftyp / "JXL ", that add up exactly to the file size.
        first = b"ftyp" if fmt == "heic" else b"JXL "
        pos = 0
        while pos < size:
            f.seek(pos)
            header = f.read(16)
            if len(header) < 8 or (pos == 0 and header[4:8] != first):
                return False
            box = int.from_bytes(header[:4], "big")
            if box == 1:
                box = int.from_bytes(header[8:16], "big")
            elif box == 0:
                box = size - pos
            if box < 8:
                return False
            pos += box
        return pos == size > 0


def place(src: Path, dst: Path) -> None:
    """Copy the finished file next to dst, then swap it in in one step.

    Viewers and Capture One never see a half-written file, and an existing
    output is only replaced once the new one is complete.
    """
    staged = dst.with_name(f".{dst.name}.part")
    shutil.copyfile(src, staged)
    try:
        retry(os.replace, staged, dst)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def copy_acl(source: Path, dest: Path, flog) -> None:
    """Make dest inherit NTFS permissions like source.

    Files produced by the toolchain can end up with a Protected DACL, which
    silently drops the parent folder's inherited permissions. PowerShell's
    Set-Acl can't fix this across files without SeSecurityPrivilege, so use
    icacls, which performs the same toggle as a normal DACL-only operation.
    """
    if OS_TYPE != "Windows":
        return
    try:
        # Re-enable inheritance so dest picks up the parent folder's permissions.
        run(["icacls", dest, "/inheritance:e"], "icacls")
        # Re-apply any explicit (non-inherited) permissions from the source.
        for line in run(["icacls", source], "icacls").splitlines():
            line = line.strip()
            if line.startswith(str(source)):
                line = line[len(str(source)):].strip()
            if not line or "(I)" in line or ":" not in line or "processed" in line.lower():
                continue
            run(["icacls", dest, "/grant", line], "icacls")
    except StepError as e:
        flog.warning("⚠️ Could not copy NTFS permissions: %s", e)


def send_to_trash(path: Path) -> None:
    if OS_TYPE == "Windows":
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                        ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 0x4, 0x10, 0x40, 0x400
        op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=str(path) + "\0",  # list must be double-NUL terminated
                             fFlags=FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI)
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc or op.fAnyOperationsAborted:
            raise OSError(f"Recycle Bin move failed (code {rc:#x})")
    elif OS_TYPE == "Darwin":
        result = subprocess.run(["osascript", "-e", "on run argv",
                                 "-e", 'tell application "Finder" to delete (POSIX file (item 1 of argv))',
                                 "-e", "end run", str(path)], capture_output=True)
        if result.returncode != 0:
            raise OSError(result.stderr.decode(errors="replace").strip())
    else:
        raise OSError("moving to the trash isn't supported on this platform")


def set_creation_time(path: Path, timestamp: float) -> None:
    """macOS: set a file's created date with setattrlist(2).

    ExifTool writes FileCreateDate on macOS by running /usr/bin/setfile, which
    only works with Apple's command-line developer tools installed (otherwise
    it pops up an "install the tools?" dialog every time). This needs nothing.
    """

    class AttrList(ctypes.Structure):
        _fields_ = [("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16),
                    ("commonattr", ctypes.c_uint32), ("volattr", ctypes.c_uint32),
                    ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32),
                    ("forkattr", ctypes.c_uint32)]

    class Timespec(ctypes.Structure):
        _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]

    ATTR_BIT_MAP_COUNT, ATTR_CMN_CRTIME, FSOPT_NOFOLLOW = 5, 0x200, 1
    libc = ctypes.CDLL("libc.dylib", use_errno=True)
    attrs = AttrList(bitmapcount=ATTR_BIT_MAP_COUNT, commonattr=ATTR_CMN_CRTIME)
    seconds = int(timestamp // 1)
    when = Timespec(seconds, int((timestamp - seconds) * 1e9))
    if libc.setattrlist(os.fsencode(path), ctypes.byref(attrs), ctypes.byref(when),
                        ctypes.c_size_t(ctypes.sizeof(when)), ctypes.c_ulong(FSOPT_NOFOLLOW)) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(path))


# ExifTool tags that copy the date taken to the file's dates. On macOS the
# created date is set by sync_creation_dates() instead (see set_creation_time).
FILE_DATE_ARGS = ["-FileModifyDate<DateTimeOriginal"]
if OS_TYPE != "Darwin":
    FILE_DATE_ARGS.append("-FileCreateDate<DateTimeOriginal")


def sync_creation_dates(paths: list[Path]) -> None:
    """macOS: make each file's created date match its (just set) modified date."""
    if OS_TYPE != "Darwin":
        return
    for path in paths:
        try:
            set_creation_time(path, path.stat().st_mtime)
        except OSError as e:  # e.g. a file system without creation dates
            log.warning("[%s] ⚠️ Could not set the created date: %s", path.name, e)


def dispose_original(tiff: Path, mode: str, flog) -> None:
    if mode == "keep":
        return
    try:
        if mode == "recycle":
            retry(send_to_trash, tiff)
            flog.info("🗑️ Original TIFF moved to the Recycle Bin")
        else:
            retry(tiff.unlink)
            flog.info("🗑️ Original TIFF deleted")
    except OSError as e:
        flog.warning("⚠️ Could not remove the original TIFF: %s", e)


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

def sharpen_args(cfg: dict) -> list[str]:
    args = []
    for mask in cfg["sharpen"]:
        args += ["-unsharp", mask]
    return args


def encode_jpeg(tiff: Path, dest: Path, megapixels: float | None, metadata: list,
                cfg: dict, work: Path, flog) -> None:
    # First page of the TIFF -> 16-bit PNM (alpha dropped; jpegli can't use it)
    pnm = work / "image.pnm"
    run(["magick", f"{tiff}[0]", "-alpha", "off", *sharpen_args(cfg), pnm], "ImageMagick")

    quality, subsampling = choose_encoding(megapixels, cfg["jpeg"])
    mp = f"{megapixels:.1f} MP" if megapixels is not None else "unknown size"
    flog.info("⚙️ Encoding with jpegli (%s -> q%d, %s)...", mp, quality, subsampling)
    run(["cjpegli", pnm, dest, "-q", quality, f"--chroma_subsampling={subsampling}"], "cjpegli")
    discard(pnm)  # ~100-250 MB

    flog.info("📝 Copying metadata...")
    run(["exiftool", *metadata, "-overwrite_original", dest], "ExifTool (copy metadata)")


def png_with_metadata(tiff: Path, png: Path, gray: bool, metadata: list, cfg: dict, flog,
                      bits: int = 16) -> None:
    """First page of the TIFF -> RGB PNG (16-bit, or 8-bit for 8-bit HEICs: libheif
    1.21+ only takes an 8-bit HEIC from an 8-bit PNG) carrying the TIFF's ICC profile, EXIF and XMP.

    heif-enc and cjxl copy all three from the PNG into their output. Editing
    the HEIC/JXL afterwards isn't an option: ExifTool can't write JPEG XL, and
    c2patool 0.9 corrupts HEICs that ExifTool has edited.
    """
    magick = ["magick", f"{tiff}[0]", "-alpha", "off"]
    if gray:
        magick += ["+profile", "icc"]  # a grey profile can't describe the RGB data written here
    magick += [*sharpen_args(cfg), "-define", "png:exclude-chunks=sRGB,gAMA,cHRM",
               "-define", "png:compression-level=1",
               f"{'PNG24' if bits == 8 else 'PNG48'}:{png}"]  # always 8 / 16-bit RGB
    run(magick, "ImageMagick")
    flog.info("📝 Copying metadata...")
    run(["exiftool", *metadata, "-overwrite_original", png], "ExifTool (copy metadata)")


def encode_heic(tiff: Path, dest: Path, profile: str | None, gray: bool, metadata: list,
                cfg: dict, work: Path, flog) -> None:
    """Encode the way iPhones lay out their HEICs, which every reader handles.

    * The TIFF's ICC profile in a single colour box. Writing a second (nclx)
      box as well confuses some readers.
    * YCbCr with the BT.601 matrix at full range. Windows' HEIF decoder
      ignores the signalled matrix in 8-bit files and guesses one from the
      ICC profile; BT.601 is its guess for Display P3.
    * 8-bit for Display P3 and 10-bit otherwise (see heic_bit_depth).
    """
    heic = cfg["heic"]
    profile = None if gray else profile
    primaries, transfer = heic_cicp(profile)
    bit_depth = heic_bit_depth(heic["bit_depth"], profile)

    png = work / "image.png"
    png_with_metadata(tiff, png, gray, metadata, cfg, flog, bits=8 if bit_depth == 8 else 16)
    flog.info("⚙️ Encoding HEIC (q%d, %d-bit, 4:2:0, %s)...", int(heic["quality"]),
              bit_depth, profile or "no ICC profile")
    # 8-bit comes from the 8-bit PNG itself: libheif 1.21+ only accepts -b 9-16.
    depth_args = [] if bit_depth == 8 else ["-b", bit_depth]
    cmd = ["heif-enc", "-q", int(heic["quality"]), *depth_args,
           "--matrix_coefficients", 6, "--colour_primaries", primaries,
           "--transfer_characteristic", transfer, "--full_range_flag", 1]
    if heic["sharp_yuv"]:
        cmd += ["-C", "sharp-yuv"]  # crisper colour edges with 4:2:0
    run(cmd + ["-o", dest, png], "heif-enc")
    discard(png)


def encode_jxl(tiff: Path, dest: Path, megapixels: float | None, profile: str | None, gray: bool,
               metadata: list, cfg: dict, work: Path, flog) -> None:
    """Lossy JPEG XL. cjxl stores sRGB and Display P3 as built-in colour
    spaces and anything else as the ICC profile, and keeps the full 16-bit
    precision of the PNG."""
    png = work / "image.png"
    png_with_metadata(tiff, png, gray, metadata, cfg, flog)

    jxl = cfg["jxl"]
    small = megapixels is not None and megapixels < jxl["small_image_mp"]
    distance = float(jxl["small_distance"] if small else jxl["large_distance"])
    mp = f"{megapixels:.1f} MP" if megapixels is not None else "unknown size"
    flog.info("⚙️ Encoding JPEG XL (%s -> distance %s, effort %d, %s)...", mp, distance,
              int(jxl["effort"]), profile or "no ICC profile")
    run(["cjxl", png, dest, "-d", distance, "-e", int(jxl["effort"])], "cjxl")
    discard(png)


def build_manifest(title: str, cfg: dict) -> dict:
    manifest = {
        "claim_generator": f"{APP_NAME}/{__version__}",  # c2patool 0.9
        # c2patool 0.2x ignores claim_generator and would name only itself.
        "claim_generator_info": [{"name": APP_NAME, "version": __version__}],
        "title": title,
        "assertions": [
            {"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.converted"}]}},
        ],
    }
    if cfg["author"]:
        manifest["assertions"].append({
            "label": "stds.schema-org.CreativeWork",
            "data": {
                "@context": "https://schema.org",
                "@type": "CreativeWork",
                "author": [{"@type": "Person", "name": cfg["author"]}],
            },
        })
    c2pa = cfg["c2pa"]
    if c2pa["private_key"] and c2pa["sign_cert"]:
        manifest.update(private_key=c2pa["private_key"], sign_cert=c2pa["sign_cert"], alg=c2pa["alg"])
    if c2pa["timestamp_url"]:
        manifest["ta_url"] = c2pa["timestamp_url"]
    return manifest


def sign(encoded: Path, tiff: Path, title: str, cfg: dict, work: Path, flog) -> Path:
    """Add Content Credentials, using the TIFF (and any C2PA history in it) as the parent."""
    flog.info("🔒 Signing Content Credentials...")
    manifest = work / "manifest.json"
    manifest.write_text(json.dumps(build_manifest(title, cfg)), encoding="utf-8")
    signed = work / f"signed{encoded.suffix}"
    fmt = cfg["output"]["format"]
    try:
        run(["c2patool", encoded, "-m", manifest, "-p", tiff, "-o", signed, "--force"], "c2patool")
        # For formats it can't embed into (JPEG XL in c2patool 0.9), c2patool
        # copies the file unchanged and writes a .c2pa sidecar instead.
        if signed.with_suffix(".c2pa").exists() or signed.read_bytes() == encoded.read_bytes():
            raise StepError(f"this c2patool can't embed Content Credentials in {encoded.suffix} files")
        if fmt in READBACK:
            run([READBACK[fmt], signed], f"Reading back the signed {encoded.suffix}")
        return signed
    except StepError as e:
        if cfg["c2pa"]["required"]:
            raise
        flog.warning("⚠️ Signing failed, keeping the unsigned file: %s", e)
        return encoded


def convert(tiff: Path, cfg: dict) -> Path:
    """Convert one TIFF and return the output's path. Raises StepError on failure."""
    flog = _FileLog(log, {"file": tiff.name})
    fmt = cfg["output"]["format"]
    out = tiff.with_suffix(cfg["output"]["extension"])
    flog.info("🔄 Converting %s", tiff)

    tags = read_tags(tiff, ["ImageWidth", "ImageHeight", "Model", "FocalLength",
                            "ProfileDescription", "SamplesPerPixel"])
    try:
        megapixels = float(tags["ImageWidth"]) * float(tags["ImageHeight"]) / 1_000_000
    except (KeyError, TypeError, ValueError):
        megapixels = None
    gray = str(tags.get("SamplesPerPixel", 3)) in ("1", "2")

    # Metadata + colour profile (and 35mm-equivalent focal length if needed)
    metadata = ["-TagsFromFile", tiff, "-all:all"]
    if not (gray and fmt != "jpeg"):  # HEIC/JXL go through an RGB PNG, so a grey profile won't fit
        metadata.append("-icc_profile")
    focal_35mm = equivalent_focal_length(tags.get("Model"), tags.get("FocalLength"),
                                         cfg["metadata"]["crop_factors"])
    if focal_35mm:
        flog.info("🔭 %s: setting 35mm-equivalent focal length to %d mm", tags["Model"], focal_35mm)
        metadata.append(f"-FocalLengthIn35mmFormat={focal_35mm}")

    # Work in a private temp folder rather than next to the TIFF, so OneDrive,
    # Capture One and antivirus don't grab (and lock) the intermediate files.
    with tempfile.TemporaryDirectory(prefix="tiff2jpegli-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        encoded = work / out.name
        profile = tags.get("ProfileDescription")
        if fmt == "jpeg":
            encode_jpeg(tiff, encoded, megapixels, metadata, cfg, work, flog)
        elif fmt == "heic":
            encode_heic(tiff, encoded, profile, gray, metadata, cfg, work, flog)
        else:
            encode_jxl(tiff, encoded, megapixels, profile, gray, metadata, cfg, work, flog)

        # Content Credentials. This must be the last change to the file's
        # contents: editing it afterwards would break the signature.
        if cfg["c2pa"]["enabled"]:
            encoded = sign(encoded, tiff, out.name, cfg, work, flog)

        if not looks_complete(encoded, fmt):
            raise StepError(f"the finished {out.suffix} looks truncated")
        place(encoded, out)

    # File-system only from here on (doesn't touch the bytes, so the signature stays valid).
    try:
        run(["exiftool", *FILE_DATE_ARGS, "-overwrite_original", out], "ExifTool (file dates)")
        sync_creation_dates([out])
    except StepError as e:
        flog.warning("⚠️ Could not set file dates: %s", e)
    copy_acl(tiff, out, flog)

    dispose_original(tiff, cfg["output"]["original"], flog)
    flog.info("✅ Done: %s (%.1f KB)", out.name, out.stat().st_size / 1024)
    return out


def convert_safely(tiff: Path, cfg: dict) -> bool:
    try:
        convert(tiff, cfg)
        return True
    except StepError as e:
        log.error("[%s] ❌ %s. The TIFF was left untouched.", tiff.name, e)
    except Exception:
        log.exception("[%s] ❌ Unexpected error. The TIFF was left untouched.", tiff.name)
    return False


def collect_tiffs(paths: list[Path], suffixes: set[str] = TIFF_SUFFIXES) -> list[Path]:
    """Expand folders, skip other file types and hidden files, and drop duplicates."""
    found = []
    for path in paths:
        path = path.expanduser()
        if path.is_dir():
            found += sorted(p for p in path.rglob("*") if p.suffix.lower() in suffixes and p.is_file())
        elif path.is_file() and path.suffix.lower() in suffixes:
            found.append(path)
        else:
            log.info("Skipping %s (not a supported file type)", path)
    unique = {}
    for p in found:
        if not p.name.startswith("."):  # temp files, macOS "._" sidecars
            p = p.resolve()
            unique.setdefault(os.path.normcase(p), p)
    return list(unique.values())


def main(argv: list[str] | None = None, app_name: str = "TIFF-to-JPEGli",
         default_format: str = "jpeg") -> int:
    global APP_NAME
    APP_NAME = app_name

    parser = argparse.ArgumentParser(prog=APP_NAME, description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", type=Path, help="TIFF files or folders")
    parser.add_argument("--config", type=Path, help="settings file (default: <program>.toml beside the program)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    log_path = default_log_path()
    setup_logging(log_path)
    log.info("🚀 %s %s started with %s", APP_NAME, __version__, [str(p) for p in args.paths])

    try:
        cfg, cfg_path = load_config(args.config, default_format)
    except ConfigError as e:
        notify(f"{APP_NAME}: settings problem", str(e))
        return 2
    log.debug("Settings: %s", cfg_path or "built-in defaults")

    missing = missing_tools(cfg)
    if missing:
        notify(f"{APP_NAME}: missing tools", "Please install or fix: " + ", ".join(missing))
        return 1

    if not args.paths:
        notify(APP_NAME, "Drop TIFF files or folders onto this app, or set it as an "
               "'Open With' app in Capture One or Lightroom.\n\n"
               f"Settings: {cfg_path or program_path().with_suffix('.toml')}\nLog: {log_path}", error=False)
        return 0

    tiffs = collect_tiffs(args.paths)
    if not tiffs:
        log.info("No TIFF files to convert")
        return 0
    if cfg["c2pa"]["enabled"] and not cfg["c2pa"]["private_key"]:
        log.info("No signing key configured: Content Credentials use c2patool's built-in test certificate")

    workers = int(cfg["workers"]) or default_workers()
    with ThreadPoolExecutor(max_workers=min(workers, len(tiffs))) as pool:
        results = list(pool.map(lambda t: convert_safely(t, cfg), tiffs))

    failed = [t.name for t, ok in zip(tiffs, results) if not ok]
    log.info("🏁 Finished: %d converted, %d failed", len(tiffs) - len(failed), len(failed))
    if failed:
        shown = "\n".join(failed[:10]) + (f"\n...and {len(failed) - 10} more" if len(failed) > 10 else "")
        notify(f"{APP_NAME}: {len(failed)} of {len(tiffs)} failed",
               f"{shown}\n\nThe TIFFs were left untouched. Details are in the log:\n{log_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""TIFF-to-JPEGli: replace TIFF exports with small, high-quality JPEGs.

Each TIFF is encoded with Google's jpegli encoder, gets its metadata and
colour profile copied across, is signed with Content Credentials (C2PA) that
chain to any provenance already in the TIFF, and then replaces the TIFF.

Drop TIFFs (or folders) onto the app, set it as an "Open With" target in
Capture One / Lightroom, or run it from a terminal:

    python tiff_to_jpegli.py [--config FILE] PATH [PATH ...]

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

__version__ = "2.0.0"

APP_NAME = "TIFF-to-JPEGli"
OS_TYPE = platform.system()
NO_WINDOW = subprocess.CREATE_NO_WINDOW if OS_TYPE == "Windows" else 0
TIFF_SUFFIXES = {".tif", ".tiff"}
ORIGINAL_MODES = {"delete", "recycle", "keep"}

# Running from a terminal -> messages go to the console. Launched from
# Explorer, Capture One or Automator -> there's no console, so use dialogs.
INTERACTIVE = sys.stderr is not None and sys.stderr.isatty()

DEFAULT_CONFIG = {
    "author": "",
    "workers": 0,
    "encoding": {
        "small_image_mp": 28,
        "small": {"quality": 87, "subsampling": "444"},
        "large": {"quality": 84, "subsampling": "420"},
        "unsharp": [],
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
        "extension": ".JPG",
        "original": "delete",
    },
}
# Tables whose keys are user data rather than settings: replaced, not merged.
FREE_FORM_TABLES = {"crop_factors"}

log = logging.getLogger(APP_NAME)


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
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()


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


def load_config(path: Path | None) -> tuple[dict, Path | None]:
    """Load settings from `path`, or from <program name>.toml beside the program."""
    explicit = path is not None
    path = path or program_path().with_suffix(".toml")
    if not path.is_file():
        if explicit:
            raise ConfigError(f"Config file not found: {path}")
        return copy.deepcopy(DEFAULT_CONFIG), None
    try:
        with open(path, "rb") as f:
            cfg = merge_config(DEFAULT_CONFIG, tomllib.load(f))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path.name}: {e}") from e
    except ConfigError as e:
        raise ConfigError(f"{path.name}: {e}") from e

    if cfg["output"]["original"] not in ORIGINAL_MODES:
        raise ConfigError(f"{path.name}: output.original must be one of {sorted(ORIGINAL_MODES)}")
    # Key/cert paths are relative to the config file.
    for key in ("private_key", "sign_cert"):
        if cfg["c2pa"][key]:
            cfg["c2pa"][key] = str((path.parent / Path(cfg["c2pa"][key]).expanduser()).resolve())
    return cfg, path


def missing_tools(cfg: dict) -> list[str]:
    tools = ["magick", "cjpegli", "exiftool"]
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


def read_tags(path: Path, tags: list[str]) -> dict:
    out = run(["exiftool", "-j", "-n", *[f"-{t}" for t in tags], path], "ExifTool (read)")
    try:
        return json.loads(out)[0]
    except (ValueError, IndexError):
        return {}


def choose_encoding(megapixels: float | None, enc: dict) -> tuple[int, str]:
    """Smaller images get higher quality and full-resolution colour."""
    if megapixels is not None and megapixels < enc["small_image_mp"]:
        tier = enc["small"]
    else:
        tier = enc["large"]
    return int(tier["quality"]), str(tier["subsampling"])


def equivalent_focal_length(model, focal_length, crop_factors: dict) -> int | None:
    factor = crop_factors.get(str(model or "").strip())
    if not factor or focal_length in (None, ""):
        return None
    try:
        return round(float(focal_length) * float(factor))
    except (TypeError, ValueError):
        return None


def looks_like_complete_jpeg(path: Path) -> bool:
    size = path.stat().st_size
    if size < 4:
        return False
    with open(path, "rb") as f:
        start = f.read(2)
        f.seek(-2, os.SEEK_END)
        end = f.read(2)
    return start == b"\xff\xd8" and end == b"\xff\xd9"


def place(src: Path, dst: Path) -> None:
    """Copy the finished file next to dst, then swap it in in one step.

    Viewers and Capture One never see a half-written JPEG, and an existing
    JPEG is only replaced once the new one is complete.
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

def build_manifest(title: str, cfg: dict) -> dict:
    manifest = {
        "claim_generator": f"{APP_NAME}/{__version__}",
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


def sign(jpg: Path, tiff: Path, title: str, cfg: dict, work: Path, flog) -> Path:
    """Add Content Credentials, using the TIFF (and any C2PA history in it) as the parent."""
    flog.info("🔒 Signing Content Credentials...")
    manifest = work / "manifest.json"
    manifest.write_text(json.dumps(build_manifest(title, cfg)), encoding="utf-8")
    signed = work / f"signed{jpg.suffix}"
    try:
        run(["c2patool", jpg, "-m", manifest, "-p", tiff, "-o", signed, "--force"], "c2patool")
        return signed
    except StepError as e:
        if cfg["c2pa"]["required"]:
            raise
        flog.warning("⚠️ Signing failed, keeping the unsigned JPEG: %s", e)
        return jpg


def convert(tiff: Path, cfg: dict) -> Path:
    """Convert one TIFF and return the JPEG's path. Raises StepError on failure."""
    flog = _FileLog(log, {"file": tiff.name})
    enc = cfg["encoding"]
    out = tiff.with_suffix(cfg["output"]["extension"])
    flog.info("🔄 Converting %s", tiff)

    tags = read_tags(tiff, ["ImageWidth", "ImageHeight", "Model", "FocalLength"])
    try:
        megapixels = float(tags["ImageWidth"]) * float(tags["ImageHeight"]) / 1_000_000
    except (KeyError, TypeError, ValueError):
        megapixels = None
    quality, subsampling = choose_encoding(megapixels, enc)
    focal_35mm = equivalent_focal_length(tags.get("Model"), tags.get("FocalLength"),
                                         cfg["metadata"]["crop_factors"])

    # Work in a private temp folder rather than next to the TIFF, so OneDrive,
    # Capture One and antivirus don't grab (and lock) the intermediate files.
    with tempfile.TemporaryDirectory(prefix="tiff2jpegli-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        pnm = work / "image.pnm"
        jpg = work / out.name

        # 1. First page of the TIFF -> 16-bit PNM (alpha dropped; jpegli can't use it)
        magick = ["magick", f"{tiff}[0]", "-alpha", "off"]
        for mask in enc["unsharp"]:
            magick += ["-unsharp", mask]
        run(magick + [pnm], "ImageMagick")

        # 2. Encode
        mp = f"{megapixels:.1f} MP" if megapixels is not None else "unknown size"
        flog.info("⚙️ Encoding with jpegli (%s -> q%d, %s)...", mp, quality, subsampling)
        run(["cjpegli", pnm, jpg, "-q", quality, f"--chroma_subsampling={subsampling}"], "cjpegli")
        with contextlib.suppress(OSError):  # frees ~100-250 MB now; cleanup retries later
            retry(pnm.unlink)

        # 3. Metadata + colour profile (and 35mm-equivalent focal length if needed)
        flog.info("📝 Copying metadata...")
        cmd = ["exiftool", "-TagsFromFile", tiff, "-all:all", "-icc_profile"]
        if focal_35mm:
            flog.info("🔭 %s: setting 35mm-equivalent focal length to %d mm", tags["Model"], focal_35mm)
            cmd.append(f"-FocalLengthIn35mmFormat={focal_35mm}")
        run(cmd + ["-overwrite_original", jpg], "ExifTool (copy metadata)")

        # 4. Content Credentials. This must be the last change to the file's
        #    contents: editing the JPEG afterwards would break the signature.
        if cfg["c2pa"]["enabled"]:
            jpg = sign(jpg, tiff, out.name, cfg, work, flog)

        if not looks_like_complete_jpeg(jpg):
            raise StepError("the finished JPEG looks truncated")
        place(jpg, out)

    # 5. File-system only from here on (doesn't touch the bytes, so the signature stays valid).
    try:
        run(["exiftool", "-FileCreateDate<DateTimeOriginal", "-FileModifyDate<DateTimeOriginal",
             "-overwrite_original", out], "ExifTool (file dates)")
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


def collect_tiffs(paths: list[Path]) -> list[Path]:
    """Expand folders, skip non-TIFFs and hidden files, and drop duplicates."""
    found = []
    for path in paths:
        path = path.expanduser()
        if path.is_dir():
            found += sorted(p for p in path.rglob("*") if p.suffix.lower() in TIFF_SUFFIXES and p.is_file())
        elif path.is_file() and path.suffix.lower() in TIFF_SUFFIXES:
            found.append(path)
        else:
            log.info("Skipping %s (not a TIFF)", path)
    unique = {}
    for p in found:
        if not p.name.startswith("."):  # temp files, macOS "._" sidecars
            p = p.resolve()
            unique.setdefault(os.path.normcase(p), p)
    return list(unique.values())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME, description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", type=Path, help="TIFF files or folders")
    parser.add_argument("--config", type=Path, help="settings file (default: <program>.toml beside the program)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    log_path = default_log_path()
    setup_logging(log_path)
    log.info("🚀 %s %s started with %s", APP_NAME, __version__, [str(p) for p in args.paths])

    try:
        cfg, cfg_path = load_config(args.config)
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

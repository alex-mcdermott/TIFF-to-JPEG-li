"""Tests for tiff_to_jpegli.

The unit tests run anywhere. The end-to-end tests need ImageMagick, cjpegli,
ExifTool and c2patool on PATH and are skipped otherwise.
"""

import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tiff_to_jpegli as t  # noqa: E402

HAVE_TOOLS = all(shutil.which(x) for x in ["magick", "cjpegli", "exiftool", "c2patool"])
needs_tools = pytest.mark.skipif(not HAVE_TOOLS, reason="magick/cjpegli/exiftool/c2patool not on PATH")


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    """Report problems in the test output instead of popping up message boxes."""
    monkeypatch.setattr(t, "INTERACTIVE", True)


# ---------------------------------------------------------------- unit tests

def test_choose_encoding_by_size():
    enc = t.DEFAULT_CONFIG["encoding"]
    assert t.choose_encoding(24.0, enc) == (87, "444")
    assert t.choose_encoding(40.2, enc) == (84, "420")
    assert t.choose_encoding(None, enc) == (84, "420")


@pytest.mark.parametrize("model, focal, expected", [
    ("Canon EOS M50", 32, 51),
    ("Canon EOS M3", "15.0", 24),
    ("X-T5", 23, None),
    ("Canon EOS M50", None, None),
    (None, 50, None),
])
def test_equivalent_focal_length(model, focal, expected):
    crop = t.DEFAULT_CONFIG["metadata"]["crop_factors"]
    assert t.equivalent_focal_length(model, focal, crop) == expected


def test_merge_config_overrides_and_rejects_typos():
    cfg = t.merge_config(t.DEFAULT_CONFIG, {"author": "A", "encoding": {"small": {"quality": 90}}})
    assert cfg["author"] == "A"
    assert cfg["encoding"]["small"] == {"quality": 90, "subsampling": "444"}
    assert cfg["encoding"]["large"]["quality"] == 84
    with pytest.raises(t.ConfigError, match="encoding.smal"):
        t.merge_config(t.DEFAULT_CONFIG, {"encoding": {"smal": {}}})


def test_crop_factors_replace_rather_than_merge():
    cfg = t.merge_config(t.DEFAULT_CONFIG, {"metadata": {"crop_factors": {"ILCE-6000": 1.5}}})
    assert cfg["metadata"]["crop_factors"] == {"ILCE-6000": 1.5}


def test_load_config_resolves_key_paths(tmp_path):
    (tmp_path / "keys").mkdir()
    path = tmp_path / "settings.toml"
    path.write_text('[c2pa]\nprivate_key = "keys/me.key"\nsign_cert = "keys/me.pem"\n', encoding="utf-8")
    cfg, used = t.load_config(path)
    assert used == path
    assert Path(cfg["c2pa"]["private_key"]) == (tmp_path / "keys" / "me.key").resolve()


def test_example_config_matches_defaults():
    example = Path(__file__).resolve().parents[1] / "tiff_to_jpegli.example.toml"
    cfg, _ = t.load_config(example)
    assert cfg == t.DEFAULT_CONFIG


def test_load_config_rejects_bad_original_mode(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text('[output]\noriginal = "bin"\n', encoding="utf-8")
    with pytest.raises(t.ConfigError, match="output.original"):
        t.load_config(path)


def test_manifest_author_and_signing_key():
    cfg = t.merge_config(t.DEFAULT_CONFIG, {"author": "Jo Bloggs",
                                            "c2pa": {"private_key": "k", "sign_cert": "c"}})
    manifest = t.build_manifest("photo.JPG", cfg)
    assert manifest["title"] == "photo.JPG"
    assert manifest["private_key"] == "k" and manifest["alg"] == "es256"
    assert "Jo Bloggs" in json.dumps(manifest)
    assert "author" not in json.dumps(t.build_manifest("p.JPG", t.DEFAULT_CONFIG))


def test_collect_tiffs_expands_folders_and_dedupes(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ["a.tif", "sub/b.TIFF", "c.jpg", "._a.tif", ".temp_x.tif"]:
        (tmp_path / name).write_bytes(b"x")
    found = t.collect_tiffs([tmp_path, tmp_path / "a.tif"])
    assert sorted(p.name for p in found) == ["a.tif", "b.TIFF"]


def test_retry_waits_out_a_temporary_lock():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("locked")
        return "ok"

    assert t.retry(flaky, delay=0.01) == "ok"
    assert len(calls) == 3


def test_looks_like_complete_jpeg(tmp_path):
    good, bad = tmp_path / "good.jpg", tmp_path / "bad.jpg"
    good.write_bytes(b"\xff\xd8" + b"data" + b"\xff\xd9")
    bad.write_bytes(b"\xff\xd8" + b"data")
    assert t.looks_like_complete_jpeg(good)
    assert not t.looks_like_complete_jpeg(bad)


# ----------------------------------------------------------- end-to-end tests

def make_tiff(path: Path, size="600x400", model="Canon EOS M50", extra=()):
    subprocess.run(["magick", "-size", size, "gradient:red-blue", *extra, "-depth", "16", str(path)], check=True)
    subprocess.run(["exiftool", "-q", "-overwrite_original", f"-Model={model}", "-FocalLength=32",
                    "-DateTimeOriginal=2024:05:06 07:08:09", str(path)], check=True)
    return path


def c2pa_report(path: Path) -> dict:
    out = subprocess.run(["c2patool", str(path)], capture_output=True, check=True).stdout
    report = json.loads(out)
    return report["manifests"][report["active_manifest"]]


def write_config(tmp_path: Path, text: str) -> Path:
    cfg = tmp_path / "settings.toml"
    cfg.write_text(text, encoding="utf-8")
    return cfg


@needs_tools
def test_converts_tiff_to_signed_jpeg(tmp_path):
    tiff = make_tiff(tmp_path / "photo.tif")
    cfg = write_config(tmp_path, 'author = "Jo Bloggs"\n')
    assert t.main(["--config", str(cfg), str(tiff)]) == 0

    jpg = tmp_path / "photo.JPG"
    assert jpg.exists() and not tiff.exists()
    tags = json.loads(subprocess.run(["exiftool", "-j", "-n", "-Model", "-FocalLengthIn35mmFormat",
                                      "-DateTimeOriginal", str(jpg)], capture_output=True).stdout)[0]
    assert tags["Model"] == "Canon EOS M50"
    assert tags["FocalLengthIn35mmFormat"] == 51
    assert tags["DateTimeOriginal"] == "2024:05:06 07:08:09"

    manifest = c2pa_report(jpg)
    assert manifest["title"] == "photo.JPG"
    assert [i["title"] for i in manifest["ingredients"]] == ["photo.tif"]
    assert "Jo Bloggs" in json.dumps(manifest)
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


@needs_tools
@pytest.mark.parametrize("extra", [["-colorspace", "Gray"], ["-alpha", "set"]], ids=["gray", "alpha"])
def test_handles_gray_and_alpha_tiffs(tmp_path, extra):
    tiff = make_tiff(tmp_path / "odd.tif", extra=extra)
    cfg = write_config(tmp_path, '[output]\noriginal = "keep"\n')
    assert t.main(["--config", str(cfg), str(tiff)]) == 0
    assert (tmp_path / "odd.JPG").exists() and tiff.exists()


@needs_tools
def test_broken_tiff_is_left_alone(tmp_path):
    tiff = tmp_path / "broken.tif"
    tiff.write_bytes(b"II*\x00garbage")
    assert t.main(["--config", str(write_config(tmp_path, "")), str(tiff)]) == 1
    assert tiff.exists() and not (tmp_path / "broken.JPG").exists()


@needs_tools
def test_failed_required_signature_keeps_tiff(tmp_path):
    # c2patool rejects self-signed certificates, which makes signing fail.
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-nodes", "-keyout", str(tmp_path / "k.pem"), "-out", str(tmp_path / "c.pem"),
                    "-days", "1", "-subj", "/CN=self"], check=True, capture_output=True)
    tiff = make_tiff(tmp_path / "photo.tif")
    base = '[c2pa]\nprivate_key = "k.pem"\nsign_cert = "c.pem"\n'

    assert t.main(["--config", str(write_config(tmp_path, base + "required = true\n")), str(tiff)]) == 1
    assert tiff.exists() and not (tmp_path / "photo.JPG").exists()

    assert t.main(["--config", str(write_config(tmp_path, base)), str(tiff)]) == 0
    assert (tmp_path / "photo.JPG").exists() and not tiff.exists()


@needs_tools
def test_replaces_jpeg_that_is_briefly_locked(tmp_path):
    tiff = make_tiff(tmp_path / "photo.tif")
    jpg = tmp_path / "photo.JPG"
    jpg.write_bytes(b"old")
    held = open(jpg, "rb")  # on Windows this blocks replacing the file
    threading.Thread(target=lambda: (time.sleep(1.5), held.close())).start()
    assert t.main(["--config", str(write_config(tmp_path, "")), str(tiff)]) == 0
    assert jpg.read_bytes()[:2] == b"\xff\xd8"


@needs_tools
@pytest.mark.skipif(sys.platform != "win32", reason="Recycle Bin is Windows-only here")
def test_recycle_mode_removes_tiff(tmp_path):
    tiff = make_tiff(tmp_path / "recycle-me.tif", size="64x64")
    cfg = write_config(tmp_path, '[output]\noriginal = "recycle"\n')
    assert t.main(["--config", str(cfg), str(tiff)]) == 0
    assert not tiff.exists() and (tmp_path / "recycle-me.JPG").exists()

"""Tests for tiff_to_jpegli (JPEG and HEIC output).

The unit tests run anywhere. The end-to-end tests need ImageMagick, cjpegli /
libheif, ExifTool and c2patool on PATH and are skipped otherwise.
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
HAVE_HEIF = HAVE_TOOLS and all(shutil.which(x) for x in ["heif-enc", "heif-info"])
needs_heif = pytest.mark.skipif(not HAVE_HEIF, reason="heif-enc/heif-info not on PATH")
HAVE_JXL = HAVE_TOOLS and all(shutil.which(x) for x in ["cjxl", "djxl", "jxlinfo"])
needs_jxl = pytest.mark.skipif(not HAVE_JXL, reason="cjxl/djxl/jxlinfo not on PATH")


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    """Report problems in the test output instead of popping up message boxes."""
    monkeypatch.setattr(t, "INTERACTIVE", True)


# ---------------------------------------------------------------- unit tests

def test_choose_encoding_by_size():
    jpeg = t.DEFAULT_CONFIG["jpeg"]
    assert t.choose_encoding(24.0, jpeg) == (87, "444")
    assert t.choose_encoding(40.2, jpeg) == (84, "420")
    assert t.choose_encoding(None, jpeg) == (84, "420")


@pytest.mark.parametrize("profile, expected", [
    ("sRGB IEC61966-2.1", (1, 13)),
    ("Display P3", (12, 13)),
    ("DCI-P3", (2, 2)),
    ("Adobe RGB (1998)", (2, 2)),
    (None, (1, 13)),
])
def test_heic_cicp(profile, expected):
    assert t.heic_cicp(profile) == expected


@pytest.mark.parametrize("setting, profile, expected", [
    ("auto", "Display P3", 8),
    ("auto", "sRGB IEC61966-2.1", 10),
    ("auto", None, 10),
    (10, "Display P3", 10),
    ("8", "sRGB IEC61966-2.1", 8),
])
def test_heic_bit_depth(setting, profile, expected):
    assert t.heic_bit_depth(setting, profile) == expected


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
    cfg = t.merge_config(t.DEFAULT_CONFIG, {"author": "A", "jpeg": {"small": {"quality": 90}}})
    assert cfg["author"] == "A"
    assert cfg["jpeg"]["small"] == {"quality": 90, "subsampling": "444"}
    assert cfg["jpeg"]["large"]["quality"] == 84
    with pytest.raises(t.ConfigError, match="jpeg.smal"):
        t.merge_config(t.DEFAULT_CONFIG, {"jpeg": {"smal": {}}})


def test_output_format_and_extension_follow_the_program(tmp_path):
    empty = tmp_path / "empty.toml"
    empty.write_text("", encoding="utf-8")
    assert t.load_config(empty)[0]["output"]["extension"] == ".JPG"
    heic = t.load_config(empty, default_format="heic")[0]["output"]
    assert (heic["format"], heic["extension"]) == ("heic", ".HEIC")
    explicit = tmp_path / "explicit.toml"
    explicit.write_text('[output]\nformat = "jpeg"\nextension = ".jpg"\n', encoding="utf-8")
    assert t.load_config(explicit, default_format="heic")[0]["output"]["extension"] == ".jpg"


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


def test_example_config_matches_defaults(tmp_path):
    example = Path(__file__).resolve().parents[1] / "tiff_to_jpegli.example.toml"
    empty = tmp_path / "empty.toml"
    empty.write_text("", encoding="utf-8")
    assert t.load_config(example)[0] == t.load_config(empty)[0]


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


def test_looks_complete_jpeg(tmp_path):
    good, bad = tmp_path / "good.jpg", tmp_path / "bad.jpg"
    good.write_bytes(b"\xff\xd8" + b"data" + b"\xff\xd9")
    bad.write_bytes(b"\xff\xd8" + b"data")
    assert t.looks_complete(good, "jpeg")
    assert not t.looks_complete(bad, "jpeg")


def test_looks_complete_heic(tmp_path):
    def box(kind, payload=b""):
        return (8 + len(payload)).to_bytes(4, "big") + kind + payload

    good = tmp_path / "good.heic"
    good.write_bytes(box(b"ftyp", b"heic\0\0\0\0") + box(b"meta", b"x" * 20) + box(b"mdat", b"y" * 50))
    truncated = tmp_path / "truncated.heic"
    truncated.write_bytes(good.read_bytes()[:-10])
    not_heic = tmp_path / "not.heic"
    not_heic.write_bytes(box(b"mdat", b"y" * 50))
    assert t.looks_complete(good, "heic")
    assert not t.looks_complete(truncated, "heic")
    assert not t.looks_complete(not_heic, "heic")


def test_looks_complete_jxl(tmp_path):
    def box(kind, payload=b""):
        return (8 + len(payload)).to_bytes(4, "big") + kind + payload

    container = tmp_path / "c.jxl"
    container.write_bytes(box(b"JXL ", b"\r\n\x87\n") + box(b"ftyp", b"jxl \0\0\0\0jxl ") + box(b"jxlc", b"z" * 40))
    bare = tmp_path / "bare.jxl"
    bare.write_bytes(b"\xff\x0a" + b"z" * 40)
    truncated = tmp_path / "t.jxl"
    truncated.write_bytes(container.read_bytes()[:-5])
    assert t.looks_complete(container, "jxl")
    assert t.looks_complete(bare, "jxl")
    assert not t.looks_complete(truncated, "jxl")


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


def assert_parent_is_tiff(manifest: dict, title: str) -> None:
    """The TIFF is the one parent ingredient. c2patool 0.9 records its file name
    as the title; c2patool 0.2x (c2pa-rs 0.9x, v3 ingredients) leaves it out."""
    [parent] = manifest["ingredients"]
    assert parent["relationship"] == "parentOf"
    assert parent.get("title", title) == title
    assert parent.get("format", "image/tiff") == "image/tiff"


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
    assert_parent_is_tiff(manifest, "photo.tif")
    assert "Jo Bloggs" in json.dumps(manifest)
    assert t.APP_NAME in json.dumps(manifest.get("claim_generator_info") or manifest.get("claim_generator"))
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


# ------------------------------------------------------------- HEIC output

# Saturated patches are where a wrong YCbCr matrix or a lost profile shows up first.
PATCHES = ["#FF0000", "#00FF00", "#0000FF", "#E0A080"]
if sys.platform == "darwin":
    COLOR_DIR = Path("/System/Library/ColorSync/Profiles")
    # The Windows profile names used below -> the same colour spaces on macOS
    MAC_PROFILES = {"sRGB Color Space Profile.icm": "sRGB Profile.icc",
                    "ISO22028-2_ROMM-RGB.icc": "ROMM RGB.icc"}
else:
    COLOR_DIR = Path(r"C:\Windows\System32\spool\drivers\color")
    MAC_PROFILES = {}


def icc(name: str) -> Path:
    """A system colour profile, by its Windows file name."""
    return COLOR_DIR / MAC_PROFILES.get(name, name)


def make_chart(path: Path, profile: str | None):
    """A 16-bit TIFF of four 96px patches, optionally tagged with an ICC profile."""
    cmd = ["magick", "-size", "96x96", *[f"xc:{c}" for c in PATCHES], "+append", "-depth", "16"]
    if profile:
        cmd += ["-profile", str(icc(profile))]  # untagged image -> assigns the profile
    subprocess.run(cmd + [str(path)], check=True)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-Model=Canon EOS M3", "-FocalLength=22",
                    "-DateTimeOriginal=2024:05:06 07:08:09", str(path)], check=True)
    return path


def patch_means(image: Path) -> list[tuple[float, ...]]:
    """Average RGB (0-255) of the middle of each patch, in the image's own colour space."""
    out = subprocess.run(["magick", str(image), "-alpha", "off", "-crop", "96x96", "+repage",
                          "-shave", "16x16", "-resize", "1x1!", "-depth", "16", "txt:-"],
                         capture_output=True, text=True, check=True).stdout
    rows = [line.split("(", 1)[1].split(")", 1)[0].split(",")[:3] for line in out.splitlines() if line.startswith("0,0:")]
    return [tuple(float(v) / 257 for v in row) for row in rows]


def max_error(a, b) -> float:
    return max(abs(x - y) for pa, pb in zip(a, b) for x, y in zip(pa, pb))


def decode_with_windows(heic: Path, png: Path) -> Path:
    """Decode through WIC, the codec Windows Photos and Explorer use."""
    script = (
        "Add-Type -AssemblyName PresentationCore;"
        f"$s=[IO.File]::OpenRead('{heic}');"
        "$d=[System.Windows.Media.Imaging.BitmapDecoder]::Create($s,'PreservePixelFormat,IgnoreColorProfile','OnLoad');"
        "$e=New-Object System.Windows.Media.Imaging.PngBitmapEncoder;"
        "$e.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($d.Frames[0]));"
        f"$o=[IO.File]::Create('{png}');$e.Save($o);$o.Close();$s.Close()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True)
    return png


def heif_colour_boxes(heic: Path) -> list[str]:
    dump = subprocess.run(["heif-info", "-d", str(heic)], capture_output=True, text=True).stdout
    return [line.split(":")[1].strip() for line in dump.splitlines() if "colour_type:" in line]


def convert_heic(tmp_path: Path, tiff: Path, config: str = "") -> Path:
    cfg = write_config(tmp_path, config)
    assert t.main(["--config", str(cfg), str(tiff)], app_name="TIFF-to-HEIF", default_format="heic") == 0
    return tiff.with_suffix(".HEIC")


@needs_heif
@pytest.mark.skipif(not icc("Display P3.icc").exists(), reason="needs the Display P3 profile")
def test_p3_tiff_to_heic_keeps_colour_metadata_and_credentials(tmp_path):
    tiff = make_chart(tmp_path / "chart.tif", "Display P3.icc")
    expected = patch_means(tiff)
    heic = convert_heic(tmp_path, tiff, 'author = "Jo Bloggs"\n')

    assert heic.exists() and not tiff.exists()
    assert heif_colour_boxes(heic) == ["prof"]  # one ICC box, like iPhone HEICs
    tags = json.loads(subprocess.run(["exiftool", "-j", "-n", "-ProfileDescription", "-Model",
                                      "-FocalLengthIn35mmFormat", "-DateTimeOriginal", str(heic)],
                                     capture_output=True).stdout)[0]
    assert tags["ProfileDescription"] == "Display P3"
    assert (tags["Model"], tags["FocalLengthIn35mmFormat"]) == ("Canon EOS M3", 35)
    assert tags["DateTimeOriginal"] == "2024:05:06 07:08:09"

    manifest = c2pa_report(heic)
    assert manifest["title"] == "chart.HEIC"
    assert_parent_is_tiff(manifest, "chart.tif")
    assert "Jo Bloggs" in json.dumps(manifest)

    assert max_error(patch_means(heic), expected) < 4  # libheif (XnView, GIMP, ImageMagick...)
    if sys.platform == "win32":
        assert max_error(patch_means(decode_with_windows(heic, tmp_path / "wic.png")), expected) < 4


@needs_heif
@pytest.mark.skipif(sys.platform != "win32", reason="checks Windows' own HEIF decoder")
@pytest.mark.parametrize("profile, description, bit_depth", [
    ("sRGB Color Space Profile.icm", "sRGB IEC61966-2.1", 10),
    ("Display P3.icc", "Display P3", 10),
    ("ISO22028-2_ROMM-RGB.icc", "ISO 22028-2 ROMM RGB profile", 10),
    # 8-bit: Windows ignores the signalled YCbCr matrix and guesses from the
    # ICC profile. Only the iPhone layout (Display P3 + BT.601) comes out right.
    ("Display P3.icc", "Display P3", 8),
])
def test_heic_colours_survive_windows_decoder(tmp_path, profile, description, bit_depth):
    if not icc(profile).exists():
        pytest.skip(f"needs {profile}")
    tiff = make_chart(tmp_path / "chart.tif", profile)
    expected = patch_means(tiff)
    heic = convert_heic(tmp_path, tiff, f"[heic]\nbit_depth = {bit_depth}\n[c2pa]\nenabled = false\n")
    assert subprocess.run(["exiftool", "-s3", "-ProfileDescription", str(heic)],
                          capture_output=True, text=True).stdout.strip() == description
    assert max_error(patch_means(decode_with_windows(heic, tmp_path / "wic.png")), expected) < 4


@needs_heif
@pytest.mark.parametrize("kind", ["untagged", "gray"])
def test_heic_without_usable_profile_is_tagged_srgb(tmp_path, kind):
    tiff = tmp_path / f"{kind}.tif"
    if kind == "gray":
        make_tiff(tiff, extra=["-colorspace", "Gray"])
    else:
        make_chart(tiff, None)
    heic = convert_heic(tmp_path, tiff, '[output]\noriginal = "keep"\n')
    assert heif_colour_boxes(heic) == ["nclx"]
    assert subprocess.run(["heif-info", str(heic)], capture_output=True).returncode == 0


# ---------------------------------------------------------- JPEG XL output

SRGB_PROFILE = icc("sRGB Color Space Profile.icm")


def in_srgb(image: Path, out: Path) -> Path:
    """Colour-manage an image into sRGB, as a colour-managed viewer would for display."""
    subprocess.run(["magick", str(image), "-profile", str(SRGB_PROFILE), str(out)], check=True)
    return out


def convert_jxl(tmp_path: Path, tiff: Path, config: str = "") -> int:
    cfg = write_config(tmp_path, config)
    return t.main(["--config", str(cfg), str(tiff)], app_name="TIFF-to-JXL", default_format="jxl")


@needs_jxl
@pytest.mark.skipif(not icc("Display P3.icc").exists() or not SRGB_PROFILE.exists(),
                    reason="needs the Display P3 and sRGB profiles")
@pytest.mark.parametrize("profile", ["Display P3.icc", "sRGB Color Space Profile.icm", "ISO22028-2_ROMM-RGB.icc"])
def test_tiff_to_jxl_keeps_colour_and_metadata(tmp_path, profile):
    if not icc(profile).exists():
        pytest.skip(f"needs {profile}")
    tiff = make_chart(tmp_path / "chart.tif", profile)
    expected = patch_means(in_srgb(tiff, tmp_path / "ref.png"))
    assert convert_jxl(tmp_path, tiff, "[c2pa]\nenabled = false\n") == 0

    jxl = tmp_path / "chart.JXL"
    assert jxl.exists() and not tiff.exists()
    tags = json.loads(subprocess.run(["exiftool", "-j", "-n", "-Model", "-FocalLengthIn35mmFormat",
                                      "-DateTimeOriginal", str(jxl)], capture_output=True).stdout)[0]
    assert (tags["Model"], tags["FocalLengthIn35mmFormat"]) == ("Canon EOS M3", 35)
    assert tags["DateTimeOriginal"] == "2024:05:06 07:08:09"

    # libjxl (XnView, Photoshop, browsers) decodes back to a profile that colour-manages correctly.
    decoded = tmp_path / "decoded.png"
    subprocess.run(["djxl", str(jxl), str(decoded), "--bits_per_sample=16"], check=True, capture_output=True)
    assert max_error(patch_means(in_srgb(decoded, tmp_path / "decoded_srgb.png")), expected) < 12


@needs_jxl
def test_jxl_without_embeddable_credentials_stays_unsigned(tmp_path):
    # c2patool 0.9 can't embed into JPEG XL: it copies the file and writes a .c2pa sidecar.
    tiff = make_chart(tmp_path / "chart.tif", None)
    assert convert_jxl(tmp_path, tiff) == 0
    assert (tmp_path / "chart.JXL").exists()
    assert not list(tmp_path.glob("*.c2pa"))

    tiff = make_chart(tmp_path / "chart2.tif", None)
    assert convert_jxl(tmp_path, tiff, "[c2pa]\nrequired = true\n") in (0, 1)
    signed_ok = (tmp_path / "chart2.JXL").exists()
    assert tiff.exists() != signed_ok  # either it really signed, or it failed and kept the TIFF


# ------------------------------------------------------------ date fix

import datetime  # noqa: E402
import hashlib  # noqa: E402

import fix_image_dates as fd  # noqa: E402

needs_exiftool = pytest.mark.skipif(not (shutil.which("exiftool") and shutil.which("magick")),
                                    reason="exiftool/magick not on PATH")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@needs_exiftool
def test_fix_dates_copies_date_taken_without_touching_the_image(tmp_path):
    (tmp_path / "sub").mkdir()
    dated = []
    for name in ["a.jpg", "sub/b.tif", "c.jpg"]:
        p = tmp_path / name
        subprocess.run(["magick", "-size", "32x32", "xc:gray", str(p)], check=True)
        subprocess.run(["exiftool", "-q", "-overwrite_original", "-DateTimeOriginal=2021:03:04 05:06:07", str(p)],
                       check=True)
        dated.append(p)
    # A non-ASCII name (renamed after tagging, so only the date fix has to cope with it)
    accented = tmp_path / "Café déjà vu.jpg"
    dated[2].rename(accented)
    dated[2] = accented
    undated = tmp_path / "scan.tif"
    subprocess.run(["magick", "-size", "32x32", "xc:gray", str(undated)], check=True)
    hashes = {p: sha(p) for p in dated + [undated]}
    undated_mtime = undated.stat().st_mtime

    assert fd.main([str(tmp_path)]) == 1  # 1 because one file has no date taken

    taken = datetime.datetime(2021, 3, 4, 5, 6, 7).timestamp()
    for p in dated:
        st = p.stat()
        assert abs(st.st_mtime - taken) < 2, p.name
        if sys.platform in ("win32", "darwin") and hasattr(st, "st_birthtime"):
            assert abs(st.st_birthtime - taken) < 2, p.name
    assert abs(undated.stat().st_mtime - undated_mtime) < 1
    assert all(sha(p) == h for p, h in hashes.items())  # contents byte-for-byte unchanged


@needs_exiftool
@pytest.mark.skipif(sys.platform != "darwin", reason="macOS created dates")
def test_fix_dates_sets_created_date_without_developer_tools(tmp_path, monkeypatch):
    # Break Apple's setfile, as on a Mac without the command-line tools, and
    # give the file a created date *earlier* than its date taken: lowering the
    # modified date alone can't move the created date forward.
    monkeypatch.setenv("DEVELOPER_DIR", str(tmp_path / "no-developer-tools"))
    p = tmp_path / "later.jpg"
    subprocess.run(["magick", "-size", "32x32", "xc:gray", str(p)], check=True)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-DateTimeOriginal=2021:03:04 05:06:07", str(p)],
                   check=True)
    t.set_creation_time(p, datetime.datetime(2000, 1, 1).timestamp())
    assert p.stat().st_birthtime < datetime.datetime(2001, 1, 1).timestamp()

    assert fd.main([str(p)]) == 0
    taken = datetime.datetime(2021, 3, 4, 5, 6, 7).timestamp()
    assert abs(p.stat().st_mtime - taken) < 2
    assert abs(p.stat().st_birthtime - taken) < 2


@needs_exiftool
def test_fix_dates_keeps_content_credentials_valid(tmp_path):
    if not HAVE_TOOLS:
        pytest.skip("needs the full toolchain")
    tiff = make_tiff(tmp_path / "photo.tif")
    assert t.main(["--config", str(write_config(tmp_path, "")), str(tiff)]) == 0
    jpg = tmp_path / "photo.JPG"
    jpg.touch()  # pretend something reset the file date
    before = sha(jpg)
    assert fd.main([str(jpg)]) == 0
    assert sha(jpg) == before
    assert c2pa_report(jpg)["title"] == "photo.JPG"

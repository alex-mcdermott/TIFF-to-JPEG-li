#!/usr/bin/env python3
"""Build a 16-bit colour test chart in Display P3, plus an sRGB version of it.

    python scripts/make_test_chart.py OUTPUT_FOLDER [--p3 ICC] [--srgb ICC] [--font FILE]

Run both TIFFs through each converter and open the results side by side on the
platform you're testing:

* Pure colour patches: a wrong YCbCr matrix turns red dull or orange.
* Wide-gamut patches: P3 red/green with the most saturated sRGB red/green
  inside. The circles show only on a wide-gamut screen with colour management;
  in the sRGB version they vanish.
* Smooth ramps: compare with the TIFF for banding.

Needs ImageMagick and ExifTool on PATH.
"""

import argparse
import platform
import subprocess
from pathlib import Path

if platform.system() == "Darwin":
    PROFILES = Path("/System/Library/ColorSync/Profiles")
    DEFAULTS = (PROFILES / "Display P3.icc", PROFILES / "sRGB Profile.icc", "/System/Library/Fonts/Helvetica.ttc")
else:
    PROFILES = Path(r"C:\Windows\System32\spool\drivers\color")
    DEFAULTS = (PROFILES / "Display P3.icc", PROFILES / "sRGB Color Space Profile.icm",
                "C:/Windows/Fonts/segoeui.ttf")  # forward slashes: ImageMagick eats backslashes here


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--p3", type=Path, default=DEFAULTS[0], help="Display P3 ICC profile")
    parser.add_argument("--srgb", type=Path, default=DEFAULTS[1], help="sRGB ICC profile")
    parser.add_argument("--font", default=DEFAULTS[2])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    def srgb_in_p3(colour: str) -> str:
        """The P3 value of the most saturated sRGB colour."""
        return subprocess.run(["magick", "-size", "1x1", f"xc:{colour}", "-profile", args.srgb,
                               "-profile", args.p3, "-depth", "8", "-format",
                               "rgb(%[fx:int(255*r+0.5)],%[fx:int(255*g+0.5)],%[fx:int(255*b+0.5)])", "info:"],
                              capture_output=True, text=True, check=True).stdout

    def text(x, y, s, size=34):
        return ["-pointsize", str(size), "-fill", "white", "-annotate", f"+{x}+{y}", s]

    cmd = ["magick", "-size", "2400x1700", "xc:#3C3C3C", "-font", str(args.font)]
    cmd += text(60, 70, "Pure colours: a wrong YCbCr matrix turns red dull or orange and greens dark")
    patches = [("#FF0000", "Red"), ("#00FF00", "Green"), ("#0000FF", "Blue"), ("#00FFFF", "Cyan"),
               ("#FF00FF", "Magenta"), ("#FFFF00", "Yellow"), ("#E0A080", "Skin"), ("#FF8000", "Orange")]
    for i, (colour, name) in enumerate(patches):
        x = 60 + i * 290
        cmd += ["-fill", colour, "-draw", f"rectangle {x},120 {x + 250},370", *text(x, 410, name, 30)]

    cmd += text(60, 520, "Wide gamut: the circles show only on a wide-gamut screen with colour management")
    for x, outer, inner, label in [(60, "#FF0000", srgb_in_p3("red"), "P3 red, sRGB red inside"),
                                   (640, "#00FF00", srgb_in_p3("lime"), "P3 green, sRGB green inside")]:
        cmd += ["-fill", outer, "-draw", f"rectangle {x},560 {x + 500},960",
                "-fill", inner, "-draw", f"circle {x + 250},760 {x + 250},880", *text(x, 1000, label, 30)]
    notes = ["In the sRGB version the circles vanish:", "sRGB can't show the outer colour.", "",
             "If the P3 file looks more saturated than", "the sRGB file anywhere else, the app is",
             "ignoring the colour profile."]
    for i, line in enumerate(notes):
        cmd += text(1240, 620 + i * 50, line, 30)

    cmd += text(60, 1070, "Smooth ramps: compare with the TIFF. Extra steps or blotches (banding) mean lost precision", 30)
    # gradient: runs top to bottom, so draw each one tall and rotate it to run left to right
    for y, ramp in [(1090, "gradient:white-black"), (1270, "gradient:#7FA9D8-#2F5A94"),
                    (1450, "gradient:#0000FF-#FF0000")]:
        cmd += ["(", "-size", "150x2280", ramp, "-rotate", "-90", ")", "-geometry", f"+60+{y}", "-composite"]

    p3 = args.output / "Colour-test-chart-P3.tif"
    srgb = args.output / "Colour-test-chart-sRGB.tif"
    # The drawing uses P3 numbers; attaching the profile to the untagged canvas assigns it.
    subprocess.run(cmd + ["-alpha", "off", "-depth", "16", "-profile", args.p3, p3], check=True)
    subprocess.run(["magick", p3, "-intent", "Relative", "-black-point-compensation", "-profile", args.srgb,
                    "-depth", "16", srgb], check=True)
    for f in (p3, srgb):
        subprocess.run(["exiftool", "-q", "-overwrite_original", "-Artist=TIFF-to-JPEGli colour test chart",
                        "-DateTimeOriginal=2026:10:16 12:00:00", f], check=True)
        print(f)


if __name__ == "__main__":
    main()

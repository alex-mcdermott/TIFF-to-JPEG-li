#!/usr/bin/env python3
"""TIFF-to-HEIF: the TIFF-to-JPEGli pipeline, writing HEIC instead of JPEG.

Same behaviour and settings as tiff_to_jpegli.py (see there), but reads
TIFF-to-HEIF.toml / tiff_to_heif.toml and needs heif-enc and heif-info
(libheif) instead of cjpegli.
"""

import sys

from tiff_to_jpegli import main

if __name__ == "__main__":
    sys.exit(main(app_name="TIFF-to-HEIF", default_format="heic"))

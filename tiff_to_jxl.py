#!/usr/bin/env python3
"""TIFF-to-JXL: the TIFF-to-JPEGli pipeline, writing JPEG XL instead of JPEG.

Same behaviour and settings as tiff_to_jpegli.py (see there), but reads
TIFF-to-JXL.toml / tiff_to_jxl.toml and needs cjxl and jxlinfo (libjxl)
instead of cjpegli.
"""

import sys

from tiff_to_jpegli import main

if __name__ == "__main__":
    sys.exit(main(app_name="TIFF-to-JXL", default_format="jxl"))

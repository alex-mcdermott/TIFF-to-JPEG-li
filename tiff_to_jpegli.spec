# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build: `pyinstaller tiff_to_jpegli.spec` (or run build.ps1).
# Produces dist/TIFF-to-JPEGli.exe, TIFF-to-HEIF.exe, TIFF-to-JXL.exe and Fix-Image-Dates.exe from the same engine.


def windowed_exe(script, name):
    a = Analysis(
        [script],
        pathex=[],
        binaries=[],
        datas=[],
        hiddenimports=[],
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=[],
        noarchive=False,
        optimize=0,
    )
    pyz = PYZ(a.pure)
    return EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )


jpegli = windowed_exe('tiff_to_jpegli.py', 'TIFF-to-JPEGli')
heif = windowed_exe('tiff_to_heif.py', 'TIFF-to-HEIF')
jxl = windowed_exe('tiff_to_jxl.py', 'TIFF-to-JXL')
dates = windowed_exe('fix_image_dates.py', 'Fix-Image-Dates')

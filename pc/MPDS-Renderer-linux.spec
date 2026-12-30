# -*- mode: python ; coding: utf-8 -*-
import glob, os, sys
from PyInstaller.utils.hooks import collect_submodules

# Some Python installs keep Tcl/Tk beside Python, where PyInstaller can miss it
tcl = glob.glob(os.path.join(sys.base_prefix, 'lib', 'libtcl*.so'))

hiddenimports = ['mpds_menu', 'mpds_ftpd', 'tkinter.filedialog']
hiddenimports += collect_submodules('desmume')


a = Analysis(
    ['mpds_render.py'],
    pathex=[],
    binaries=[('libdesmume.so', '.')] + [(f, '.') for f in tcl],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['imageio_ffmpeg', 'numpy'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MPDS-Renderer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MPDS-Renderer',
)

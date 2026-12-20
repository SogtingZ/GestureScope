# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).resolve()
hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("websockets")
    + collect_submodules("anyio")
)

a = Analysis(
    [str(root / "backend" / "gesture_scope" / "__main__.py")],
    pathex=[str(root / "backend")],
    binaries=[],
    datas=[
        (str(root / "backend" / "gesture_scope" / "static"), "gesture_scope/static"),
        (str(root / "firmware"), "firmware"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GestureScope",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    # Keep a console so Windows windowed mode never has stdout/stderr set to None
    # and users can see the local URL, shutdown shortcut, and startup errors.
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="GestureScope",
)


# -*- mode: python ; coding: utf-8 -*-
# onefile 打包：素材与运行时全部打进单个 exe
# Settings/logs are stored in the user data directory.
from pathlib import Path

# Explicit runtime inputs: exclude original sprites, legacy copies and HD scratch assets.
asset_root = Path(SPECPATH) / "assets"
skin_ids = ("clippy", "merlin", "genie", "bonzi", "peedy",
            "rover", "links", "rocky", "f1", "genius")
runtime_data = []
for skin in skin_ids:
    runtime_data.append((str(asset_root / skin / "animations.json"), "assets/" + skin))
    runtime_data.append((str(asset_root / skin / "frames"), "assets/" + skin + "/frames"))

a = Analysis(
    ['clippy_pet.py'],
    pathex=[],
    binaries=[],
    datas=runtime_data,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ClippyPet-v0.2.5',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['clippy.ico'],
)
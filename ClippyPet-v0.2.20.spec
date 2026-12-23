# -*- mode: python ; coding: utf-8 -*-
# onefile 打包：素材与运行时全部打进单个 exe
# Settings/logs are stored in the user data directory.
from pathlib import Path

# Explicit runtime inputs: exclude original sprites, legacy copies and HD scratch assets.
asset_root = Path(SPECPATH) / "assets"
skin_ids = ("clippy",)   # 单文件包只内置默认皮肤；其余皮肤按需下载
runtime_data = []
for skin in skin_ids:
    runtime_data.append((str(asset_root / skin / "animations.json"), "assets/" + skin))
    runtime_data.append((str(asset_root / skin / "frames"), "assets/" + skin + "/frames"))
runtime_data.append((str(Path(SPECPATH) / "clippy.ico"), "."))
# 未下载皮肤的真实外观预览图（右键菜单缩略图），全部内置
for sid in ("clippy", "merlin", "genie", "bonzi", "peedy",
            "rover", "links", "rocky", "f1", "genius"):
    runtime_data.append((str(asset_root / "skin_thumbs" / (sid + ".png")),
                         "assets/skin_thumbs"))

a = Analysis(
    ['clippy_pet.py'],
    pathex=[],
    binaries=[],
    datas=runtime_data,
    hiddenimports=['pystray', 'pystray._win32', 'pystray._util.win32',
                   'tkinter.filedialog'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 应用不使用 numpy/scipy 等重型科学计算库；避免被 hook 误引入，
    # 瘦身 exe 并缩短 onefile 解压启动时间。
    excludes=['numpy', 'scipy', 'pandas', 'matplotlib'],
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
    name='ClippyPet-v0.2.20',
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

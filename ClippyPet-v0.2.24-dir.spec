# -*- mode: python ; coding: utf-8 -*-
# onedir 打包：启动免解包（对比 onefile 每次启动解压 66MB 到 _MEI）。
# 素材与运行时放在 _internal/，适合解压后长期使用的安装形态。
from pathlib import Path

asset_root = Path(SPECPATH) / "assets"
skin_ids = ("clippy", "merlin", "genie", "bonzi", "peedy",
            "rover", "links", "rocky", "f1", "genius")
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
    excludes=['numpy', 'scipy', 'pandas', 'matplotlib'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    name='ClippyPet-v0.2.24',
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

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name='ClippyPet-v0.2.24',
)

# -*- coding: utf-8 -*-
"""Build release zips and SHA256SUMS.txt from already-built PyInstaller output.

Used by both the GitHub Release workflow and make_release.py; one implementation
for the onefile zip, onedir zip, skin zips and checksums.
"""
import hashlib
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package(version, base=None, dist_dir=None):
    """Create release zips + SHA256SUMS for `version`; return the asset list."""
    base = Path(base) if base is not None else BASE
    v = str(version).lstrip("vV")
    dist = base / "dist"
    exe = dist / ("ClippyPet-v%s.exe" % v)
    if not exe.exists():
        raise SystemExit("missing %s" % exe)
    exezip = dist / ("ClippyPet-v%s-windows.zip" % v)
    with zipfile.ZipFile(exezip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(exe, exe.name)
    out_dir = Path(dist_dir) if dist_dir is not None else base / "dist-dir"
    dir_src = out_dir / ("ClippyPet-v%s" % v)
    dirzip = dist / ("ClippyPet-v%s-windows-dir.zip" % v)
    if dir_src.exists():
        with zipfile.ZipFile(dirzip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(dir_src.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(out_dir))
    else:
        dirzip = None
    for anim in sorted((base / "assets").glob("*/animations.json")):
        sid = anim.parent.name
        zp = dist / ("ClippyPet-skin-%s.zip" % sid)
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(anim.parent.rglob("*")):
                if f.is_file():
                    z.write(f, sid + "/" + str(f.relative_to(anim.parent)).replace("\\", "/"))
    setup = dist / ("ClippyPet-v%s-setup.exe" % v)
    assets = [exe, exezip] + ([dirzip] if dirzip else []) + \
        ([setup] if setup.exists() else [])
    assets += sorted(dist.glob("ClippyPet-skin-*.zip"))
    lines = ["%s  %s" % (sha256(p), p.name) for p in assets]
    sums = dist / "SHA256SUMS.txt"
    sums.write_text("\n".join(lines) + "\n", encoding="ascii")
    return assets


def main():
    v = sys.argv[1].lstrip("vV")
    assets = package(v)
    print((BASE / "dist" / "SHA256SUMS.txt").read_text(encoding="ascii"))
    print("packaged", len(assets), "assets for v%s" % v)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Build release zips and SHA256SUMS.txt from already-built PyInstaller output.

Usage: python make_artifacts.py 0.2.8
Expects dist/ClippyPet-v<ver>.exe and dist-dir/ClippyPet-v<ver>/ (onedir output)
plus assets/*/ for optional skin packs. Used by the GitHub Release workflow;
local one-shot releases can still use make_release.py.
"""
import hashlib
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    v = sys.argv[1].lstrip("vV")
    dist = BASE / "dist"
    exe = dist / ("ClippyPet-v%s.exe" % v)
    if not exe.exists():
        raise SystemExit("missing %s" % exe)
    exezip = dist / ("ClippyPet-v%s-windows.zip" % v)
    with zipfile.ZipFile(exezip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(exe, exe.name)
    dir_src = BASE / "dist-dir" / ("ClippyPet-v%s" % v)
    dirzip = dist / ("ClippyPet-v%s-windows-dir.zip" % v)
    if dir_src.exists():
        with zipfile.ZipFile(dirzip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(dir_src.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(BASE / "dist-dir"))
    else:
        dirzip = None
    for anim in sorted((BASE / "assets").glob("*/animations.json")):
        sid = anim.parent.name
        zp = dist / ("ClippyPet-skin-%s.zip" % sid)
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(anim.parent.rglob("*")):
                if f.is_file():
                    z.write(f, sid + "/" + str(f.relative_to(anim.parent)).replace("\\", "/"))
    assets = [exe, exezip] + ([dirzip] if dirzip else [])
    assets += sorted(dist.glob("ClippyPet-skin-*.zip"))
    lines = ["%s  %s" % (sha256(p), p.name) for p in assets]
    sums = dist / "SHA256SUMS.txt"
    sums.write_text("\n".join(lines) + "\n", encoding="ascii")
    print(sums.read_text(encoding="ascii"))


if __name__ == "__main__":
    main()

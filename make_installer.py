# -*- coding: utf-8 -*-
"""构建 Windows 安装程序（Inno Setup，每用户安装到 %LOCALAPPDATA%\\Programs\\ClippyPet）。

前置：已构建 onedir 版本（dist-dir/ClippyPet-vX/）并安装 Inno Setup 6（ISCC.exe）。
未找到 ISCC 时默认跳过并返回 0（--require 可强制失败）。
用法：python make_installer.py [--version X.Y.Z] [--require]
输出：dist/ClippyPet-vX-setup.exe
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent


def find_iscc():
    cands = [os.environ.get("ISCC", "")]
    cands += [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def current_version():
    m = re.search(r'APP_VERSION = "([^"]+)"',
                  (BASE / "clippy_pet.py").read_text(encoding="utf-8"))
    return m.group(1) if m else "0.0.0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=current_version())
    ap.add_argument("--require", action="store_true",
                    help="ISCC 缺失时失败（默认跳过）")
    args = ap.parse_args()
    v = args.version.lstrip("vV")
    src = BASE / "dist-dir" / ("ClippyPet-v%s" % v)
    if not src.is_dir():
        msg = "missing onedir build: %s" % src
        if args.require:
            raise SystemExit(msg)
        print("SKIP installer:", msg)
        return 0
    iscc = find_iscc()
    if not iscc:
        msg = "ISCC.exe (Inno Setup 6) not found"
        if args.require:
            raise SystemExit(msg)
        print("SKIP installer:", msg)
        return 0
    stage = BASE / "build" / "installer" / "ClippyPet"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(src, stage)
    # 附带 README / CHANGELOG 便于用户查看版本说明
    for name in ("README.md", "CHANGELOG.md"):
        p = BASE / name
        if p.exists():
            shutil.copy2(p, stage / name)
    out_dir = BASE / "dist"
    out_dir.mkdir(exist_ok=True)
    cmd = [
        iscc, "/Qp",
        "/DAppVersion=%s" % v,
        "/DStageDir=%s" % stage,
        "/DOutputDir=%s" % out_dir,
        str(BASE / "packaging" / "clippy_pet.iss"),
    ]
    print("building installer via", iscc)
    r = subprocess.run(cmd, cwd=str(BASE), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-1500:])
        print(r.stderr[-1500:])
        raise SystemExit("Inno Setup failed (%s)" % r.returncode)
    setup = out_dir / ("ClippyPet-v%s-setup.exe" % v)
    if not setup.is_file():
        raise SystemExit("installer not produced: %s" % setup)
    h = hashlib.sha256(setup.read_bytes()).hexdigest()
    print("installer: %s (%.1f MB) sha256=%s"
          % (setup.name, setup.stat().st_size / 1048576.0, h))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""一键发布：bump 版本 → CHANGELOG → 无头测试 → commit/tag → 双包构建
（onefile + onedir）→ zip/SHA256SUMS → gh release。

用法：
  python make_release.py --version 0.2.8 --changelog changelog_v0.2.8.md
  可选：--dry-run（只打印计划） --skip-build --skip-release
"""
import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent


def run(cmd, dry, check=True):
    print("+", " ".join(str(c) for c in cmd))
    if dry:
        return ""
    p = subprocess.run([str(c) for c in cmd], cwd=BASE,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.stdout:
        print(p.stdout[-1500:])
    if check and p.returncode != 0:
        print(p.stderr[-1500:])
        raise SystemExit("command failed: %s" % cmd[0])
    return p.stdout


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exe_size_suspicious(path, min_bytes=20 * 1024 * 1024):
    """onefile 包含全部皮肤素材，应远大于 20MB；过小=被 onedir 覆盖过。"""
    try:
        return not path.exists() or path.stat().st_size < min_bytes
    except OSError:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--changelog", required=True, help="UTF-8 markdown，插入 CHANGELOG 顶部")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-release", action="store_true")
    args = ap.parse_args()
    v = args.version.lstrip("vV")
    dry = args.dry_run

    src_path = BASE / "clippy_pet.py"
    src = src_path.read_text(encoding="utf-8")
    cur = re.search(r'APP_VERSION = "([^"]+)"', src)
    if not cur:
        raise SystemExit("APP_VERSION not found")
    cur = cur.group(1)
    print("bump %s -> %s" % (cur, v))
    if cur == v:
        raise SystemExit("version unchanged")

    # 1) 版本号 + 全库版本引用
    src = re.sub(r'APP_VERSION = "[^"]+"', 'APP_VERSION = "%s"' % v, src, count=1)
    src_path.write_text(src, encoding="utf-8")
    for rel in ("README.md", "README.en.md", "tests/frozen_test.py",
                "tests/test_optimizations.py"):
        p = BASE / rel
        t = p.read_text(encoding="utf-8")
        p.write_text(t.replace("ClippyPet-v%s" % cur, "ClippyPet-v%s" % v),
                     encoding="utf-8")

    # 2) spec 改名 + 内部 EXE 名
    old_spec = BASE / ("ClippyPet-v%s.spec" % cur)
    new_spec = BASE / ("ClippyPet-v%s.spec" % v)
    if old_spec.exists():
        t = old_spec.read_text(encoding="utf-8")
        t = t.replace("ClippyPet-v%s" % cur, "ClippyPet-v%s" % v)
        new_spec.write_text(t, encoding="utf-8")
        run(["git", "rm", "-q", old_spec.name], dry, check=False)
        run(["git", "add", new_spec.name], dry)
    old_dir_spec = BASE / ("ClippyPet-v%s-dir.spec" % cur)
    new_dir_spec = BASE / ("ClippyPet-v%s-dir.spec" % v)
    if old_dir_spec.exists():
        t = old_dir_spec.read_text(encoding="utf-8")
        t = t.replace("ClippyPet-v%s" % cur, "ClippyPet-v%s" % v)
        new_dir_spec.write_text(t, encoding="utf-8")
        run(["git", "rm", "-q", old_dir_spec.name], dry, check=False)
        run(["git", "add", new_dir_spec.name], dry)

    # 3) CHANGELOG 顶部插入
    cl_path = BASE / args.changelog
    if not cl_path.exists():
        cl_path = Path(args.changelog)
    changelog_md = cl_path.read_text(encoding="utf-8").strip()
    ch = BASE / "CHANGELOG.md"
    text = ch.read_text(encoding="utf-8")
    idx = text.find("\n## [")
    if idx < 0:
        raise SystemExit("CHANGELOG has no existing entry to anchor on")
    ch.write_text(text[:idx + 1] + "\n" + changelog_md + "\n" + text[idx + 1:],
                  encoding="utf-8")

    # 4) 无头测试
    run([sys.executable, "-X", "faulthandler", "-c",
         "import faulthandler,unittest,sys;"
         "faulthandler.dump_traceback_later(150,exit=True);"
         "r=unittest.TextTestRunner(verbosity=1).run("
         "unittest.defaultTestLoader.discover('tests'));"
         "sys.exit(0 if r.wasSuccessful() else 1)"], dry)

    # 5) commit + tag
    run(["git", "add", "-A"], dry)
    run(["git", "commit", "-m", "Release v%s" % v, "-m",
         changelog_md.splitlines()[0]], dry, check=False)
    run(["git", "tag", "v%s" % v], dry, check=False)
    run(["git", "push", "origin", "main"], dry)
    run(["git", "push", "origin", "v%s" % v], dry, check=False)

    # 6) 双包构建
    if not args.skip_build:
        run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
             "ClippyPet-v%s.spec" % v], dry)
        # onedir 用独立 distpath：COLLECT 与 onefile EXE 同名会互相覆盖产物
        run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
             "--distpath", "dist-dir", "ClippyPet-v%s-dir.spec" % v], dry)
        if not dry and exe_size_suspicious(
                BASE / "dist" / ("ClippyPet-v%s.exe" % v)):
            raise SystemExit("onefile exe suspiciously small; "
                             "onedir COLLECT likely clobbered it")

    # 7) zip + SHA256SUMS
    dist = BASE / "dist"
    exe = dist / ("ClippyPet-v%s.exe" % v)
    dirzip = dist / ("ClippyPet-v%s-windows-dir.zip" % v)
    exezip = dist / ("ClippyPet-v%s-windows.zip" % v)
    if not dry and exe.exists():
        with zipfile.ZipFile(exezip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(exe, exe.name)
        with zipfile.ZipFile(dirzip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted((BASE / "dist-dir" / ("ClippyPet-v%s" % v)).rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(BASE / "dist-dir"))
        for anim in sorted((BASE / "assets").glob("*/animations.json")):
            sid = anim.parent.name
            zp = dist / ("ClippyPet-skin-%s.zip" % sid)
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED,
                                 compresslevel=6) as z:
                for f in sorted(anim.parent.rglob("*")):
                    if f.is_file():
                        z.write(f, sid + "/"
                                + str(f.relative_to(anim.parent))
                                .replace("\\", "/"))
        rel_assets = [exe, exezip, dirzip]
        rel_assets += sorted(dist.glob("ClippyPet-skin-*.zip"))
        lines = ["%s  %s" % (sha256(p), p.name) for p in rel_assets]
        (dist / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n",
                                             encoding="ascii")
        print((dist / "SHA256SUMS.txt").read_text(encoding="ascii"))

    # 8) gh release
    if not args.skip_release and not dry:
        m = re.match(r"## \[v[^\]]+\] — (.+)", changelog_md.splitlines()[0])
        title = "v%s: %s" % (v, m.group(1)) if m else "v%s" % v
        run(["gh", "release", "create", "v%s" % v,
             *[str(p) for p in rel_assets], str(dist / "SHA256SUMS.txt"),
             "--title", title,
             "--notes-file", str(cl_path)], dry)


if __name__ == "__main__":
    main()

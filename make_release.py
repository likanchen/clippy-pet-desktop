# -*- coding: utf-8 -*-
"""一键发布：bump 版本 → CHANGELOG → 无头测试 → commit/tag → 双包构建
（onefile + onedir）→ zip/SHA256SUMS → gh release。

用法：
  python make_release.py --version 0.2.10 --changelog changelog_v0.2.10.md
  可选：--dry-run（只打印计划，无副作用） --skip-build --skip-release

版本同步复用 bump_version.py；release notes 复用 make_release_notes.py
（与 .github/workflows/release.yml 使用同一套脚本）。
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

from bump_version import BumpError, bump, read_current_version
from make_release_notes import ReleaseNotesError, extract_release_notes, \
    write_release_notes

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


def exe_size_suspicious(path, min_bytes=20 * 1024 * 1024):
    """onefile 包含全部皮肤素材，应远大于 20MB；过小=被 onedir 覆盖过。"""
    try:
        return not path.exists() or path.stat().st_size < min_bytes
    except OSError:
        return True


def _upload_asset(tag, path, dry, attempts=5, delay=3):
    """逐个上传 release 资产并重试：gh 批量上传偶发 HTTP 404（已知问题）。"""
    cmd = ["gh", "release", "upload", tag, str(path), "--clobber"]
    for i in range(attempts):
        if dry:
            print("+", " ".join(cmd))
            return True
        p = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if p.returncode == 0:
            print("uploaded %s" % Path(path).name)
            return True
        print("upload attempt %d failed for %s: %s"
              % (i + 1, Path(path).name, (p.stderr or p.stdout)[-300:]))
        if i + 1 < attempts:
            time.sleep(delay)
    return False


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

    print("bump %s -> %s" % (read_current_version(), v))

    # 1) 版本号 + 全库版本引用 + spec 重命名（bump_version；dry-run 只打印计划）
    try:
        actions = bump(v, dry_run=dry)
    except BumpError as exc:
        raise SystemExit(str(exc)) from exc
    for action in actions:
        print("  %s %s" % ("would" if dry else "done:", action))

    # 2) CHANGELOG 顶部插入（先确认输入 changelog 的标题版本与 --version 一致）
    cl_path = BASE / args.changelog
    if not cl_path.exists():
        cl_path = Path(args.changelog)
    if not cl_path.exists():
        raise SystemExit("changelog file not found: %s" % args.changelog)
    # utf-8-sig：容忍带 BOM 的 changelog 片段（Windows 编辑器常见）
    changelog_md = cl_path.read_text(encoding="utf-8-sig").strip()
    try:
        extract_release_notes(changelog_md, v)
    except ReleaseNotesError as exc:
        raise SystemExit("invalid --changelog for v%s: %s" % (v, exc)) from exc
    ch = BASE / "CHANGELOG.md"
    text = ch.read_text(encoding="utf-8-sig")
    idx = text.find("\n## [")
    if idx < 0:
        raise SystemExit("CHANGELOG has no existing entry to anchor on")
    if dry:
        print("would insert changelog into CHANGELOG.md")
    else:
        ch.write_text(text[:idx + 1] + "\n" + changelog_md + "\n" + text[idx + 1:],
                      encoding="utf-8")

    # 3) 从 CHANGELOG 提取 release notes（与 release workflow 共用 make_release_notes.py）
    notes_path = BASE / "build" / ("release-notes-v%s.md" % v)
    if dry:
        print("would extract release notes from CHANGELOG.md -> %s"
              % notes_path.relative_to(BASE))
    else:
        try:
            write_release_notes(v, notes_path)
        except ReleaseNotesError as exc:
            raise SystemExit(str(exc)) from exc
        print("release notes:", notes_path.relative_to(BASE))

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

    # 7) zip + SHA256SUMS（与 CI 共用 make_artifacts.package）
    dist = BASE / "dist"
    rel_assets = []
    if not dry:
        from make_artifacts import package
        rel_assets = package(v)
        print((dist / "SHA256SUMS.txt").read_text(encoding="ascii"))

    # 8) gh release（notes-file 来自 CHANGELOG；已存在则更新 notes 并重传资产）
    if not args.skip_release and not dry:
        m = re.match(r"## \[v[^\]]+\] — (.+)", changelog_md.splitlines()[0])
        title = "v%s: %s" % (v, m.group(1)) if m else "v%s" % v
        tag = "v%s" % v
        view = subprocess.run(["gh", "release", "view", tag], cwd=BASE,
                              capture_output=True)
        if view.returncode != 0:
            run(["gh", "release", "create", tag, "--title", title,
                 "--notes-file", str(notes_path)], dry)
        else:
            print("release %s already exists; updating notes and uploading assets" % tag)
            run(["gh", "release", "edit", tag, "--notes-file",
                 str(notes_path)], dry)
        for asset in [*rel_assets, dist / "SHA256SUMS.txt"]:
            if not _upload_asset(tag, asset, dry):
                raise SystemExit("upload failed: %s" % asset)


if __name__ == "__main__":
    main()

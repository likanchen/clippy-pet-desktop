# -*- coding: utf-8 -*-
"""从 CHANGELOG.md 提取指定版本的 release notes（GitHub Release 使用）。

用法：
  python make_release_notes.py --version 0.3.0 --output build/release-notes-v0.3.0.md
  python make_release_notes.py --version 0.3.0            # 输出到 stdout
  python make_release_notes.py --version 0.3.0 --check    # 仅检查该版本条目存在且非空

匹配 CHANGELOG 中形如 `## [v0.3.0] — 2026-...` 的二级标题，截取到下一个 `## ` 标题之前。
被 release workflow 与 make_release.py 复用；不依赖第三方库。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
_HEADING_RE = re.compile(r"^## \[v?([^\]]+)\]")


class ReleaseNotesError(Exception):
    """CHANGELOG 中找不到版本条目、条目为空或版本号非法。"""


def normalize_version(value: str) -> str:
    """去掉前导 v/V 并校验 X.Y.Z[-suffix]。"""
    v = str(value).strip()
    if v[:1] in ("v", "V"):
        v = v[1:]
    if not VERSION_RE.match(v):
        raise ReleaseNotesError(
            "invalid version %r (expected X.Y.Z, e.g. 0.3.0)" % value)
    return v


def current_version(base: Path | str = BASE) -> str:
    """读取 clippy_pet.py 中的 APP_VERSION。"""
    src = (Path(base) / "clippy_pet.py").read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.MULTILINE)
    if not m:
        raise ReleaseNotesError("APP_VERSION not found in clippy_pet.py")
    return m.group(1)


def extract_release_notes(text: str, version: str) -> str:
    """从 CHANGELOG 文本中提取 `version` 对应小节（含标题行，以换行结尾）。"""
    v = normalize_version(version)
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    start = -1
    for i, line in enumerate(lines):
        m = _HEADING_RE.match(line)
        if m and m.group(1).strip() == v:
            start = i
            break
    if start < 0:
        raise ReleaseNotesError("CHANGELOG has no section for v%s" % v)
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    section = lines[start:end]
    while section and not section[-1].strip():
        section.pop()
    body = [line for line in section[1:] if line.strip()]
    if not body:
        raise ReleaseNotesError("CHANGELOG section for v%s is empty" % v)
    return "\n".join(section) + "\n"


def read_changelog(path: Path | str | None = None,
                   base: Path | str = BASE) -> str:
    """读取 CHANGELOG 文本；path 为空时使用仓库根目录的 CHANGELOG.md。"""
    p = Path(path) if path is not None else Path(base) / "CHANGELOG.md"
    if not p.is_file():
        raise ReleaseNotesError("missing changelog: %s" % p)
    # utf-8-sig：兼容编辑器写出的带 BOM 的 UTF-8 CHANGELOG / changelog 片段
    return p.read_text(encoding="utf-8-sig")


def write_release_notes(version: str, output: Path | str,
                        changelog: Path | str | None = None,
                        base: Path | str = BASE) -> Path:
    """提取并写入 notes 文件（UTF-8/LF），返回输出路径。"""
    notes = extract_release_notes(read_changelog(changelog, base=base), version)
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(notes, encoding="utf-8", newline="\n")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="从 CHANGELOG.md 提取当前版本的 release notes。")
    ap.add_argument("--version", default="",
                    help="版本号（默认读取 clippy_pet.py 的 APP_VERSION）")
    ap.add_argument("--changelog", default="",
                    help="CHANGELOG 路径（默认仓库根目录 CHANGELOG.md）")
    ap.add_argument("--output", default="",
                    help="写入该文件；省略时输出到 stdout")
    ap.add_argument("--check", action="store_true",
                    help="仅检查该版本条目存在且非空，不写文件")
    args = ap.parse_args(argv)
    try:
        version = normalize_version(args.version or current_version())
        changelog = Path(args.changelog) if args.changelog else None
        notes = extract_release_notes(read_changelog(changelog), version)
        if args.check:
            print("release notes OK for v%s (%d chars)" % (version, len(notes)))
            return 0
        if args.output:
            out = write_release_notes(version, args.output, changelog)
            print("release notes written: %s (%d chars)" % (out, len(notes)))
        else:
            sys.stdout.write(notes)
        return 0
    except ReleaseNotesError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

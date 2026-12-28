# -*- coding: utf-8 -*-
"""统一版本号 bump 工具。

同步位置：
  - clippy_pet.py 的 APP_VERSION
  - ClippyPet-v<old>.spec / ClippyPet-v<old>-dir.spec 重命名并更新内部 EXE 名
  - README.md / README.en.md 中的 ClippyPet-v<old> 引用
  - tests/frozen_test.py、tests/test_optimizations.py、tests/new_features_ui.py
    与 packaging/clippy_pet.iss 中的版本引用

用法：
  python bump_version.py --version 0.3.0            # 执行 bump
  python bump_version.py --version 0.3.0 --dry-run  # 只打印计划（不落盘、不执行 git）

不修改 CHANGELOG.md（由 make_release.py 插入新条目）和历史 winget 清单（由发布流程生成）。
被 make_release.py 通过 bump() 复用。
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

BASE = Path(__file__).resolve().parent

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")

# 除 clippy_pet.py 与 spec 外，需同步版本号 token 的文件（相对仓库根目录）。
REFERENCE_FILES = (
    "README.md",
    "README.en.md",
    "tests/frozen_test.py",
    "tests/test_optimizations.py",
    "tests/new_features_ui.py",
    "packaging/clippy_pet.iss",
)
SPEC_TEMPLATES = ("ClippyPet-v{version}.spec", "ClippyPet-v{version}-dir.spec")


class BumpError(Exception):
    """bump 前置检查失败（版本非法、缺少文件、版本未变化等）。"""


@dataclass
class BumpPlan:
    """bump 计划：所有待写文件内容在落盘前一次性计算完成。"""

    old_version: str
    new_version: str
    writes: list[tuple[Path, str]] = field(default_factory=list)
    deletes: list[Path] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)


def normalize_version(value: str) -> str:
    """去掉前导 v/V 并校验 X.Y.Z[-suffix]。"""
    v = str(value).strip()
    if v[:1] in ("v", "V"):
        v = v[1:]
    if not VERSION_RE.match(v):
        raise BumpError("invalid version %r (expected X.Y.Z, e.g. 0.3.0)" % value)
    return v


def read_current_version(base: Path | str = BASE) -> str:
    """读取 clippy_pet.py 中的 APP_VERSION。"""
    src = (Path(base) / "clippy_pet.py").read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.MULTILINE)
    if not m:
        raise BumpError("APP_VERSION not found in clippy_pet.py")
    return m.group(1)


def _replace_token(text: str, old: str, new: str) -> tuple[str, int]:
    """只替换完整版本号 token（不匹配 10.2.24 / 0.2.241 / 0.2.24.1；
    允许紧跟文件扩展名，如 ClippyPet-v0.2.24.exe）。"""
    pattern = re.compile(r"(?<![\d.])" + re.escape(old) + r"(?!(?:\.\d|\d))")
    return pattern.subn(new, text)


def plan_bump(new_version: str, base: Path | str = BASE,
              old_version: str | None = None) -> BumpPlan:
    """计算 bump 计划；只读文件，不产生任何副作用。"""
    base_path = Path(base)
    new = normalize_version(new_version)
    old = normalize_version(old_version) if old_version is not None \
        else read_current_version(base_path)
    if old == new:
        raise BumpError("version unchanged: %s" % new)

    plan = BumpPlan(old_version=old, new_version=new)

    # 1) clippy_pet.py 的 APP_VERSION（仅改赋值行，其余历史注释不动）
    pet_path = base_path / "clippy_pet.py"
    if not pet_path.is_file():
        raise BumpError("missing file: clippy_pet.py")
    src = pet_path.read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.MULTILINE)
    if not m:
        raise BumpError("APP_VERSION not found in clippy_pet.py")
    if m.group(1) != old:
        raise BumpError("APP_VERSION is %s, expected %s" % (m.group(1), old))
    new_src = src[:m.start(1)] + new + src[m.end(1):]
    plan.writes.append((pet_path, new_src))
    plan.actions.append("update APP_VERSION in clippy_pet.py: %s -> %s" % (old, new))

    # 2) README / 测试 / 安装脚本中的版本引用
    for rel in REFERENCE_FILES:
        path = base_path / rel
        if not path.is_file():
            raise BumpError("missing file: %s" % rel)
        text = path.read_text(encoding="utf-8")
        new_text, count = _replace_token(text, old, new)
        if count == 0:
            raise BumpError("no %r version reference found in %s" % (old, rel))
        plan.writes.append((path, new_text))
        plan.actions.append("update %d version ref(s) in %s" % (count, rel))

    # 3) spec 重命名 + 内部 EXE 名（新文件写入，旧文件最后删除）
    for tmpl in SPEC_TEMPLATES:
        old_path = base_path / tmpl.format(version=old)
        new_path = base_path / tmpl.format(version=new)
        if not old_path.is_file():
            raise BumpError("missing spec: %s" % old_path.name)
        if new_path.exists():
            raise BumpError("target spec already exists: %s" % new_path.name)
        text = old_path.read_text(encoding="utf-8")
        new_text, count = _replace_token(text, old, new)
        if count == 0:
            raise BumpError("no %r reference found in %s" % (old, old_path.name))
        plan.writes.append((new_path, new_text))
        plan.deletes.append(old_path)
        plan.actions.append("rename %s -> %s (update %d ref(s))"
                            % (old_path.name, new_path.name, count))

    return plan


def apply_plan(plan: BumpPlan) -> None:
    """把已计算好的计划落盘：先写新内容，再删除旧 spec。"""
    for path, text in plan.writes:
        path.write_text(text, encoding="utf-8")
    for path in plan.deletes:
        path.unlink()


def bump(new_version: str, base: Path | str = BASE, dry_run: bool = False,
         old_version: str | None = None) -> list[str]:
    """bump 版本并返回人类可读的变更列表；dry_run=True 时只计算不落盘。"""
    plan = plan_bump(new_version, base=base, old_version=old_version)
    if not dry_run:
        apply_plan(plan)
    return list(plan.actions)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="同步真实版本号：APP_VERSION / spec 重命名 / README / 测试 / 安装脚本。")
    ap.add_argument("--version", required=True,
                    help="新版本号（如 0.3.0，可带前导 v）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只打印计划，不修改任何文件（无副作用）")
    args = ap.parse_args(argv)
    try:
        old = read_current_version()
        new = normalize_version(args.version)
        actions = bump(new, dry_run=args.dry_run)
    except BumpError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    print("bump %s -> %s%s" % (old, new, " (dry-run)" if args.dry_run else ""))
    prefix = "would" if args.dry_run else "done:"
    for action in actions:
        print("  %s %s" % (prefix, action))
    return 0


if __name__ == "__main__":
    sys.exit(main())

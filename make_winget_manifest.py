# -*- coding: utf-8 -*-
"""生成 winget 清单（安装版 setup.exe），做离线自检并尝试本地 winget validate。

输出：packaging/winget/manifests/l/likanchen/ClippyPet/<version>/
  likanchen.ClippyPet.yaml（version）
  likanchen.ClippyPet.installer.yaml
  likanchen.ClippyPet.locale.en-US.yaml
上架需将本目录复制到 microsoft/winget-pkgs 对应路径并发起 PR
（见 packaging/winget/README.md）；本脚本不自动提交 upstream。

校验分两层：
  1) 离线自检（始终执行）：三份文件齐全，PackageIdentifier/PackageVersion、
     InstallerUrl、InstallerSha256（与 setup.exe 实际哈希一致）等字段互相对得上；
  2) winget CLI 校验（默认执行）：找不到 winget 时打印提示并跳过（--no-validate 可显式跳过），
     找到且校验失败则返回非零。
"""
import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
PKG = "likanchen.ClippyPet"
REPO = "likanchen/clippy-pet-desktop"


def setup_url(version):
    """GitHub Release 中安装程序的公开下载地址。"""
    return ("https://github.com/%s/releases/download/v%s/"
            "ClippyPet-v%s-setup.exe" % (REPO, version, version))


def release_tag_url(version):
    """GitHub Release 页面地址。"""
    return "https://github.com/%s/releases/tag/v%s" % (REPO, version)


def current_version() -> str:
    m = re.search(r'APP_VERSION = "([^"]+)"',
                  (BASE / "clippy_pet.py").read_text(encoding="utf-8"))
    if not m:
        raise SystemExit("APP_VERSION not found in clippy_pet.py")
    return m.group(1)


def validate_manifest(out, version, sha):
    """离线自检：不依赖 winget CLI，确认三份清单与 setup.exe 哈希/版本一致。"""
    files = {
        "version": {"name": PKG + ".yaml", "type": "version"},
        "installer": {"name": PKG + ".installer.yaml", "type": "installer"},
        "locale": {"name": PKG + ".locale.en-US.yaml",
                   "type": "defaultLocale"},
    }
    texts = {}
    for kind, meta in files.items():
        p = out / meta["name"]
        if not p.is_file():
            raise SystemExit("winget manifest self-check failed: missing %s" % p)
        text = p.read_text(encoding="utf-8")
        texts[kind] = text
        for needle in ("PackageIdentifier: %s" % PKG,
                       "PackageVersion: %s" % version,
                       "ManifestType: %s" % meta["type"],
                       "ManifestVersion: 1.6.0"):
            if needle not in text:
                raise SystemExit(
                    "winget manifest self-check failed: %s missing %r"
                    % (meta["name"], needle))
    installer = texts["installer"]
    for needle in ("InstallerType: inno",
                   "Architecture: x64",
                   "InstallerUrl: %s" % setup_url(version),
                   "InstallerSha256: %s" % sha.upper()):
        if needle not in installer:
            raise SystemExit(
                "winget manifest self-check failed: installer manifest missing %r"
                % needle)
    if ("ReleaseNotesUrl: %s" % release_tag_url(version)) not in texts["locale"]:
        raise SystemExit(
            "winget manifest self-check failed: locale manifest ReleaseNotesUrl mismatch")
    print("offline manifest self-check OK (3 files, setup sha256=%s)" % sha.upper())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=current_version())
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args()
    v = args.version.lstrip("vV")
    setup = BASE / "dist" / ("ClippyPet-v%s-setup.exe" % v)
    if not setup.is_file():
        raise SystemExit("missing installer: %s (run make_installer.py first)"
                         % setup)
    sha = hashlib.sha256(setup.read_bytes()).hexdigest().upper()
    out = BASE / "packaging" / "winget" / "manifests" / "l" / "likanchen" / \
        "ClippyPet" / v
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    url = setup_url(v)
    version_yaml = """# yaml-language-server: $schema=https://aka.ms/winget-manifest.version.1.6.0.schema.json
PackageIdentifier: %s
PackageVersion: %s
DefaultLocale: en-US
ManifestType: version
ManifestVersion: 1.6.0
""" % (PKG, v)
    installer_yaml = """# yaml-language-server: $schema=https://aka.ms/winget-manifest.installer.1.6.0.schema.json
PackageIdentifier: %s
PackageVersion: %s
InstallerType: inno
Scope: user
InstallModes:
  - interactive
  - silent
  - silentWithProgress
InstallerSwitches:
  Silent: /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
  SilentWithProgress: /SILENT /SUPPRESSMSGBOXES /NORESTART
UpgradeBehavior: install
AppsAndFeaturesEntries:
  - DisplayName: ClippyPet
    Publisher: likanchen
    DisplayVersion: %s
    ProductCode: '{8F5D2E7A-3C7B-4D1A-9F2E-5B7C9D1E3F4A}_is1'
Installers:
  - Architecture: x64
    InstallerUrl: %s
    InstallerSha256: %s
    ProductCode: '{8F5D2E7A-3C7B-4D1A-9F2E-5B7C9D1E3F4A}_is1'
ManifestType: installer
ManifestVersion: 1.6.0
""" % (PKG, v, v, url, sha)
    locale_yaml = """# yaml-language-server: $schema=https://aka.ms/winget-manifest.defaultLocale.1.6.0.schema.json
PackageIdentifier: %s
PackageVersion: %s
PackageLocale: en-US
Publisher: likanchen
PublisherUrl: https://github.com/likanchen/clippy-pet-desktop
PublisherSupportUrl: https://github.com/likanchen/clippy-pet-desktop/issues
PackageName: ClippyPet
PackageUrl: https://github.com/likanchen/clippy-pet-desktop
License: Proprietary
Copyright: Copyright (c) likanchen
ShortDescription: Clippy desktop pet with reminders, focus timer, skins and updates.
Description: >-
  A Windows desktop pet with 10 official Clippy.js characters, water/exercise
  reminders, eye-rest 20-20-20, scheduled reminders, Pomodoro timer, to-do list,
  global hotkey animations and actions, custom themes, DND, auto-update and
  memory of reminder history. Local-only, no telemetry.
Tags:
  - desktop
  - pet
  - clippy
  - reminder
  - pomodoro
  - todo
  - productivity
ReleaseNotesUrl: https://github.com/likanchen/clippy-pet-desktop/releases/tag/v%s
ManifestType: defaultLocale
ManifestVersion: 1.6.0
""" % (PKG, v, v)
    (out / (PKG + ".yaml")).write_text(version_yaml, encoding="utf-8")
    (out / (PKG + ".installer.yaml")).write_text(installer_yaml, encoding="utf-8")
    (out / (PKG + ".locale.en-US.yaml")).write_text(locale_yaml, encoding="utf-8")
    print("manifests written:", out)
    print("installer sha256:", sha)
    validate_manifest(out, v, sha)
    if args.no_validate:
        print("winget CLI validation skipped (--no-validate); "
              "offline self-check passed")
        return 0
    winget = shutil.which("winget")
    if not winget:
        print("winget CLI not found; skipped winget validate "
              "(offline self-check passed)")
        return 0
    try:
        r = subprocess.run([winget, "validate", "--manifest", str(out)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("winget validate failed to run: %s" % exc) from exc
    tail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    print(tail[-1200:])
    if r.returncode != 0:
        raise SystemExit("winget validate failed (%s)" % r.returncode)
    print("winget validate OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

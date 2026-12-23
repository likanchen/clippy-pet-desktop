# -*- coding: utf-8 -*-
"""生成 winget 清单（安装版 setup.exe）并尝试本地 winget validate。

输出：packaging/winget/manifests/l/likanchen/ClippyPet/<version>/
  likanchen.ClippyPet.yaml（version）
  likanchen.ClippyPet.installer.yaml
  likanchen.ClippyPet.locale.en-US.yaml
上架需将本目录复制到 microsoft/winget-pkgs 对应路径并发起 PR
（见 packaging/winget/README.md）；本脚本不自动提交 upstream。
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


def current_version():
    m = re.search(r'APP_VERSION = "([^"]+)"',
                  (BASE / "clippy_pet.py").read_text(encoding="utf-8"))
    return m.group(1) if m else "0.0.0"


def main():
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
    url = ("https://github.com/likanchen/clippy-pet-desktop/releases/"
           "download/v%s/ClippyPet-v%s-setup.exe" % (v, v))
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
    if args.no_validate:
        return 0
    winget = shutil.which("winget")
    if not winget:
        print("winget not found; skipped local validate")
        return 0
    r = subprocess.run([winget, "validate", "--manifest", str(out)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    tail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    print(tail[-1200:])
    if r.returncode != 0:
        raise SystemExit("winget validate failed (%s)" % r.returncode)
    print("winget validate OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

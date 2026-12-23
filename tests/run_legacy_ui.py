# -*- coding: utf-8 -*-
"""运行一组确定性的真实 Tk 旧脚本回归（换肤/缓存/热键/番茄钟/退出/设置等）。

这些脚本会创建真实的 ClippyPet 窗口，放在独立进程中逐个运行，并把
LOCALAPPDATA 指向临时目录，避免读写真实用户的旧设置（如 dnd_on）或皮肤。
全屏/DND 与帧率脚本依赖桌面会话与时序，不在此列表中（由 DND 专项脚本覆盖）。
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = [
    "thumb_test.py",
    "skin_menu_test.py",
    "skin_switch_test.py",
    "skin_idle_test.py",
    "lazy_cache_test.py",
    "lru_cache_test.py",
    "hotkey_test.py",
    "pomo_anim_test.py",
    "quit_test.py",
    "reminder_settings_test.py",
    "idle_anim_test.py",
    "dnd_pin_test.py",
    "new_features_ui.py",
]


def main():
    local = tempfile.mkdtemp(prefix="clippy-legacy-")
    env = os.environ.copy()
    env["LOCALAPPDATA"] = local
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    failed = []
    for name in SCRIPTS:
        try:
            p = subprocess.run(
                [sys.executable, "-X", "utf8", os.path.join("tests", name)],
                cwd=ROOT, env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60)
        except subprocess.TimeoutExpired:
            print("TIMEOUT", name, flush=True)
            failed.append(name + " (timeout)")
            continue
        if p.returncode == 0:
            print("OK", name, flush=True)
        else:
            print("FAIL", name, "rc=%s" % p.returncode, flush=True)
            tail = ((p.stdout or "") + "\n" + (p.stderr or "")).strip().splitlines()
            for line in tail[-8:]:
                print("  " + line, flush=True)
            failed.append(name)
    if failed:
        raise SystemExit("legacy UI tests failed: " + ", ".join(failed))
    print("LEGACY UI OK: %d scripts" % len(SCRIPTS), flush=True)


if __name__ == "__main__":
    main()

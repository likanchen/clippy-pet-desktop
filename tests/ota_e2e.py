# -*- coding: utf-8 -*-
"""OTA 端到端自测（在打包后的真实 exe 上运行，不启动 GUI 交互）。

自测内容：
1) onefile 版本命名升级成功路径：helper 等旧进程退出 → 复制新 exe → 启动校验 →
   删除旧 exe → 更新 Run 注册表（测试值）。
2) onefile 原地覆盖失败回滚：新 exe 用秒退的 whoami.exe 冒充 → 启动失败 →
   helper 恢复旧 exe、写 update_failed.txt、清锁。
3) 若存在 dist-dir onedir 构建：目录版就地更新成功路径（robocopy + 校验 + 清理旧版）。
用法：python -X utf8 tests/ota_e2e.py [--exe dist/ClippyPet-vX.exe]
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import clippy_pet as cp  # noqa: E402
import clippy_update_helper as helper_mod  # noqa: E402

REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_NAME = "ClippyPetE2ETest"
WHOAMI = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                      "System32", "whoami.exe")
OLD_NAME = "ClippyE2EOld.exe"
NEW_NAME = "ClippyE2ENew.exe"


def _kill(image):
    subprocess.run(["taskkill", "/F", "/IM", image],
                   capture_output=True, timeout=15)


def _cleanup_reg():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, REG_NAME)
    except OSError:
        pass


def _reg_value():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            return winreg.QueryValueEx(k, REG_NAME)[0]
    except OSError:
        return None


def _find_exe():
    for i, a in enumerate(sys.argv[1:]):
        if a == "--exe" and i + 1 < len(sys.argv) - 1:
            return os.path.abspath(sys.argv[i + 2])
    v = cp.APP_VERSION
    return os.path.join(ROOT, "dist", "ClippyPet-v%s.exe" % v)


def _find_dir_exe():
    v = cp.APP_VERSION
    p = os.path.join(ROOT, "dist-dir", "ClippyPet-v%s" % v,
                     "ClippyPet-v%s.exe" % v)
    return p if os.path.isfile(p) else None


def _run_helper(helper, timeout=90):
    return subprocess.run(["cmd", "/c", helper], timeout=timeout,
                          stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)


def test_onefile_success(src_exe):
    with tempfile.TemporaryDirectory(prefix="clippy-e2e-ok-", ignore_cleanup_errors=True) as td:
        target = os.path.join(td, OLD_NAME)
        dl = os.path.join(td, "download")
        os.makedirs(dl)
        staged = os.path.join(dl, NEW_NAME)
        new_target = os.path.join(td, NEW_NAME)
        shutil.copy2(src_exe, target)
        shutil.copy2(src_exe, staged)
        stage = os.path.join(td, "stage")
        helper = helper_mod.write_update_helper(
            staged, target, stage_dir=stage, app_version=cp.APP_VERSION,
            autostart_key=REG_KEY, autostart_name_default=REG_NAME,
            old_pid=None, new_target=new_target, autostart=True,
            autostart_name=REG_NAME, wait_poll=1, copy_retry=1,
            launch_grace=8, launch_retry=8)
        try:
            r = _run_helper(helper)
            assert r.returncode == 0, r.returncode
            assert os.path.isfile(new_target), "new exe missing"
            assert not os.path.exists(target), "old exe not removed"
            assert not os.path.exists(staged), "staged exe kept"
            assert not os.path.exists(os.path.join(stage, "update_failed.txt")), \
                "failure marker on success"
            assert not os.path.exists(os.path.join(stage, "install.lock")), \
                "lock kept"
            assert _reg_value() == '"%s"' % new_target, _reg_value()
            print("onefile success OK:", os.path.getsize(new_target), "bytes")
        finally:
            _kill(NEW_NAME)
            _kill(OLD_NAME)
            _cleanup_reg()
            time.sleep(0.3)


def test_onefile_rollback(src_exe):
    if not os.path.exists(WHOAMI):
        print("skip rollback: whoami missing")
        return
    with tempfile.TemporaryDirectory(prefix="clippy-e2e-rb-", ignore_cleanup_errors=True) as td:
        target = os.path.join(td, OLD_NAME)
        staged = os.path.join(td, NEW_NAME)
        shutil.copy2(src_exe, target)
        shutil.copy2(WHOAMI, staged)
        stage = os.path.join(td, "stage")
        helper = helper_mod.write_update_helper(
            staged, target, stage_dir=stage, app_version=cp.APP_VERSION,
            autostart_key=REG_KEY, autostart_name_default=REG_NAME,
            old_pid=None, new_target=target, autostart=False,
            wait_poll=1, copy_retry=1, launch_grace=2, launch_retry=2)
        try:
            r = _run_helper(helper)
            assert r.returncode == 0, r.returncode
            assert os.path.exists(os.path.join(stage, "update_failed.txt")), \
                "failure marker missing"
            assert not os.path.exists(os.path.join(stage, "install.lock")), \
                "lock kept on failure"
            assert os.path.isfile(target), "old exe not restored"
            assert os.path.getsize(target) == os.path.getsize(src_exe), \
                "restored exe size mismatch"
            print("onefile rollback OK: restored", os.path.getsize(target),
                  "bytes")
        finally:
            _kill(OLD_NAME)
            _cleanup_reg()
            time.sleep(0.3)


def test_onedir_success(src_dir_exe):
    with tempfile.TemporaryDirectory(prefix="clippy-e2e-dir-", ignore_cleanup_errors=True) as td:
        src_dir = os.path.dirname(src_dir_exe)
        src_base = os.path.basename(src_dir_exe)
        app = os.path.join(td, "app")
        shutil.copytree(src_dir, app)
        old_exe = os.path.join(app, "ClippyE2EDirOld.exe")
        os.replace(os.path.join(app, src_base), old_exe)
        staged_root = os.path.join(td, "staged")
        shutil.copytree(src_dir, staged_root)
        os.replace(os.path.join(staged_root, src_base),
                   os.path.join(staged_root, "ClippyE2EDirNew.exe"))
        new_exe = os.path.join(app, "ClippyE2EDirNew.exe")
        stage = os.path.join(td, "stage")
        helper = helper_mod.write_dir_update_helper(
            staged_root, app, old_exe, new_exe, stage_dir=stage,
            app_version=cp.APP_VERSION, autostart_key=REG_KEY,
            autostart_name_default=REG_NAME, old_pid=None,
            autostart=False, wait_poll=1, launch_grace=8, launch_retry=8)
        image = "ClippyE2EDirNew.exe"
        try:
            r = _run_helper(helper)
            assert r.returncode == 0, r.returncode
            assert os.path.isfile(new_exe), "new onedir exe missing"
            assert not os.path.exists(old_exe), "old onedir exe kept"
            assert os.path.isdir(os.path.join(app, "_internal")), \
                "_internal missing"
            assert not os.path.exists(os.path.join(app, "_internal.bak")), \
                "_internal.bak kept"
            assert not os.path.exists(os.path.join(stage, "update_failed.txt")), \
                "failure marker on success"
            assert not os.path.exists(os.path.join(stage, "install.lock")), \
                "lock kept"
            assert not os.path.exists(staged_root), \
                "staged dir kept"
            print("onedir success OK:", image)
        finally:
            _kill(image)
            _kill("ClippyE2EDirOld.exe")
            _cleanup_reg()
            time.sleep(0.3)


def main():
    exe = _find_exe()
    if not os.path.isfile(exe):
        print("SKIP OTA E2E: built exe not found:", exe)
        return 0
    print("OTA E2E exe:", exe)
    test_onefile_success(exe)
    test_onefile_rollback(exe)
    dir_exe = _find_dir_exe()
    if dir_exe:
        test_onedir_success(dir_exe)
    else:
        print("skip onedir E2E: onedir build not found")
    print("OTA E2E OK")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print("OTA E2E FAILED:", e)
        raise SystemExit(1)

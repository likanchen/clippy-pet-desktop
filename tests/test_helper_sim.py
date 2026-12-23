# -*- coding: utf-8 -*-
"""v0.3.0 P0-1：OTA 辅助脚本 install_update.cmd 无头仿真。
真跑 cmd 验证：等旧 PID 行数判活 / install.lock 互斥 / explorer 回退 / 失败 marker。
staged 一律用 whoami.exe（合法 PE、秒退），避免 `start` 非法 exe 弹模态框卡测试。"""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clippy_pet as cp

WHOAMI = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                      "System32", "whoami.exe")
# 测试用缩短 cmd 内部等待（生产默认 2/3/8/8 秒）；whoami/cmd 在 1 秒宽限内即可判定
FAST = dict(wait_poll=1, copy_retry=1, launch_grace=2, launch_retry=2)


@unittest.skipUnless(sys.platform == "win32", "Windows cmd only")
class HelperSimTests(unittest.TestCase):
    @staticmethod
    def _helper(td, staged, target, pid=None, explorer=True, **overrides):
        opts = dict(FAST)
        opts.update(overrides)
        with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
            return cp._write_update_helper(
                staged, target, old_pid=pid, **opts,
                explorer_fallback=explorer)

    @staticmethod
    def _whoami_copy(td, name):
        p = os.path.join(td, name)
        with open(WHOAMI, "rb") as f:
            data = f.read()
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_waits_for_old_pid_then_copies(self):
        if not os.path.exists(WHOAMI):
            self.skipTest("whoami.exe unavailable")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            # 同名进程：IMAGENAME 过滤器只看 basename 不看路径，
            # 所以 sleeper 放另一个目录的同名文件（否则 target 天然存在）。
            # 用 ping.exe 拷贝并直接 ping：长活且不依赖交互 stdin / cmd 参数解析。
            import shutil
            ping_src = os.path.join(os.environ.get("SystemRoot",
                                                   r"C:\Windows"),
                                    "System32", "ping.exe")
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td2:
                sleeper_exe = os.path.join(td2, "t.exe")
                shutil.copy(ping_src, sleeper_exe)
                sleeper = subprocess.Popen(
                    [sleeper_exe, "-n", "30", "127.0.0.1"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL)
                try:
                    time.sleep(0.3)
                    self.assertIsNone(
                        sleeper.poll(),
                        "sleeper t.exe exited before helper test")
                    staged = self._whoami_copy(td, "s.exe")
                    target = os.path.join(td, "t.exe")
                    # wait_poll=2（ping -n 2 ≈ 1s/轮）让 15 轮上限 ≈15s，
                    # 足以覆盖下面 2.5s 的「旧进程存活时不得复制」观察窗。
                    h = self._helper(td, staged, target, pid=sleeper.pid,
                                     wait_poll=2)
                    proc = subprocess.Popen(["cmd", "/c", h])
                    time.sleep(2.5)
                    if os.path.exists(target):
                        tl = subprocess.run(
                            ["tasklist", "/NH", "/FI", "IMAGENAME eq t.exe"],
                            capture_output=True, text=True,
                            errors="replace").stdout
                        self.fail("copied while same-name pid alive; "
                                  "sleeper_poll=%r tasklist=%r"
                                  % (sleeper.poll(), tl))
                    sleeper.kill()
                    proc.wait(45)
                    time.sleep(1.0)
                    self.assertTrue(os.path.exists(target),
                                    "helper never copied after pid died")
                finally:
                    sleeper.kill()
                    sleeper.wait()

    def test_install_lock_blocks_second_helper(self):
        if not os.path.exists(WHOAMI):
            self.skipTest("whoami.exe unavailable")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            sleeper = subprocess.Popen(
                ["cmd", "/c", "ping -n 9 127.0.0.1 >nul"])
            p1 = None
            try:
                staged = self._whoami_copy(td, "s.exe")
                target = os.path.join(td, "t.exe")
                h1 = self._helper(td, staged, target, pid=sleeper.pid)
                p1 = subprocess.Popen(["cmd", "/c", h1])
                time.sleep(1.5)
                self.assertTrue(os.path.exists(
                    os.path.join(td, "install.lock")))
                staged2 = self._whoami_copy(td, "s2.exe")
                target2 = os.path.join(td, "t2.exe")
                h2 = self._helper(td, staged2, target2, pid=sleeper.pid)
                t0 = time.time()
                p2 = subprocess.Popen(["cmd", "/c", h2])
                p2.wait(15)
                self.assertLess(time.time() - t0, 6.0,
                                "second helper should exit immediately")
                self.assertFalse(os.path.exists(target2),
                                 "second helper copied despite lock")
                self.assertTrue(os.path.exists(staged2),
                                "second helper consumed its staged file")
            finally:
                # h1 仍在运行：先连同子进程终止，避免脚本所在临时目录被清理后
                # cmd 挂在半途并持有测试进程的 stdout 管道。
                if p1 is not None:
                    subprocess.run(["taskkill", "/F", "/T", "/PID",
                                    str(p1.pid)], capture_output=True)
                    try:
                        p1.wait(timeout=5)
                    except Exception:
                        pass
                sleeper.kill()
                sleeper.wait()

    def test_marker_and_lock_cleanup_when_launch_fails(self):
        if not os.path.exists(WHOAMI):
            self.skipTest("whoami.exe unavailable")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            staged = self._whoami_copy(td, "s.exe")
            target = os.path.join(td, "t.exe")
            h = self._helper(td, staged, target,
                             explorer=False)   # 无 old_pid：跳过等待
            proc = subprocess.Popen(["cmd", "/c", h])
            proc.wait(60)
            self.assertTrue(os.path.exists(target), "copy step failed")
            # whoami 秒退：start 与 explorer 兜底都查无活进程 → 写 marker
            self.assertTrue(os.path.exists(
                os.path.join(td, "update_failed.txt")),
                "failure marker not written")
            self.assertFalse(os.path.exists(
                os.path.join(td, "install.lock")),
                "lock not cleaned up")
            # 快速模式下 helper 回退启动的 whoami 拷贝可能仍在退出中，清理前收尾
            subprocess.run(["taskkill", "/F", "/IM", os.path.basename(target)],
                           capture_output=True)
            time.sleep(0.5)

    def test_success_cleans_old_exes_updates_autostart(self):
        # 新 exe = cmd.exe 拷贝（带控制台会一直活着）：成功后旧版本/历史 exe
        # 被删、Run 测试值改指新路径、staged/lock 清理、不留 marker。
        cmd_src = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                               "System32", "cmd.exe")
        if not os.path.exists(cmd_src):
            self.skipTest("cmd.exe unavailable")
        import shutil
        import winreg
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            old = os.path.join(td, "ClippyPet-v0.3.2.exe")
            older = os.path.join(td, "ClippyPet-v0.2.10.exe")
            new = os.path.join(td, "SimNew.exe")
            for p in (old, older):
                with open(p, "wb") as f:
                    f.write(b"x")
            staged = os.path.join(td, "staged.exe")
            shutil.copy(cmd_src, staged)
            reg_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
            name = "ClippyPetSimAutoStartTest"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_key) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ,
                                  '"D:\\old\\ClippyPet-v0.3.2.exe"')
            try:
                with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                    h = cp._write_update_helper(
                        staged, old, new_target=new, autostart=True,
                        cleanup=[old, older], autostart_name=name, **FAST)
                p = subprocess.Popen(["cmd", "/c", h])
                p.wait(60)
                self.assertFalse(os.path.exists(old), "old exe kept")
                self.assertFalse(os.path.exists(older), "older exe kept")
                self.assertFalse(os.path.exists(staged), "staged kept")
                self.assertFalse(os.path.exists(
                    os.path.join(td, "install.lock")), "lock kept")
                self.assertFalse(os.path.exists(
                    os.path.join(td, "update_failed.txt")),
                    "marker on success")
                self.assertTrue(os.path.exists(new))
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_key) as k:
                    val, _t = winreg.QueryValueEx(k, name)
                self.assertEqual(val, '"%s"' % new)
            finally:
                subprocess.run(["taskkill", "/F", "/FI",
                                "IMAGENAME eq " + os.path.basename(new)],
                               capture_output=True)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_key, 0,
                                    winreg.KEY_SET_VALUE) as k:
                    try:
                        winreg.DeleteValue(k, name)
                    except FileNotFoundError:
                        pass


if __name__ == "__main__":
    unittest.main(verbosity=2)

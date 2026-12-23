# -*- coding: utf-8 -*-
"""v0.2.8 回归：诊断日志 / 单实例 / 多屏摆放 / 镜像 / notes 摘要 / 错误分类 /
热键 MOD 标志 / 翻译覆盖 / 升级 helper 脚本 / 失败 marker。纯逻辑，无桌面无网络。"""
import json
import io
import os
import socket
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clippy_pet as cp


class DiagTests(unittest.TestCase):
    def test_diag_writes_all_paths(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(cp, "DIAG_LOG", os.path.join(td, "pet_diag.log")), \
                    mock.patch.object(cp, "APP_DIR", td):
                cp._diag("TEST")
                for path in cp._diag_paths():
                    self.assertTrue(os.path.exists(path), path)
                    with open(path, encoding="utf-8") as f:
                        self.assertIn("TEST", f.read())

    def test_diag_paths_dedup(self):
        with mock.patch.object(cp, "DIAG_LOG", "/x/pet_diag.log"), \
                mock.patch.object(cp, "APP_DIR", "/x"):
            self.assertEqual(cp._diag_paths(), ["/x/pet_diag.log"])


class MutexTests(unittest.TestCase):
    def test_name_stable_and_scoped(self):
        a = cp._instance_mutex_name()
        b = cp._instance_mutex_name()
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("Local\\ClippyPetDesktop_"))

    def test_acquire_true_on_non_windows(self):
        with mock.patch.object(cp.sys, "platform", "linux"):
            self.assertEqual(cp._acquire_single_instance(), 0)


class VirtualScreenTests(unittest.TestCase):
    def test_fallback_on_failure(self):
        # 不能只 mock sys.platform：Windows runner 上 ctypes.windll 仍然可用，
        # 会让 _virtual_screen() 返回真实屏幕尺寸（runner 为 1024x768）。
        with mock.patch("ctypes.windll", create=True, new=object()):
            self.assertEqual(cp._virtual_screen(), (0, 0, 1920, 1080))


class PickSideTests(unittest.TestCase):
    def test_default_origin_same_as_legacy(self):
        old = cp._pick_side(500, 500, 100, 100, 1920, 1080, 200, 150)
        new = cp._pick_side(500, 500, 100, 100, 1920, 1080, 200, 150, 0, 0)
        self.assertEqual(old, new)
        self.assertEqual(old[0], "top")

    def test_offset_origin_clamps_into_virtual_desktop(self):
        side, bx, by = cp._pick_side(2420, 500, 100, 100, 1920, 1080,
                                     200, 150, 1920, 0)
        self.assertEqual(side, "top")
        self.assertGreaterEqual(bx, 1920 + 4)
        self.assertLessEqual(bx + 200, 1920 + 1920 - 4)


class MirrorTests(unittest.TestCase):
    URL = "https://github.com/a/b/releases/download/v1/x.exe"

    def test_no_mirror_passthrough(self):
        self.assertEqual(cp._apply_mirror(self.URL, ""), self.URL)
        self.assertEqual(cp._apply_mirror(self.URL, None), self.URL)

    def test_mirror_prefix_applied(self):
        self.assertEqual(cp._apply_mirror(self.URL, "https://gh.example/"),
                         "https://gh.example/" + self.URL)

    def test_mirror_skips_non_github_hosts(self):
        api = "https://api.github.com/repos/a/b/releases/latest"
        self.assertEqual(cp._apply_mirror(api, "https://gh.example/"), api)


class NotesTests(unittest.TestCase):
    def test_excerpt_strips_markdown(self):
        body = "# Header\n\n- **Feature**: fix bubbles\n- other"
        self.assertEqual(cp._notes_excerpt(body), "Feature: fix bubbles")

    def test_excerpt_skips_short_lines(self):
        self.assertEqual(cp._notes_excerpt("ok\nfix the thing now"),
                         "fix the thing now")

    def test_excerpt_empty(self):
        self.assertEqual(cp._notes_excerpt(None), "")
        self.assertEqual(cp._notes_excerpt(""), "")
        self.assertEqual(cp._notes_excerpt("  "), "")


class ClassifyTests(unittest.TestCase):
    def test_net_kinds(self):
        self.assertEqual(cp._classify_update_error(
            urllib.error.URLError(socket.timeout())), "net")
        self.assertEqual(cp._classify_update_error(
            ConnectionRefusedError()), "net")

    def test_ratelimit_kinds(self):
        for code in (403, 429):
            e = urllib.error.HTTPError("u", code, "x", {}, None)
            self.assertEqual(cp._classify_update_error(e), "ratelimit")

    def test_other(self):
        self.assertEqual(cp._classify_update_error(RuntimeError("x")), "other")


class HotkeyModTests(unittest.TestCase):
    def test_flags(self):
        self.assertEqual(cp._hotkey_mod_flags(["Ctrl"]), 0x4002)
        self.assertEqual(cp._hotkey_mod_flags(["Ctrl", "Shift"]), 0x4006)
        self.assertEqual(cp._hotkey_mod_flags(["Alt"]), 0x4001)
        self.assertEqual(cp._hotkey_mod_flags(None), 0x4000)


class TrOverrideTests(unittest.TestCase):
    def test_override_applies_and_scrubs_symbols(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "tr_zh.json"), "w", encoding="utf-8") as f:
                json.dump({"ota_btn_later": "回头再说…"}, f, ensure_ascii=False)
            with mock.patch.object(cp, "APP_DIR", td), \
                    mock.patch.object(cp, "USER_DATA_DIR", td), \
                    mock.patch.object(cp, "_TR_OVERRIDES_APPLIED", False):
                cp._apply_tr_overrides()
                try:
                    self.assertEqual(cp.TR["zh"]["ota_btn_later"], "回头再说")
                finally:
                    cp.TR["zh"]["ota_btn_later"] = "以后再说"

    def test_unknown_key_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "tr_en.json"), "w", encoding="utf-8") as f:
                json.dump({"no_such_key": "x"}, f)
            with mock.patch.object(cp, "APP_DIR", td), \
                    mock.patch.object(cp, "USER_DATA_DIR", td), \
                    mock.patch.object(cp, "_TR_OVERRIDES_APPLIED", False):
                cp._apply_tr_overrides()
                self.assertNotIn("no_such_key", cp.TR["en"])


class HelperScriptTests(unittest.TestCase):
    def test_wait_loop_and_fallback_present(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                p = cp._write_update_helper(os.path.join(td, "s.exe"),
                                            os.path.join(td, "t.exe"),
                                            old_pid=4242)
                with open(p, encoding="mbcs") as f:
                    text = f.read()
            self.assertIn('IMAGENAME eq', text)
            self.assertIn('find /I "t.exe"', text)     # 按进程名匹配（不依赖本地化 INFO 行）
            self.assertIn("if errorlevel 1 goto wait_done", text)
            self.assertIn("install.lock", text)
            self.assertIn("goto copy", text)          # 覆盖失败重试
            self.assertIn(":copy", text)
            self.assertIn("explorer.exe", text)
            self.assertIn("update_failed.txt", text)
            self.assertIn("copy /y", text)
            self.assertIn(":wait", text)

    def test_no_pid_skips_wait_block(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                p = cp._write_update_helper(os.path.join(td, "s.exe"),
                                            os.path.join(td, "t.exe"))
                with open(p, encoding="mbcs") as f:
                    text = f.read()
            self.assertNotIn(":wait", text)
            self.assertIn("copy /y", text)


class MarkerTests(unittest.TestCase):
    def test_consume_reads_and_removes(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                path = os.path.join(td, "update_failed.txt")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("0.2.7\n")
                self.assertEqual(cp._consume_update_failed_marker(), "0.2.7")
                self.assertFalse(os.path.exists(path))
                self.assertEqual(cp._consume_update_failed_marker(), "")


class MeiSweepTests(unittest.TestCase):
    def test_sweep_removes_dead_old_keeps_live_and_fresh(self):
        with tempfile.TemporaryDirectory() as td:
            dead = os.path.join(td, "_MEI9999999")
            live = os.path.join(td, "_MEI%d" % os.getpid())
            fresh = os.path.join(td, "_MEI8888888")
            for d in (dead, live, fresh):
                os.makedirs(d)
            old = time.time() - 7200
            os.utime(dead, (old, old))
            with mock.patch.object(cp.tempfile, "gettempdir",
                                   return_value=td):
                cp._sweep_stale_mei()
            self.assertFalse(os.path.exists(dead))
            self.assertTrue(os.path.exists(live))
            self.assertTrue(os.path.exists(fresh))


class ResumeTests(unittest.TestCase):
    class FakeResp(io.BytesIO):
        def __init__(self, data, headers, status=200):
            super().__init__(data)
            self.headers = headers
            self.status = status

    def test_resume_appends_on_206(self):
        payload = b"0123456789" * 8          # 80 bytes
        seen = {}

        def fake_urlopen(req, timeout=0):
            seen["range"] = req.get_header("Range")
            return self.FakeResp(payload[40:],
                                 {"Content-Length": str(len(payload) - 40)},
                                 status=206)
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "x.bin")
            with open(dest + ".part", "wb") as f:
                f.write(payload[:40])
            with mock.patch.object(cp.urllib.request, "urlopen",
                                   fake_urlopen):
                cp._download_to("https://example.com/x", dest)
            self.assertEqual(seen["range"], "bytes=40-")
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), payload)

    def test_no_resume_when_server_ignores_range(self):
        payload = b"abcdefgh" * 5
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "x.bin")
            with open(dest + ".part", "wb") as f:
                f.write(b"STALESTALE")
            with mock.patch.object(
                    cp.urllib.request, "urlopen",
                    lambda req, timeout=0: self.FakeResp(
                        payload, {"Content-Length": str(len(payload))},
                        status=200)):
                cp._download_to("https://example.com/x", dest)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), payload)


class SkinDirTests(unittest.TestCase):
    def test_user_dir_wins_over_bundled(self):
        with tempfile.TemporaryDirectory() as td:
            user = os.path.join(td, "skins", "merlin")
            os.makedirs(user)
            with open(os.path.join(user, "animations.json"), "w") as f:
                f.write("{}")
            data = os.path.join(td, "data")
            got = cp._resolve_skin_dir("merlin", data_dir=data,
                                       user_dir=os.path.join(td, "skins"))
            self.assertEqual(got, user)

    def test_falls_back_to_bundled_when_missing(self):
        with tempfile.TemporaryDirectory() as td:
            data = os.path.join(td, "data", "assets", "genie")
            os.makedirs(data)
            got = cp._resolve_skin_dir("genie", data_dir=os.path.join(td, "data"),
                                       user_dir=os.path.join(td, "skins"))
            self.assertEqual(got, data)


class SkinZipInstallTests(unittest.TestCase):
    def _make_zip(self, td, sid, with_inner_dir=True):
        import zipfile
        zp = os.path.join(td, "ClippyPet-skin-%s.zip" % sid)
        root = sid + "/" if with_inner_dir else ""
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr(root + "animations.json", "{}")
            z.writestr(root + "frames/f_0_0.png", "x")
        return zp

    def test_install_extracts_and_removes_zip(self):
        with tempfile.TemporaryDirectory() as td:
            with tempfile.TemporaryDirectory() as ud:
                zp = self._make_zip(td, "rover")
                with mock.patch.object(cp, "USER_DATA_DIR", ud):
                    real = cp._install_skin_zip(zp, "rover")
                    self.assertTrue(os.path.isfile(
                        os.path.join(real, "animations.json")))
                    self.assertFalse(os.path.exists(zp))
                    self.assertFalse(os.path.exists(real + ".tmp"))

    def test_install_rejects_bad_hash(self):
        with tempfile.TemporaryDirectory() as td:
            with tempfile.TemporaryDirectory() as ud:
                zp = self._make_zip(td, "rover")
                with mock.patch.object(cp, "USER_DATA_DIR", ud):
                    with self.assertRaises(RuntimeError):
                        cp._install_skin_zip(zp, "rover", expected="deadbeef")

    def test_install_handles_flat_zip(self):
        with tempfile.TemporaryDirectory() as td:
            with tempfile.TemporaryDirectory() as ud:
                zp = self._make_zip(td, "f1", with_inner_dir=False)
                with mock.patch.object(cp, "USER_DATA_DIR", ud):
                    real = cp._install_skin_zip(zp, "f1")
                    self.assertTrue(os.path.isfile(
                        os.path.join(real, "animations.json")))


class UpdateMarkerTests(unittest.TestCase):
    def test_consume_success_marker(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                p = os.path.join(td, "pending_update.txt")
                with open(p, "w", encoding="utf-8") as f:
                    f.write("0.3.2\nv0.3.3\n")
                self.assertEqual(cp._consume_update_success_marker(),
                                 ("0.3.2", "v0.3.3"))
                self.assertFalse(os.path.exists(p))
                self.assertIsNone(cp._consume_update_success_marker())
                with open(os.path.join(td, "update_failed.txt"), "w") as f:
                    f.write("0.3.3")
                self.assertEqual(cp._consume_update_failed_marker(), "0.3.3")


class HelperV033Tests(unittest.TestCase):
    def test_versioned_target_cleanup_autostart(self):
        with tempfile.TemporaryDirectory() as td:
            old = os.path.join(td, "ClippyPet-v0.3.2.exe")
            older = os.path.join(td, "ClippyPet-v0.2.10.exe")
            new = os.path.join(td, "ClippyPet-v0.3.3.exe")
            staged = os.path.join(td, "s.exe")
            with open(staged, "wb") as f:
                f.write(b"x")
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                h = cp._write_update_helper(
                    staged, old, old_pid=4242, new_target=new,
                    autostart=True, cleanup=[old, older])
            with open(h, encoding="mbcs") as f:
                text = f.read()
            self.assertIn('copy /y "%s" "%s"' % (staged, new), text)
            self.assertIn('start "" "%s"' % new, text)
            self.assertIn('del /q "%s" >nul 2>nul' % old, text)
            self.assertIn('del /q "%s" >nul 2>nul' % older, text)
            self.assertNotIn('del /q "%s" >nul 2>nul' % new, text)
            self.assertIn("reg add", text)
            self.assertIn("ClippyPet", text)
            self.assertIn("goto ok", text)
            self.assertIn(":ok", text)

    def test_in_place_keeps_custom_name_no_reg(self):
        with tempfile.TemporaryDirectory() as td:
            t = os.path.join(td, "MyPet.exe")
            s = os.path.join(td, "s.exe")
            with mock.patch.object(cp, "UPDATE_STAGE_DIR", td):
                h = cp._write_update_helper(s, t, old_pid=1, autostart=True)
            with open(h, encoding="mbcs") as f:
                text = f.read()
            self.assertIn('copy /y "%s" "%s"' % (s, t), text)
            self.assertNotIn("reg add", text)
            self.assertNotIn('del /q "%s" >nul 2>nul' % t, text)
            self.assertIn("goto copy_wait", text)    # 重试循环用 goto 避免 %c% 提前展开


if __name__ == "__main__":
    unittest.main(verbosity=2)

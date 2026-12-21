"""OTA 更新（GitHub Releases）回归测试：纯逻辑，无桌面、无真实网络。"""
import base64
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clippy_pet as cp


class Scheduler:
    """最小主线程调度器替身（与 test_optimizations 同法）。"""

    def __init__(self):
        self.jobs = {}
        self.serial = 0

    def after(self, delay, callback):
        self.serial += 1
        self.jobs[self.serial] = (delay, callback)
        return self.serial

    def after_cancel(self, token):
        self.jobs.pop(token, None)

    def run(self, token):
        _, callback = self.jobs.pop(token)
        callback()


def pet():
    x = cp.ClippyPet.__new__(cp.ClippyPet)
    x.root = Scheduler()
    x._quitting = False
    return x


def drain_until(x, predicate, timeout=5.0):
    """不断执行 Scheduler 里的任务直到 predicate() 为真（模拟主循环泵动）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        if x.root.jobs:
            x.root.run(next(iter(x.root.jobs)))
        else:
            time.sleep(0.02)
    return predicate()


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(cp._parse_version("v0.2.7"), (0, 2, 7))
        self.assertEqual(cp._parse_version("0.3"), (0, 3))
        self.assertEqual(cp._parse_version("v1.10.2-beta.1"), (1, 10, 2))
        self.assertEqual(cp._parse_version("v2"), (2,))
        self.assertIsNone(cp._parse_version(""))
        self.assertIsNone(cp._parse_version(None))
        self.assertIsNone(cp._parse_version("abc"))

    def test_is_newer(self):
        self.assertTrue(cp._is_newer("v0.2.7", "0.2.6"))
        self.assertTrue(cp._is_newer("0.3", "0.2.99"))
        self.assertTrue(cp._is_newer("v0.2.10", "0.2.9"))
        self.assertFalse(cp._is_newer("v0.2.6", "0.2.6"))
        self.assertFalse(cp._is_newer("v0.2.5", "0.2.6"))
        self.assertFalse(cp._is_newer("bad", "0.2.6"))
        self.assertFalse(cp._is_newer("v1.0", ""))


class AssetTests(unittest.TestCase):
    RELEASE = {"assets": [
        {"name": "ClippyPet-v0.2.7-windows.zip", "browser_download_url": "u1"},
        {"name": "ClippyPet-v0.2.7.exe", "browser_download_url": "u2"},
        {"name": "SHA256SUMS.txt", "browser_download_url": "u3"}]}

    def test_pick_update_assets(self):
        exe, sums = cp._pick_update_assets(self.RELEASE)
        self.assertEqual(exe["browser_download_url"], "u2")
        self.assertEqual(sums["browser_download_url"], "u3")

    def test_pick_update_assets_missing(self):
        self.assertEqual(cp._pick_update_assets({"assets": []}), (None, None))
        self.assertEqual(cp._pick_update_assets({}), (None, None))

    def test_expected_sha256(self):
        text = ("aaa  ClippyPet-v0.2.7.exe\n"
                "bbb  ClippyPet-v0.2.7-windows.zip\n")
        self.assertEqual(cp._expected_sha256(text, "ClippyPet-v0.2.7.exe"), "aaa")
        self.assertEqual(cp._expected_sha256("ccc *x.exe", "x.exe"), "ccc")
        self.assertIsNone(cp._expected_sha256(text, "other.exe"))
        self.assertIsNone(cp._expected_sha256(None, "x"))

    def test_short_err(self):
        self.assertEqual(cp._short_err(ValueError("boom\nmore")), "boom")
        self.assertLessEqual(len(cp._short_err(Exception("x" * 200))), 80)
        self.assertEqual(cp._short_err(None), "unknown")


class FakeResp(io.BytesIO):
    status = 200

    def getcode(self):
        return self.status

    def __init__(self, payload):
        super().__init__(payload)
        self.headers = {"Content-Length": str(len(payload))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class DownloadTests(unittest.TestCase):
    def test_download_to_writes_file_and_cleans_part(self):
        payload = b"clippy-bytes" * 1000
        seen = []
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "new.exe")
            with patch.object(cp.urllib.request, "urlopen",
                              lambda req, timeout=0: FakeResp(payload)):
                cp._download_to("https://example.invalid/x", dest,
                                progress_cb=seen.append)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), payload)
            self.assertFalse(os.path.exists(dest + ".part"))
        self.assertTrue(seen and seen[-1] >= 90)

    def test_download_to_failure_leaves_no_dest(self):
        def boom(req, timeout=0):
            raise OSError("network down")

        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "new.exe")
            with patch.object(cp.urllib.request, "urlopen", boom):
                with self.assertRaises(OSError):
                    cp._download_to("https://example.invalid/x", dest)
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_write_update_helper(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(cp, "UPDATE_STAGE_DIR", d):
                helper = cp._write_update_helper(
                    os.path.join(d, "new.exe"), os.path.join(d, "app.exe"))
            text = Path(helper).read_text(encoding="mbcs", errors="replace")
        self.assertIn("copy /y", text)
        self.assertIn("start", text)
        self.assertIn("ping -n", text)


class SettingsTests(unittest.TestCase):
    def test_validate_settings_ota_keys(self):
        out = cp._validate_settings({
            "auto_check_update": False,
            "last_update_check": "2026-12-20",
            "ota_dismissed": "v0.2.7",
            "last_update_check_x": "y" * 33})
        self.assertIs(out["auto_check_update"], False)
        self.assertEqual(out["last_update_check"], "2026-12-20")
        self.assertEqual(out["ota_dismissed"], "v0.2.7")
        self.assertNotIn("last_update_check_x", out)

    def test_validate_settings_rejects_bad_types(self):
        out = cp._validate_settings({"auto_check_update": "yes",
                                     "ota_dismissed": 7})
        self.assertNotIn("auto_check_update", out)
        self.assertNotIn("ota_dismissed", out)


class RenderTests(unittest.TestCase):
    def test_render_speech_png_accent(self):
        png = cp.render_speech_png(
            340, 200, 300, 160, "发现新版本 v0.2.7",
            ["检测到新版本！", "当前版本 v0.2.6。", "点击「立即更新」自动下载并安装。"],
            [("立即更新", "ota_update"), ("下载页", "ota_page"),
             ("以后再说", "ota_later")],
            "bottom", 150, accent=cp.OTA_ACCENT)
        from PIL import Image
        img = Image.open(io.BytesIO(base64.b64decode(png)))
        self.assertEqual(img.size, (340, 200))

    def test_render_speech_png_default_unchanged(self):
        png = cp.render_speech_png(300, 160, 260, 120, "T", ["x"], [],
                                   "bottom", 100)
        from PIL import Image
        img = Image.open(io.BytesIO(base64.b64decode(png)))
        self.assertEqual(img.size, (300, 160))


class BgCallTests(unittest.TestCase):
    def test_bg_call_returns_result(self):
        x = pet()
        box = {}

        def done(res, err):
            box["res"], box["err"] = res, err

        cp.ClippyPet._bg_call(x, lambda: 42, done)
        self.assertTrue(drain_until(x, lambda: "res" in box))
        self.assertEqual(box["res"], 42)
        self.assertIsNone(box["err"])

    def test_bg_call_error_path(self):
        x = pet()
        box = {}

        def done(res, err):
            box["err"] = err

        def boom():
            raise ValueError("net fail")

        cp.ClippyPet._bg_call(x, boom, done)
        self.assertTrue(drain_until(x, lambda: "err" in box))
        self.assertIsInstance(box["err"], ValueError)

    def test_bg_call_pump_stops_when_quitting(self):
        x = pet()
        cp.ClippyPet._bg_call(x, lambda: 1, lambda r, e: None)
        x._quitting = True
        time.sleep(0.3)          # 让 worker 线程完成并 put 结果
        for _ in range(200):
            if not x.root.jobs:
                break
            x.root.run(next(iter(x.root.jobs)))
        self.assertEqual(x.root.jobs, {})


if __name__ == "__main__":
    unittest.main()

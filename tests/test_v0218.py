# -*- coding: utf-8 -*-
"""v0.2.18 回归：点击穿透托盘保护 / 快捷键冲突留在气泡内 / 下载 416 续传 /
跨屏 DPI 刷新 / 单一主循环 / 免打扰 OTA / 设置回退 / 音量与自定义提示音 /
提醒历史 / 托盘状态提示。纯逻辑，无桌面无网络。"""
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clippy_pet as cp
from tests._helpers import Scheduler


class Root:
    """最小 Tk 根窗口替身。"""

    def __init__(self):
        self.geometry_str = ""
        self._w = 100
        self._h = 80

    def winfo_width(self):
        return self._w

    def winfo_height(self):
        return self._h

    def winfo_rootx(self):
        return 100

    def winfo_rooty(self):
        return 200

    def winfo_fpixels(self, _unit):
        return 96.0

    def wm_frame(self):
        return "0x1"

    def geometry(self, value=None):
        if value is not None:
            self.geometry_str = value
        return self.geometry_str


def pet():
    x = cp.ClippyPet.__new__(cp.ClippyPet)
    x.root = Root()
    x._quitting = x._dnd_active = False
    x.tr = lambda k, **kw: k
    x.say = Mock()
    x._ota_say = Mock()
    x._save_settings = Mock()
    x.bubble = None
    x._bubble_prio = 0
    x._bubble_queue = []
    x._say_swapping = False
    x._drag_moved = False
    x._tick_job = None
    x._tick_times = {}
    x._ota = None
    x._ota_pending = False
    x._tray_hidden = False
    x._tray_title = None
    x._tray = None
    x._clickthrough_on = False
    x._reminders_paused_until = 0.0
    x.dnd_on = False
    x.pin_on = True
    x.lang = "zh"
    x.skin = "clippy"
    x.zoom = 1.5
    x.hotkey_on = False
    x.hotkey_map = dict(cp.DEFAULT_HOTKEYS)
    x._history = []
    x.size = (100, 100)
    x.pos_x = None
    x.pos_y = None
    x.water_enabled = x.exercise_enabled = True
    x.water_interval = 45 * 60000
    x.exercise_interval = 60 * 60000
    x.water_job = x.exercise_job = x.pomo_job = x._dnd_job = None
    x._ota_job = None
    x.sound_on = True
    x.sound_choice = cp.SOUND_DEFAULT
    x.sound_volume = 100
    x.custom_sound = ""
    x.pomo_work_min, x.pomo_break_min = 25, 5
    x.auto_check_update = True
    x.last_update_check = ""
    x.ota_dismissed = ""
    x.update_mirror = ""
    x.update_check_hours = 24
    x.quiet_enabled = False
    x.quiet_start = 22
    x.quiet_end = 8
    x.quiet2_enabled = False
    x.quiet2_start = 12
    x.quiet2_end = 13
    x.snooze_min = 10
    x._hk_event_mode = False
    x._wake_h = 0
    x._wake_q = Mock()
    return x


class _Resp(io.BytesIO):
    def __init__(self, data, length, status=200):
        super().__init__(data)
        self.headers = {"Content-Length": str(length)}
        self.status = status

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class ClickThroughGuardTests(unittest.TestCase):
    def test_enable_refused_when_tray_is_unavailable(self):
        x = pet()
        x._tray = None
        x.clickthrough_var = Mock()
        with patch.object(cp._tray_mod, "set_clickthrough") as st:
            cp.ClippyPet._set_clickthrough(x, True)
        st.assert_not_called()
        self.assertFalse(x._clickthrough_on)
        x.clickthrough_var.set.assert_called_once_with(False)
        x.say.assert_called_once()
        self.assertEqual(x.say.call_args[0][0], "clickthrough_no_tray")

    def test_enable_still_works_when_tray_object_present(self):
        x = pet()
        x._tray = object()
        x.clickthrough_var = Mock()
        with patch.object(cp._tray_mod, "set_clickthrough",
                          return_value=True):
            cp.ClippyPet._set_clickthrough(x, True)
        self.assertTrue(x._clickthrough_on)
        self.assertEqual(x.say.call_args[0][0], "clickthrough_hint")


class HotkeyConflictTests(unittest.TestCase):
    def test_conflict_shows_inside_bubble_and_keeps_window(self):
        x = pet()
        x._start_hotkeys = Mock()
        calls = {}

        class FakeBubble:
            def __init__(self, *args, **kw):
                calls["args"] = args
                calls["kw"] = kw
                self.status = None

            def _set_status(self, msg):
                self.status = msg

        with patch.object(cp, "BubbleHotkeys", FakeBubble):
            cp.ClippyPet._hotkey_settings(x, from_menu=True)
        on_change = calls["args"][7]
        actions = list(cp.DEFAULT_HOTKEYS)
        a, b = actions[0], actions[1]
        combo = cp.DEFAULT_HOTKEYS[a]
        x.hotkey_map[b] = {"mods": list(combo["mods"]), "key": combo["key"]}
        result = on_change(b, combo["mods"], combo["key"])
        self.assertFalse(result)
        self.assertIn("hotkey_conflict", x.bubble.status)
        self.assertIsInstance(x.bubble, FakeBubble)   # 设置窗口未被 OTA 气泡顶掉
        x._ota_say.assert_not_called()
        x._start_hotkeys.assert_not_called()
        # 不冲突的组合返回 True 并落盘
        other = on_change(b, ["ctrl", "alt", "shift"], "F12")
        self.assertTrue(other)
        self.assertEqual(x.hotkey_map[b]["key"], "F12")
        x._save_settings.assert_called()
        x._start_hotkeys.assert_not_called()          # hotkey_on=False 时不重启钩子


class DownloadRangeTests(unittest.TestCase):
    def test_416_discards_stale_part_and_restarts(self):
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "x.bin")
            with open(dest + ".part", "wb") as f:
                f.write(b"stale-partial-data")
            payload = b"fresh-content" * 200
            seen = []

            def fake_urlopen(req, timeout=0):
                seen.append(req)
                if req.headers.get("Range"):
                    raise cp.urllib.error.HTTPError(
                        req.full_url, 416, "Range Not Satisfiable", None, None)
                return _Resp(payload, len(payload))

            with patch.object(cp.urllib.request, "urlopen", fake_urlopen):
                got = cp._download_to("https://github.com/x", dest)
            self.assertEqual(got, dest)
            with open(dest, "rb") as f:
                self.assertEqual(f.read(), payload)
            self.assertFalse(os.path.exists(dest + ".part"))
            self.assertEqual(len(seen), 2)
            self.assertIsNotNone(seen[0].headers.get("Range"))
            self.assertIsNone(seen[1].headers.get("Range"))


class DpiTests(unittest.TestCase):
    def tearDown(self):
        cp._set_ui_scale_value(1.0)

    def test_current_dpi_prefers_win32_then_falls_back(self):
        x = pet()
        with patch.object(cp, "_get_window_dpi", return_value=144):
            self.assertAlmostEqual(cp.ClippyPet._current_dpi_scale(x), 1.5)
        with patch.object(cp, "_get_window_dpi", return_value=0):
            x.root.winfo_fpixels = lambda _u: 120.0
            self.assertAlmostEqual(cp.ClippyPet._current_dpi_scale(x), 1.25)

    def test_refresh_dpi_rebuilds_frames_geometry_and_menu(self):
        x = pet()
        x.fw, x.fh, x.zoom = 80, 70, 2
        x._rebuild_cache = Mock()
        x._cur = {"f": "f_0_0"}
        x._photo = Mock(return_value="PHOTO")
        x._blank_img = "BLANK"
        x._img_item = 7
        x.canvas = Mock()
        x._build_menu = Mock()
        x._thumb_cache = {"clippy": object()}
        x._current_dpi_scale = Mock(return_value=1.5)
        cp._set_ui_scale_value(1.0)
        cp.ClippyPet._refresh_dpi(x)
        expected = cp._pet_pixel_size(80, 70, 2)
        self.assertEqual(x.size, expected)
        self.assertAlmostEqual(cp.UI_SCALE, 1.5)
        x._rebuild_cache.assert_called_once()
        x._photo.assert_called_once_with("f_0_0")
        x.canvas.itemconfig.assert_called_once_with(7, image="PHOTO")
        self.assertEqual(x.canvas.config.call_args.kwargs,
                         {"width": expected[0], "height": expected[1]})
        self.assertTrue(x.root.geometry_str.startswith(
            "%dx%d+" % (expected[0], expected[1])))
        x._build_menu.assert_called_once()
        self.assertEqual(x._thumb_cache, {})

    def test_refresh_dpi_noop_when_scale_unchanged(self):
        x = pet()
        x._current_dpi_scale = Mock(return_value=1.0)
        x._build_menu = Mock()
        cp._set_ui_scale_value(1.0)
        cp.ClippyPet._refresh_dpi(x)
        x._build_menu.assert_not_called()


class MainTickTests(unittest.TestCase):
    def _wire(self, x, root):
        x.root = root
        x._tray_pump = Mock()
        x._wake_pump = Mock()
        x._recheck_display = Mock()
        x._refresh_dpi = Mock()
        x._check_fullscreen = Mock()
        x._update_tray_status = Mock()

    def test_tick_runs_due_tasks_and_reschedules(self):
        x = pet()
        self._wire(x, Scheduler())
        x.dnd_on = False
        x._wake_h = 1
        x._tick_times = {}
        cp.ClippyPet._main_tick(x)
        x._tray_pump.assert_called_once()
        x._wake_pump.assert_called_once()
        x._recheck_display.assert_called_once()
        x._refresh_dpi.assert_called_once()
        x._update_tray_status.assert_called_once()
        x._check_fullscreen.assert_not_called()
        self.assertIn(x._tick_job, x.root.jobs)
        self.assertEqual(x.root.jobs[x._tick_job][0], 120)

        x.root.jobs.clear()
        x.dnd_on = True
        x._tick_times = {}
        cp.ClippyPet._main_tick(x)
        x._check_fullscreen.assert_called_once()
        self.assertIn(x._tick_job, x.root.jobs)

    def test_tick_reschedules_after_exception(self):
        x = pet()
        self._wire(x, Scheduler())
        x._tray_pump = Mock(side_effect=RuntimeError("boom"))
        x._tick_times = {}
        with self.assertLogs("clippy_pet", level="ERROR"):
            cp.ClippyPet._main_tick(x)
        self.assertIn(x._tick_job, x.root.jobs)


class PendingOtaTests(unittest.TestCase):
    def test_dnd_check_defers_until_dnd_ends(self):
        x = pet()
        x._ota = {"tag": "v9.9.9", "notes": "release notes"}
        x._ota_pending = True
        x._dnd_active = True
        x._set_tray_badge = Mock()
        cp.ClippyPet._flush_pending_ota(x)
        x._ota_say.assert_not_called()
        self.assertTrue(x._ota_pending)
        x._dnd_active = False
        cp.ClippyPet._flush_pending_ota(x)
        x._ota_say.assert_called_once()
        self.assertFalse(x._ota_pending)
        x._set_tray_badge.assert_called_with(True)
        _args, kw = x._ota_say.call_args
        self.assertEqual(kw.get("title"), "ota_found_title")
        self.assertEqual(len(kw.get("buttons")), 3)

    def test_tray_hidden_defers_flush(self):
        x = pet()
        x._ota = {"tag": "v9.9.9", "notes": ""}
        x._ota_pending = True
        x._tray_hidden = True
        x._set_tray_badge = Mock()
        cp.ClippyPet._flush_pending_ota(x)
        x._ota_say.assert_not_called()
        x._tray_hidden = False
        cp.ClippyPet._flush_pending_ota(x)
        x._ota_say.assert_called_once()


class SettingsFallbackTests(unittest.TestCase):
    def test_save_falls_back_to_user_dir_when_app_dir_unwritable(self):
        x = pet()
        x._notify_settings_fallback = Mock()
        with tempfile.TemporaryDirectory() as td:
            blocker = os.path.join(td, "blocker")
            with open(blocker, "w") as f:
                f.write("x")
            primary = os.path.join(blocker, "settings.json")
            fallback = os.path.join(td, "user", "settings.json")
            with patch.object(cp, "SETTINGS_FILE", primary), \
                    patch.object(cp, "DEFAULT_SETTINGS_FILE", fallback):
                ok = cp.ClippyPet._save_settings(x)
            self.assertTrue(ok)
            self.assertTrue(os.path.isfile(fallback))
            x._notify_settings_fallback.assert_called_once()

    def test_notify_fallback_only_once_and_deferred(self):
        x = pet()
        x.root = Scheduler()
        x.say = Mock()
        cp.ClippyPet._notify_settings_fallback(x)
        cp.ClippyPet._notify_settings_fallback(x)
        self.assertEqual(len(x.root.jobs), 1)
        x.root.run(next(iter(x.root.jobs)))
        x.say.assert_called_once()
        self.assertEqual(x.say.call_args[0][0], "settings_fallback_msg")


class SoundAndHistoryTests(unittest.TestCase):
    def test_volume_changes_synth_and_is_cached_per_volume(self):
        from clippy_sound import ensure_sound_wav
        with tempfile.TemporaryDirectory() as td:
            p100 = ensure_sound_wav("ding", cp.SOUND_TONES, td, 100)
            p50 = ensure_sound_wav("ding", cp.SOUND_TONES, td, 50)
            self.assertTrue(p100 and p50)
            self.assertNotEqual(p100, p50)
            self.assertIn("_v3_100", p100)
            self.assertIn("_v3_50", p50)
            self.assertEqual(ensure_sound_wav("ding", cp.SOUND_TONES, td, 50),
                             p50)
            with open(p100, "rb") as f:
                d100 = f.read()
            with open(p50, "rb") as f:
                d50 = f.read()
            self.assertEqual(len(d100), len(d50))     # 仅幅度不同，帧数一致
            self.assertNotEqual(d100, d50)
            self.assertIsNone(ensure_sound_wav("nope", cp.SOUND_TONES, td))

    def test_custom_sound_plays_file_or_falls_back(self):
        try:
            import winsound
        except ImportError:
            self.skipTest("winsound unavailable")
        x = pet()
        with tempfile.TemporaryDirectory() as td:
            wav = os.path.join(td, "mine.wav")
            with open(wav, "wb") as f:
                f.write(b"RIFF")
            x.sound_choice = "custom"
            x.custom_sound = wav
            with patch("winsound.PlaySound") as ps:
                cp.ClippyPet._play_sound(x, preview=True)
            ps.assert_called_once_with(
                wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
        x.root.bell = Mock()
        x.custom_sound = os.path.join(td, "missing.wav")
        with patch("winsound.PlaySound") as ps:
            cp.ClippyPet._play_sound(x, preview=True)
        ps.assert_not_called()
        x.root.bell.assert_called_once()

    def test_validate_sound_and_history_fields(self):
        out = cp._validate_settings({
            "sound_choice": "custom", "sound_volume": 50,
            "custom_sound": "C:/x.wav",
            "history": [{"time": "t", "title": "a", "text": "b"}] * 35,
        })
        self.assertEqual(out["sound_choice"], "custom")
        self.assertEqual(out["sound_volume"], 50)
        self.assertEqual(out["custom_sound"], "C:/x.wav")
        self.assertEqual(len(out["history"]), 30)
        bad = cp._validate_settings({
            "sound_volume": 5, "custom_sound": "x" * 300,
            "history": "not-a-list",
        })
        self.assertNotIn("sound_volume", bad)
        self.assertNotIn("custom_sound", bad)
        self.assertNotIn("history", bad)

    def test_history_caps_and_shows_recent(self):
        x = pet()
        for i in range(35):
            cp.ClippyPet._add_history(x, "T%d" % i, "M%d" % i)
        self.assertEqual(len(x._history), 30)
        self.assertEqual(x._history[0]["text"], "M5")
        self.assertEqual(x._history[-1]["text"], "M34")
        self.assertEqual(x._save_settings.call_count, 35)
        cp.ClippyPet._show_history(x)
        text = x.say.call_args[0][0]
        self.assertIn("M34", text)
        self.assertIn("M29", text)
        self.assertNotIn("M28", text)
        y = pet()
        cp.ClippyPet._show_history(y)
        self.assertEqual(y.say.call_args[0][0], "history_empty")

    def test_show_bubble_records_only_priority_notifications(self):
        x = pet()
        x._add_history = Mock()
        x._on_action = Mock()

        class FakeSpeech:
            def __init__(self, *a, **kw):
                pass

        with patch.object(cp, "SpeechBubble", FakeSpeech):
            cp.ClippyPet._show_bubble(x, "toast", priority=10)
            x._add_history.assert_not_called()
            cp.ClippyPet._show_bubble(x, "reminder", title="T", priority=25)
            x._add_history.assert_called_once_with("T", "reminder")


class TrayStatusTests(unittest.TestCase):
    def test_tooltip_tracks_dnd_pause_clickthrough_hidden(self):
        x = pet()
        x._tray = Mock()
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "Clippy Pet")
        x._dnd_active = True
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "tray_status_dnd")
        x._dnd_active = False
        x._reminders_paused_until = time.time() + 60
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "tray_status_paused")
        x._reminders_paused_until = 0.0
        x._clickthrough_on = True
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "tray_status_clickthrough")
        x._clickthrough_on = False
        x._tray_hidden = True
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "tray_status_hidden")
        # 状态不变时不重复设置 title
        x._tray.title = "unchanged"
        x._tray_title = "Clippy Pet"
        x._tray_hidden = False
        cp.ClippyPet._update_tray_status(x)
        self.assertEqual(x._tray.title, "unchanged")


class RenderGeometryTests(unittest.TestCase):
    def _render(self, w, h, **kw):
        import base64
        from PIL import Image
        data = cp.render_bubble_png(w, h, "Title", "Work", "Break",
                                    "OK", "Cancel", **kw)
        return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")

    def tearDown(self):
        cp._set_ui_scale_value(1.0)

    def test_body_size_parameter_extends_background(self):
        cp._set_ui_scale_value(1.0)
        # 默认 body 固定 300×152：画布加宽到 360 时右侧 340 仍是色键
        im = self._render(360, 174)
        self.assertEqual(im.getpixel((340, 100)), cp.MAGENTA)
        # 显式 body_w=360：右侧成为气泡底色，且标题随宽度居中
        im2 = self._render(360, 174, body_w=360, body_h=152)
        self.assertNotEqual(im2.getpixel((340, 100)), cp.MAGENTA)
        self.assertEqual(im2.getpixel((356, 100)), (16, 16, 16))  # 右边框

    def test_body_height_parameter_moves_buttons_up(self):
        cp._set_ui_scale_value(1.0)
        # 默认 body_h=152 时画布底部 170 在尾巴/透明区之外，按钮位于 y=112..140
        tall = self._render(300, 194, body_h=194)
        self.assertNotEqual(tall.getpixel((105, 160)), cp.MAGENTA)
        default = self._render(300, 174)
        self.assertEqual(default.getpixel((105, 160)), cp.MAGENTA)


if __name__ == "__main__":
    unittest.main()

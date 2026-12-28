# -*- coding: utf-8 -*-
"""v0.2.8 之后的 P0/P1/P2 回归：下载完整性 / asset digest / URL 白名单 /
自动检查日期节流 / 助手备份回滚与日志 / 气泡优先级队列 / 安静时段 / 暂停提醒 /
可配置稍后提醒 / 窗口位置持久化 / 设置备份恢复。纯逻辑，无桌面无网络。"""
import io
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clippy_pet as cp
from tests._helpers import Scheduler


class FakeRoot:
    """最小 Tk 根窗口替身：调度器 + geometry/尺寸。"""

    def __init__(self, width=100, height=80):
        self.jobs = {}
        self.serial = 0
        self.geometry_str = ""
        self._w, self._h = width, height

    def after(self, delay, callback):
        self.serial += 1
        self.jobs[self.serial] = (delay, callback)
        return self.serial

    def after_cancel(self, token):
        self.jobs.pop(token, None)

    def run(self, token):
        _, callback = self.jobs.pop(token)
        callback()

    def update_idletasks(self):
        pass

    def winfo_width(self):
        return self._w

    def winfo_height(self):
        return self._h

    def winfo_rootx(self):
        return 100

    def winfo_rooty(self):
        return 200

    def winfo_x(self):
        return 0

    def winfo_y(self):
        return 0

    def geometry(self, value=None):
        if value is not None:
            self.geometry_str = value
        return self.geometry_str


def pet():
    x = cp.ClippyPet.__new__(cp.ClippyPet)
    x.root = FakeRoot()
    x._quitting = x._dnd_active = x._skin_switching = False
    x._update_busy = False
    x._ota_downloading = False
    x._ota = None
    x._ota_job = None
    x.auto_check_update = True
    x.last_update_check = ""
    x.ota_dismissed = ""
    x.update_mirror = ""
    x.update_check_hours = 24
    x.tr = lambda k, **kw: k
    x.say = Mock()
    x._ota_say = Mock()
    x._save_settings = Mock()
    x.bubble = None
    x._bubble_prio = 0
    x._bubble_queue = []
    x._say_swapping = False
    x.size = (100, 100)
    x.pos_x = None
    x.pos_y = None
    x._drag_moved = False
    x._drag = None
    x.water_enabled = x.exercise_enabled = True
    x.water_interval = 25 * 60000
    x.exercise_interval = 30 * 60000
    x.water_job = x.exercise_job = None
    x._alert = Mock()
    x.snooze_min = 10
    x.quiet_enabled = False
    x.quiet_start = 22
    x.quiet_end = 8
    x.quiet2_enabled = False
    x.quiet2_start = 12
    x.quiet2_end = 13
    x._reminders_paused_until = 0.0
    x.pomo_work_min, x.pomo_break_min = 25, 5
    x.pin_on, x.dnd_on, x.lang, x.zoom = True, False, "zh", 1.5
    x.skin = "clippy"
    x.hotkey_on = False
    x.hotkey_map = {}
    x.sound_on = True
    x.sound_choice = cp.SOUND_DEFAULT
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


class DownloadIntegrityTests(unittest.TestCase):
    def test_incomplete_download_raises_and_cleans(self):
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "x.exe")
            payload = b"abc" * 100
            resp = _Resp(payload, len(payload) + 10)
            with patch.object(cp.urllib.request, "urlopen",
                              lambda req, timeout=0: resp):
                with self.assertRaises(IOError):
                    cp._download_to("https://github.com/x", dest)
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_asset_digest(self):
        good = "sha256:" + "a" * 64
        self.assertEqual(cp._expected_digest({"digest": good}), "a" * 64)
        self.assertEqual(cp._expected_digest(
            {"digest": "sha256:" + "A" * 64}), "a" * 64)
        self.assertIsNone(cp._expected_digest({"digest": "md5:abc"}))
        self.assertIsNone(cp._expected_digest({"digest": "sha256:" + "z" * 64}))
        self.assertIsNone(cp._expected_digest({}))
        self.assertIsNone(cp._expected_digest(None))

    def test_allowed_update_url(self):
        ok = "https://github.com/a/b/releases/download/v1/x.exe"
        self.assertTrue(cp._is_allowed_update_url(ok))
        self.assertTrue(cp._is_allowed_update_url(
            "https://objects.githubusercontent.com/x"))
        self.assertFalse(cp._is_allowed_update_url("http://github.com/x"))
        self.assertFalse(cp._is_allowed_update_url(
            "https://github.com.evil.example/x"))
        self.assertFalse(cp._is_allowed_update_url("not a url"))


class CheckUpdateTests(unittest.TestCase):
    def test_auto_check_records_date_even_when_newer(self):
        x = pet()
        x._ota_say = cp.ClippyPet._ota_say.__get__(x, cp.ClippyPet)
        x.say = Mock()
        release = {"tag_name": "v9.9.9", "html_url": "https://x",
                   "assets": [], "body": "- Fixed a thing"}
        with patch.object(cp, "_fetch_release_latest", return_value=release):
            cp.ClippyPet._check_updates(x, manual=False)
            deadline = time.time() + 5.0
            while time.time() < deadline and x._ota is None:
                if x.root.jobs:
                    x.root.run(next(iter(x.root.jobs)))
                else:
                    time.sleep(0.02)
        self.assertEqual(x._ota["tag"], "v9.9.9")
        self.assertEqual(x.last_update_check, time.strftime("%Y-%m-%d"))
        x._save_settings.assert_called()
        self.assertTrue(x.say.called)          # OTA 发现新版气泡
        self.assertFalse(x._update_busy)

    def test_busy_download_message(self):
        x = pet()
        x._update_busy = True
        x._ota_downloading = True
        cp.ClippyPet._check_updates(x, manual=True)
        self.assertEqual(x._ota_say.call_args[0][0], "ota_busy_download")
        x._ota_downloading = False
        x._ota_say.reset_mock()
        cp.ClippyPet._check_updates(x, manual=True)
        self.assertEqual(x._ota_say.call_args[0][0], "ota_checking")


class HelperHardeningTests(unittest.TestCase):
    def _text(self, helper):
        return Path(helper).read_text(encoding="mbcs", errors="replace")

    def test_in_place_helper_backup_log_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            target = os.path.join(td, "MyPet.exe")
            staged = os.path.join(td, "new.exe")
            with patch.object(cp, "UPDATE_STAGE_DIR", td):
                helper = cp._write_update_helper(staged, target, old_pid=1)
            text = self._text(helper)
        self.assertIn("MyPet.exe.bak", text)
        self.assertIn("install.log", text)
        self.assertIn('start "" "%s"' % target, text)
        self.assertIn("copy /y", text)
        self.assertIn("goto ok", text)
        self.assertIn('set "_PYI_APPLICATION_HOME_DIR="', text)
        self.assertIn('set "_PYI_PARENT_PROCESS_LEVEL="', text)

    def test_versioned_helper_relaunches_old_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            old = os.path.join(td, "ClippyPet-v0.2.7.exe")
            new = os.path.join(td, "ClippyPet-v0.2.8.exe")
            staged = os.path.join(td, "new.exe")
            with patch.object(cp, "UPDATE_STAGE_DIR", td):
                helper = cp._write_update_helper(
                    staged, old, old_pid=1, new_target=new)
            text = self._text(helper)
        self.assertIn('start "" "%s"' % old, text)
        self.assertNotIn(".bak", text)


class QuietHoursTests(unittest.TestCase):
    def test_in_quiet_range(self):
        self.assertTrue(cp._in_quiet_range(23, 22, 8))
        self.assertTrue(cp._in_quiet_range(7, 22, 8))
        self.assertFalse(cp._in_quiet_range(8, 22, 8))
        self.assertFalse(cp._in_quiet_range(12, 22, 8))
        self.assertTrue(cp._in_quiet_range(12, 12, 14))
        self.assertTrue(cp._in_quiet_range(13, 12, 14))
        self.assertFalse(cp._in_quiet_range(14, 12, 14))
        self.assertFalse(cp._in_quiet_range(5, 8, 8))     # start==end 不生效

    def test_quiet_seconds_left(self):
        ts = time.mktime((2026, 1, 15, 23, 30, 0, 0, 0, -1))
        self.assertEqual(cp._quiet_seconds_left(ts, 22, 8), 8 * 3600 + 1800)
        noon = time.mktime((2026, 1, 15, 12, 0, 0, 0, 0, -1))
        self.assertEqual(cp._quiet_seconds_left(noon, 10, 14), 7200)
        self.assertEqual(cp._quiet_seconds_left(noon, 22, 8), 0)

    def test_deferred_ms_handles_pause_and_quiet(self):
        x = pet()
        ts = time.mktime((2026, 1, 15, 12, 0, 0, 0, 0, -1))
        x._reminders_paused_until = ts + 90
        self.assertGreaterEqual(x._reminder_deferred_ms(ts), 85000)
        self.assertLessEqual(x._reminder_deferred_ms(ts), 90000)
        x._reminders_paused_until = 0.0
        x.quiet_enabled = True
        x.quiet_start, x.quiet_end = 10, 14
        self.assertEqual(x._reminder_deferred_ms(ts), 2 * 3600 * 1000)
        x.quiet_enabled = False
        self.assertEqual(x._reminder_deferred_ms(ts), 0)

    def test_fire_water_deferred_during_quiet(self):
        x = pet()
        hour = time.localtime().tm_hour
        x.quiet_enabled = True
        x.quiet_start, x.quiet_end = hour, (hour + 1) % 24
        cp.ClippyPet._fire_water(x)
        x._alert.assert_not_called()
        x.say.assert_not_called()
        self.assertIsNotNone(x.water_job)

    def test_pause_reminders(self):
        x = pet()
        x._reminders_paused_until = time.time() + 120
        cp.ClippyPet._fire_exercise(x)
        x._alert.assert_not_called()
        x.say.assert_not_called()
        self.assertIsNotNone(x.exercise_job)
        before = time.time()
        cp.ClippyPet._pause_reminders(x, 30)
        self.assertGreaterEqual(x._reminders_paused_until, before + 1799)
        cp.ClippyPet._pause_reminders(x, 0)
        self.assertEqual(x._reminders_paused_until, 0.0)

    def test_snooze_uses_configured_minutes(self):
        x = pet()
        x.snooze_min = 5
        cp.ClippyPet._on_action(x, "water_snooze")
        self.assertTrue(x.water_job)
        delay, _cb = x.root.jobs[x.water_job]
        self.assertEqual(delay, 5 * 60 * 1000)
        self.assertEqual(x.say.call_args[0][0], "snooze_msg")


class ChildEnvTests(unittest.TestCase):
    def test_clean_child_env_strips_pyinstaller_vars(self):
        src = {"_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI123456",
               "_PYI_PARENT_PROCESS_LEVEL": "1",
               "_PYI_ARCHIVE_FILE": "x", "_PYI_SPLASH_IPC": "1",
               "_MEIPASS": "x", "_MEIPASS2": "x",
               "PATH": "keep-me"}
        out = cp._clean_child_env(src)
        for key in ("_PYI_APPLICATION_HOME_DIR", "_PYI_PARENT_PROCESS_LEVEL",
                    "_PYI_ARCHIVE_FILE", "_PYI_SPLASH_IPC",
                    "_MEIPASS", "_MEIPASS2"):
            self.assertNotIn(key, out)
        self.assertEqual(out["PATH"], "keep-me")
        self.assertIn("_PYI_APPLICATION_HOME_DIR", src)   # 不改原字典

    def test_ota_install_popen_gets_clean_env(self):
        x = pet()
        x.autostart_on = False
        x._ota_say = Mock()
        with tempfile.TemporaryDirectory() as td, \
                patch.object(cp, "UPDATE_STAGE_DIR", td), \
                patch.object(cp.subprocess, "Popen",
                             return_value=Mock(pid=42)) as popen, \
                patch.dict(cp.os.environ, {
                    "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI999999",
                    "_PYI_PARENT_PROCESS_LEVEL": "1",
                    "_MEIPASS": r"C:\Temp\_MEI999999",
                    "CLIPPY_TEST_KEEP": "1"}, clear=False):
            cp.ClippyPet._ota_install(x, "v0.2.9",
                                      os.path.join(td, "ClippyPet-v0.2.9.exe"))
        popen.assert_called_once()
        env = popen.call_args.kwargs["env"]
        self.assertNotIn("_PYI_APPLICATION_HOME_DIR", env)
        self.assertNotIn("_PYI_PARENT_PROCESS_LEVEL", env)
        self.assertNotIn("_MEIPASS", env)
        self.assertEqual(env.get("CLIPPY_TEST_KEEP"), "1")
        x._ota_say.assert_called()


class WindowAndSettingsTests(unittest.TestCase):
    def test_validate_new_settings(self):
        good = {"pos_x": 123, "pos_y": -50, "quiet_enabled": True,
                "quiet_start": 23, "quiet_end": 7, "snooze_min": 5}
        self.assertEqual(cp._validate_settings(good), good)
        bad = {"pos_x": 1.5, "pos_y": "1", "quiet_start": 24,
               "quiet_end": -1, "snooze_min": 0, "quiet_enabled": "yes"}
        self.assertEqual(cp._validate_settings(bad), {})

    def test_place_window_restores_and_clamps(self):
        x = pet()
        x.pos_x, x.pos_y = 200, 300
        with patch.object(cp, "_virtual_screen", return_value=(0, 0, 1920, 1080)):
            cp.ClippyPet._place_window(x)
        self.assertEqual(x.root.geometry_str, "+200+300")
        x.pos_x, x.pos_y = 5000, 5000
        with patch.object(cp, "_virtual_screen", return_value=(0, 0, 1920, 1080)):
            cp.ClippyPet._place_window(x)
        self.assertEqual((x.pos_x, x.pos_y), (1780, 920))
        self.assertEqual(x.root.geometry_str, "+1780+920")

    def test_drag_updates_position_and_saves(self):
        x = pet()
        x._drag = (10, 20)
        event = types.SimpleNamespace(x_root=60, y_root=80, x=50, y=60)
        cp.ClippyPet._drag_move(x, event)
        self.assertEqual((x.pos_x, x.pos_y), (50, 60))
        self.assertTrue(x._drag_moved)
        cp.ClippyPet._drag_end(x, None)
        x._save_settings.assert_called_once()
        self.assertFalse(x._drag_moved)

    def test_settings_backup_and_restore(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "settings.json")
            with patch.object(cp, "SETTINGS_FILE", path):
                x = pet()
                x.lang = "en"
                self.assertTrue(cp.ClippyPet._save_settings.__get__(
                    x, cp.ClippyPet)())
                data = json.loads(Path(path).read_text(encoding="utf-8"))
                self.assertEqual(data["lang"], "en")
                self.assertEqual(data["quiet_start"], 22)
                self.assertEqual(data["snooze_min"], 10)
                x.lang = "zh"
                self.assertTrue(cp.ClippyPet._save_settings.__get__(
                    x, cp.ClippyPet)())
                self.assertEqual(cp._load_settings()["lang"], "zh")
                Path(path).write_text("{broken", encoding="utf-8")
                with self.assertLogs(cp.logger, level="ERROR"):
                    data = cp._load_settings()
                self.assertEqual(data["lang"], "en")


class FakeBubble:
    def __init__(self, master, text, buttons, on_action, hide_cb,
                 auto_hide_ms, anchor, title, accent):
        self.text = text
        self.buttons = buttons
        self.hide_cb = hide_cb
        self.auto_hide_ms = auto_hide_ms
        self.title = title
        self.accent = accent

    def hide(self):
        self.hide_cb()

    def winfo_exists(self):
        return True

    def geometry(self, _value=None):
        pass

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0


class BubblePriorityTests(unittest.TestCase):
    def test_low_priority_queued_then_shown_after_close(self):
        with patch.object(cp, "SpeechBubble", FakeBubble):
            x = pet()
            x.say = cp.ClippyPet.say.__get__(x, cp.ClippyPet)
            x._ota_say = cp.ClippyPet._ota_say.__get__(x, cp.ClippyPet)
            x._ota_say("ota prompt", buttons=[("x", "ota_update")],
                       auto_hide_ms=None, title="t")
            self.assertEqual(x.bubble.text, "ota prompt")
            x.say("ordinary toast", auto_hide_ms=3000)
            self.assertEqual(x.bubble.text, "ota prompt")
            self.assertEqual(len(x._bubble_queue), 1)
            x.bubble.hide()                  # 关闭高优先级气泡
            self.assertIsNone(x.bubble)
            self.assertTrue(x.root.jobs)     # _drain_bubbles 已排队
            x.root.run(next(iter(x.root.jobs)))
            self.assertEqual(x.bubble.text, "ordinary toast")
            self.assertEqual(x._bubble_prio, 10)
            self.assertEqual(x._bubble_queue, [])

    def test_higher_priority_replaces_current(self):
        with patch.object(cp, "SpeechBubble", FakeBubble):
            x = pet()
            x.say = cp.ClippyPet.say.__get__(x, cp.ClippyPet)
            x.say("toast", priority=10)
            x.say("important", priority=25)
            self.assertEqual(x.bubble.text, "important")
            self.assertEqual(x._bubble_prio, 25)
            self.assertEqual(x._bubble_queue, [])

    def test_dnd_suppresses_and_keeps_queue(self):
        with patch.object(cp, "SpeechBubble", FakeBubble):
            x = pet()
            x.say = cp.ClippyPet.say.__get__(x, cp.ClippyPet)
            x.say("one", priority=10)
            x._dnd_active = True
            x.say("while dnd", priority=30)
            self.assertEqual(x.bubble.text, "one")
            self.assertEqual(x._bubble_queue, [])

    def test_expired_low_priority_message_dropped(self):
        with patch.object(cp, "SpeechBubble", FakeBubble):
            x = pet()
            x.say = cp.ClippyPet.say.__get__(x, cp.ClippyPet)
            x.say("ota", priority=30, auto_hide_ms=None)  # no expiry
            x.say("stale toast", priority=10)     # priority 10, expires
            # force expiry
            x._bubble_queue[0] = (10, time.time() - 400, "stale toast",
                                  [], 3000, None, None, time.time() - 100)
            x.bubble.hide()
            x.root.run(next(iter(x.root.jobs)))
            self.assertIsNone(x.bubble)
            self.assertEqual(x._bubble_queue, [])


class MeiSweepTests(unittest.TestCase):
    def test_pid_candidates(self):
        self.assertEqual(cp._mei_pid_candidates("_MEI231762"), [231762, 23176])
        self.assertEqual(cp._mei_pid_candidates("_MEI438882"), [438882, 43888])
        self.assertEqual(cp._mei_pid_candidates("_MEI1234"), [1234, 123])
        self.assertEqual(cp._mei_pid_candidates("_MEInope"), [])

    def test_sweep_keeps_live_instance_and_removes_stale(self):
        if sys.platform != "win32":
            self.skipTest("Windows OpenProcess only")
        with tempfile.TemporaryDirectory() as td:
            live = os.path.join(td, "_MEI%d2" % os.getpid())
            dead = os.path.join(td, "_MEI9999992")
            for d in (live, dead):
                os.makedirs(d)
                os.utime(d, (time.time() - 7200, time.time() - 7200))
            with patch.object(cp.tempfile, "gettempdir", return_value=td):
                cp._sweep_stale_mei(1.0)
            self.assertTrue(os.path.isdir(live),
                            "live instance _MEI directory was deleted")
            self.assertFalse(os.path.isdir(dead),
                             "stale _MEI directory was not removed")


class ReleaseNotesTests(unittest.TestCase):
    def test_multi_line_notes(self):
        body = ("# v1\n\n- **Feature**: fix bubbles\n"
                "- second important change\n- third item ignored")
        self.assertEqual(
            cp._release_notes_text(body, max_lines=2),
            "Feature: fix bubbles\nsecond important change")
        self.assertEqual(cp._release_notes_text(None), "")
        self.assertEqual(cp._release_notes_text("# only heading"), "")


class HotkeyConflictTests(unittest.TestCase):
    def test_conflict_detection(self):
        m = {"save": {"mods": ["Ctrl"], "key": "s"},
             "print": {"mods": ["Ctrl", "Shift"], "key": "p"}}
        self.assertEqual(cp._hotkey_conflict(m, "print", ["Ctrl"], "s"), "save")
        self.assertEqual(cp._hotkey_conflict(m, "print", ["ctrl"], "S"), "save")
        self.assertIsNone(cp._hotkey_conflict(m, "print", ["Ctrl"], "x"))
        self.assertIsNone(cp._hotkey_conflict(m, "save", ["Ctrl"], "s"))
        self.assertIsNone(cp._hotkey_conflict(m, "print",
                                              ["Ctrl", "Shift"], "p"))


class SecondQuietPeriodTests(unittest.TestCase):
    def test_validate_and_defer(self):
        good = {"quiet2_enabled": True, "quiet2_start": 0, "quiet2_end": 23}
        self.assertEqual(cp._validate_settings(good), good)
        self.assertEqual(cp._validate_settings(
            {"quiet2_start": 24, "quiet2_end": -1, "quiet2_enabled": "yes"}), {})
        x = pet()
        x.quiet2_enabled = True
        x.quiet2_start, x.quiet2_end = 12, 13
        ts = time.mktime((2026, 1, 15, 12, 0, 0, 0, 0, -1))
        self.assertEqual(x._reminder_deferred_ms(ts), 3600 * 1000)


class UpdateCancelTests(unittest.TestCase):
    def test_download_cancel_before_start(self):
        import threading
        ev = threading.Event()
        ev.set()
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "x.exe")
            with self.assertRaises(RuntimeError) as cm:
                cp._download_to("https://github.com/x", dest, cancel=ev)
            self.assertIn("cancelled", str(cm.exception).lower())
            self.assertFalse(os.path.exists(dest))
            self.assertFalse(os.path.exists(dest + ".part"))

    def test_on_ota_cancel_sets_event_when_downloading(self):
        import threading
        x = pet()
        x._ota_downloading = True
        ev = threading.Event()
        x._ota_cancel_event = ev
        cp.ClippyPet._on_ota_cancel(x)
        self.assertTrue(ev.is_set())
        ev2 = threading.Event()
        x._ota_downloading = False
        x._ota_cancel_event = ev2
        cp.ClippyPet._on_ota_cancel(x)
        self.assertFalse(ev2.is_set())


class DiagRotationTests(unittest.TestCase):
    def test_rotate_big_diag_file_once(self):
        with tempfile.TemporaryDirectory() as td:
            log = os.path.join(td, "pet_diag.log")
            with open(log, "wb") as f:
                f.write(b"x" * (cp.DIAG_LOG_MAX_BYTES + 1))
            with patch.object(cp, "DIAG_LOG", log), \
                    patch.object(cp, "APP_DIR", td), \
                    patch.object(cp, "_diag_rotated", False):
                cp._rotate_diag_once()
            self.assertTrue(os.path.exists(log + ".1"))
            self.assertFalse(os.path.exists(log))


class ResetPositionTests(unittest.TestCase):
    def test_reset_position_bottom_right(self):
        x = pet()
        x.pos_x, x.pos_y = 5, 6
        with patch.object(cp, "_virtual_screen",
                          return_value=(0, 0, 1920, 1080)):
            cp.ClippyPet._reset_position(x)
        self.assertEqual((x.pos_x, x.pos_y), (1780, 920))
        x._save_settings.assert_called_once()
        self.assertTrue(x.say.called)


class SkinRootTests(unittest.TestCase):
    def _make_zip(self, td, sid):
        import zipfile
        zp = os.path.join(td, "ClippyPet-skin-%s.zip" % sid)
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr(sid + "/animations.json", "{}")
            z.writestr(sid + "/frames/f_0_0.png", "x")
        return zp

    def test_onefile_skins_install_next_to_exe(self):
        with tempfile.TemporaryDirectory() as td:
            exe = os.path.join(td, "ClippyPet-v0.2.10.exe")
            open(exe, "wb").close()
            zp = self._make_zip(td, "rover")
            with patch.object(cp, "USER_DATA_DIR", os.path.join(td, "ud")), \
                    patch.object(cp.sys, "frozen", True, create=True), \
                    patch.object(cp.sys, "executable", exe):
                self.assertEqual(cp._skin_root(), os.path.join(td, "skins"))
                real = cp._install_skin_zip(zp, "rover")
                self.assertEqual(real, os.path.join(td, "skins", "rover"))
                self.assertTrue(os.path.isfile(
                    os.path.join(real, "animations.json")))

    def test_onedir_and_source_use_user_data_dir(self):
        with tempfile.TemporaryDirectory() as td:
            exe = os.path.join(td, "ClippyPet-v0.2.10.exe")
            open(exe, "wb").close()
            os.makedirs(os.path.join(td, "_internal"))
            ud = os.path.join(td, "ud")
            with patch.object(cp, "USER_DATA_DIR", ud), \
                    patch.object(cp.sys, "frozen", True, create=True), \
                    patch.object(cp.sys, "executable", exe):
                self.assertEqual(cp._skin_root(),
                                 os.path.join(ud, "skins"))
            with patch.object(cp, "USER_DATA_DIR", ud), \
                    patch.object(cp.sys, "frozen", False, create=True):
                self.assertEqual(cp._skin_root(),
                                 os.path.join(ud, "skins"))

    def test_resolve_searches_exe_skins_then_legacy(self):
        with tempfile.TemporaryDirectory() as td:
            exe = os.path.join(td, "ClippyPet-v0.2.10.exe")
            open(exe, "wb").close()
            ud = os.path.join(td, "ud")
            new_skin = os.path.join(td, "skins", "genie")
            os.makedirs(new_skin)
            open(os.path.join(new_skin, "animations.json"), "w").close()
            legacy = os.path.join(ud, "skins", "f1")
            os.makedirs(legacy)
            open(os.path.join(legacy, "animations.json"), "w").close()
            with patch.object(cp, "USER_DATA_DIR", ud), \
                    patch.object(cp.sys, "frozen", True, create=True), \
                    patch.object(cp.sys, "executable", exe):
                self.assertEqual(cp._resolve_skin_dir("genie"), new_skin)
                self.assertEqual(cp._resolve_skin_dir("f1"), legacy)


class SkinThumbTests(unittest.TestCase):
    def test_missing_skin_gets_visible_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(cp, "USER_DATA_DIR", td), \
                    patch.object(cp, "DATA_DIR", td), \
                    patch.object(cp.sys, "frozen", False, create=True):
                im = cp._skin_thumb_image("rover")
        self.assertEqual(im.size, (44, 33))
        self.assertIsNotNone(im.getbbox())          # 不再全透明
        self.assertGreater(im.getpixel((22, 10))[3], 0)

    def test_bundled_skin_thumb_differs_from_placeholder(self):
        im = cp._skin_thumb_image("clippy")
        self.assertEqual(im.size, (44, 33))
        self.assertNotEqual(im.tobytes(),
                            cp._placeholder_skin_thumb().tobytes())

    def test_undownloaded_skin_shows_real_appearance(self):
        """未下载皮肤用包内预览图显示真实外观，而不是下载箭头占位图。"""
        with tempfile.TemporaryDirectory() as td:
            # DATA_DIR 指向含 skin_thumbs 的目录；该 skin 无 animations.json
            thumbs = os.path.join(td, "assets", "skin_thumbs")
            os.makedirs(thumbs)
            from PIL import Image, ImageDraw
            src = Image.new("RGBA", (88, 66), (200, 30, 40, 255))
            ImageDraw.Draw(src).ellipse((20, 10, 60, 50), fill=(255, 200, 0, 255))
            src.save(os.path.join(thumbs, "rover.png"))
            with patch.object(cp, "DATA_DIR", td), \
                    patch.object(cp, "BASE", td), \
                    patch.object(cp.sys, "frozen", True, create=True):
                im = cp._skin_thumb_image("rover")
        self.assertEqual(im.size, (44, 33))
        # 应是真实外观预览（含黄/红），不是淡蓝下载占位图
        rgba = im.convert("RGBA")
        px = [rgba.getpixel((x, y))
              for y in range(im.height) for x in range(im.width)]
        self.assertTrue(any(p[0] > 150 and p[1] < 100 for p in px),
                        "expected real skin colors, not download placeholder")
        self.assertNotEqual(im.tobytes(),
                            cp._placeholder_skin_thumb().tobytes())


class SkinDownloadCompletionTests(unittest.TestCase):
    def test_success_shows_100pct_and_switches(self):
        import hashlib
        x = pet()
        x._ota = None
        x.ota_dismissed = ""
        x._ota_say = Mock()
        x._set_skin = Mock()
        x.tr = Mock(side_effect=lambda k, **kw: k)
        x._thumb_cache = {"genie": "stale-placeholder"}
        payload = b"genie-skin-payload"
        digest = hashlib.sha256(payload).hexdigest()
        release = {"assets": [{
            "name": "ClippyPet-skin-genie.zip",
            "browser_download_url": "https://github.com/x/y.zip",
            "digest": "sha256:" + digest}]}

        def fake_bg(fn, done):
            done(fn(), None)

        def fake_dl(url, dest, progress_cb=None, cancel=None,
                    keep_part_on_error=False):
            if progress_cb:
                progress_cb(50)
            with open(dest, "wb") as f:
                f.write(payload)
            return dest

        with tempfile.TemporaryDirectory() as td, \
                patch.object(cp, "UPDATE_STAGE_DIR", td), \
                patch.object(cp, "_fetch_release_latest",
                             return_value=release), \
                patch.object(cp, "_download_to", side_effect=fake_dl), \
                patch.object(cp, "_install_skin_zip",
                             return_value=os.path.join(td, "genie")), \
                patch.object(x, "_bg_call", side_effect=fake_bg):
            x._pending_skin_dl = "genie"
            cp.ClippyPet._download_skin(x)
        x._set_skin.assert_called_once_with("genie")
        self.assertEqual(x._thumb_cache.get("genie"), None)
        self.assertFalse(x._update_busy)
        self.assertFalse(x._skin_downloading)
        last = x._ota_say.call_args_list[-1]
        self.assertEqual(last.args[0], "skin_downloading")
        self.assertEqual(last.kwargs.get("auto_hide_ms"), 1500)
        self.assertEqual(x.tr.call_args_list[-1].kwargs.get("pct"), 100)


class BubbleMenuTests(unittest.TestCase):
    def _sections(self):
        return [("Reminders", [("Water settings", "water"),
                               ("Exercise settings", "exercise")]),
                ("System", [("Updates", "update")])]

    def test_menu_layout_and_render(self):
        rows, body_h = cp._menu_layout(self._sections(), 240)
        kinds = [r[0] for r in rows]
        self.assertEqual(kinds.count("item"), 3)
        self.assertEqual(kinds[-1], "close")
        self.assertGreater(body_h, 150)
        data = cp.render_menu_png(
            240, body_h + 22, 240, body_h, "Settings", self._sections(),
            "Close", "bottom", 120, accent=cp.OTA_ACCENT)
        import base64, io
        from PIL import Image
        im = Image.open(io.BytesIO(base64.b64decode(data)))
        self.assertEqual(im.size, (240, body_h + 22))
        colors = im.convert("RGB").getcolors(maxcolors=1000000)
        self.assertGreater(len(colors), 4)      # 实际画了内容

    def test_input_bubble_render(self):
        import base64, io
        from PIL import Image
        data = cp.render_input_png(360, 172, 360, 150, "Mirror",
                                   "Mirror prefix", "OK", "Cancel",
                                   "bottom", 180, accent=cp.OTA_ACCENT)
        im = Image.open(io.BytesIO(base64.b64decode(data)))
        self.assertEqual(im.size, (360, 172))

    def test_plan_tail_bubble_virtual_desktop_offset(self):
        # 宠物在副屏（虚拟桌面原点 1920,0）：气泡必须留在副屏内
        bx, by, w2, h2, edge, tp, ox, oy = cp.plan_tail_bubble(
            1920 + 500, 500, 100, 100, 240, 300,
            vx=1920, vy=0, sw=1920, sh=1080)
        self.assertGreaterEqual(bx, 1920 + 4)
        self.assertLessEqual(bx + w2, 1920 + 1920 - 4)
        self.assertGreaterEqual(by, 4)
        self.assertGreaterEqual(tp, 30)

    def test_settings_hub_is_bubble_menu(self):
        x = pet()
        x._tray_hidden = False
        x.bubble = None
        calls = {}

        class FakeMenu:
            def __init__(self, master, title, sections, **kw):
                self.title = title
                self.sections = sections
                self.kw = kw
                calls["menu"] = self

            def hide(self):
                pass

        with patch("clippy_ui_settings.BubbleMenu", FakeMenu):
            cp.ClippyPet._settings_hub(x)
        self.assertIsInstance(x.bubble, FakeMenu)
        keys = [k for _hdr, items in x.bubble.sections for _lbl, k in items]
        self.assertIn("water", keys)
        self.assertIn("hotkeys", keys)
        self.assertIn("action_hotkeys", keys)
        self.assertIn("health_mode", keys)
        self.assertIn("eye_toggle", keys)
        self.assertIn("mirror", keys)
        self.assertIn("diag", keys)      # 导出诊断包收进设置菜单
        self.assertEqual(x._bubble_prio, 30)
        x._water_settings = Mock()
        cp.ClippyPet._on_settings_menu(x, "water")
        x._water_settings.assert_called_once()
        x._export_diagnostics = Mock()
        cp.ClippyPet._on_settings_menu(x, "diag")
        x._export_diagnostics.assert_called_once()
        x._toggle_health_mode = Mock()
        cp.ClippyPet._on_settings_menu(x, "health_mode")
        x._toggle_health_mode.assert_called_once()
        x._action_hotkey_settings = Mock()
        cp.ClippyPet._on_settings_menu(x, "action_hotkeys")
        x._action_hotkey_settings.assert_called_once_with(from_menu=True)

    def test_entry_dialog_uses_bubble_input(self):
        x = pet()
        calls = {}

        class FakeInput:
            def __init__(self, *args, **kw):
                calls["args"] = args
                calls["kw"] = kw

        with patch.object(cp, "BubbleInput", FakeInput):
            cp.ClippyPet._entry_dialog(x, "Mirror", "https://x")
        self.assertEqual(calls["kw"].get("value"), "https://x")
        self.assertEqual(calls["kw"].get("label"), "mirror_label")
        self.assertEqual(calls["kw"].get("on_ok"), x._set_mirror)


class CancelReturnsToSettingsTests(unittest.TestCase):
    def test_settings_dialog_cancel_invokes_callback(self):
        d = cp.SettingsDialog.__new__(cp.SettingsDialog)
        d.on_cancel = Mock()
        d.destroy = Mock()
        cp.SettingsDialog._cancel(d)
        d.destroy.assert_called_once()
        d.on_cancel.assert_called_once_with()

    def test_bubble_input_cancel_invokes_callback(self):
        d = cp.BubbleInput.__new__(cp.BubbleInput)
        d.on_cancel = Mock()
        d.destroy = Mock()
        cp.BubbleInput._cancel(d)
        d.destroy.assert_called_once()
        d.on_cancel.assert_called_once_with()

    def test_secondary_dialog_cancel_opens_settings_menu(self):
        x = pet()
        x._settings_hub = Mock()
        calls = {}

        class FakeDialog:
            def __init__(self, *args, **kw):
                calls["cancel"] = kw.get("on_cancel")

        import clippy_reminders
        with patch.object(clippy_reminders, "SettingsDialog", FakeDialog):
            cp.ClippyPet._water_settings(x, from_menu=True)
            self.assertTrue(callable(calls["cancel"]))
            calls["cancel"]()
        x._settings_hub.assert_called_once()
        with patch.object(clippy_reminders, "SettingsDialog", FakeDialog):
            cp.ClippyPet._water_settings(x)
        self.assertIsNone(calls["cancel"])

    def test_mirror_cancel_returns_and_direct_has_none(self):
        x = pet()
        x._settings_hub = Mock()
        calls = {}

        class FakeInput:
            def __init__(self, *args, **kw):
                calls["cancel"] = kw.get("on_cancel")

        with patch.object(cp, "BubbleInput", FakeInput):
            cp.ClippyPet._mirror_settings(x, from_menu=True)
            self.assertTrue(callable(calls["cancel"]))
            calls["cancel"]()
        x._settings_hub.assert_called_once()
        with patch.object(cp, "BubbleInput", FakeInput):
            cp.ClippyPet._mirror_settings(x)
        self.assertIsNone(calls["cancel"])


class TrayIconTests(unittest.TestCase):
    def test_tray_icon_crops_padding_and_fills(self):
        im = cp._tray_icon_image(64)
        self.assertEqual(im.size, (64, 64))
        bbox = im.getchannel("A").getbbox()
        self.assertIsNotNone(bbox)
        # 裁掉留白后角色应占满图标（旧版 resize 32 时只占约 64%）
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        self.assertGreater(w, 56)
        self.assertGreater(h, 56)


class ClickThroughTests(unittest.TestCase):
    def test_tray_action_toggles_clickthrough(self):
        x = pet()
        x._clickthrough_on = True
        x._set_clickthrough = Mock()
        x._recheck_display = Mock()
        x.root = Scheduler()
        x._tray_q = __import__("queue").Queue()
        x._tray_q.put("toggle_clickthrough")
        x._quitting = False
        x._tray_pump()
        x._set_clickthrough.assert_called_once_with(False)
        x._set_clickthrough.reset_mock()
        x._clickthrough_on = False
        x._tray_q.put("toggle_clickthrough")
        x._tray_pump()
        x._set_clickthrough.assert_called_once_with(True)

    def test_tray_menu_action_invokes_node_and_refreshes(self):
        x = pet()
        x._quitting = False
        x._tray_q = __import__("queue").Queue()
        node = types.SimpleNamespace(kind="command", key="menu_pin",
                                     needs_visible=False, action=Mock())
        x._refresh_tray_menu = Mock()
        x._tray_q.put(("menu", node))
        x._tray_pump()
        node.action.assert_called_once_with()
        x._refresh_tray_menu.assert_called_once_with()

    def test_tray_menu_action_shows_hidden_pet_unless_exit(self):
        x = pet()
        x._quitting = False
        x._tray_q = __import__("queue").Queue()
        x._tray_hidden = True
        x._tray_toggle_pet = Mock()
        x._refresh_tray_menu = Mock()

        def node(key, needs_visible):
            return types.SimpleNamespace(kind="command", key=key,
                                         needs_visible=needs_visible,
                                         action=Mock())

        show = node("menu_pin", True)
        x._tray_q.put(("menu", show))
        x._tray_pump()
        x._tray_toggle_pet.assert_called_once_with()
        show.action.assert_called_once_with()
        x._tray_toggle_pet.reset_mock()
        # 纯状态开关（needs_visible=False）保持隐藏
        state_only = node("menu_pin", False)
        x._tray_q.put(("menu", state_only))
        x._tray_pump()
        x._tray_toggle_pet.assert_not_called()
        state_only.action.assert_called_once_with()
        # 退出不显示宠物（即使 needs_visible 被标为 True）
        exit_node = node("menu_exit", True)
        x._tray_q.put(("menu", exit_node))
        x._tray_pump()
        x._tray_toggle_pet.assert_not_called()
        exit_node.action.assert_called_once_with()

    def test_invoke_node_check_and_radio_semantics(self):
        act = Mock()
        cvar = types.SimpleNamespace(get=Mock(return_value=False), set=Mock())
        check = cp._menu.MenuNode("check", "k", "L", action=act, var=cvar)
        cp._menu.invoke_node(check)
        cvar.set.assert_called_once_with(True)
        act.assert_called_once_with()
        act.reset_mock()
        rvar = types.SimpleNamespace(get=Mock(return_value="a"), set=Mock())
        radio = cp._menu.MenuNode("radio", "r", "R", action=act, var=rvar,
                                  value="b")
        cp._menu.invoke_node(radio)
        rvar.set.assert_called_once_with("b")
        act.assert_called_once_with()

    def test_refresh_tray_menu_syncs_and_updates(self):
        x = pet()
        x._tray = Mock()
        x._tray_q = __import__("queue").Queue()
        x._quitting = False
        x._sync_menu_vars = Mock()
        sentinel = object()
        with patch.object(cp._menu, "build_tray_menu",
                          return_value=sentinel) as build:
            cp.ClippyPet._refresh_tray_menu(x)
            cp.ClippyPet._refresh_tray_menu(x)   # 签名未变：跳过重建
        x._sync_menu_vars.assert_called_once_with()
        self.assertIs(x._tray.menu, sentinel)
        self.assertIs(build.call_args[0][0], x)
        self.assertEqual(build.call_count, 1)
        x._clickthrough_on = True
        with patch.object(cp._menu, "build_tray_menu",
                          return_value=sentinel) as build:
            cp.ClippyPet._refresh_tray_menu(x)
        self.assertEqual(build.call_count, 1)
        x._sync_menu_vars.assert_called_with()
        x._tray = None
        cp.ClippyPet._refresh_tray_menu(x)   # 无托盘时不报错

    def test_set_clickthrough_updates_var_and_hint(self):
        x = pet()
        x._clickthrough_on = False
        x.clickthrough_var = Mock()
        x.root = types.SimpleNamespace(wm_frame=lambda: "0x12345")
        x.say = Mock()
        with patch.object(cp._tray_mod, "set_clickthrough", return_value=True):
            cp.ClippyPet._set_clickthrough(x, True)
        self.assertTrue(x._clickthrough_on)
        x.clickthrough_var.set.assert_called_once_with(True)
        self.assertEqual(x.say.call_args[0][0], "clickthrough_hint")
        x.say.reset_mock()
        with patch.object(cp._tray_mod, "set_clickthrough", return_value=True):
            cp.ClippyPet._set_clickthrough(x, False)
        self.assertFalse(x._clickthrough_on)
        self.assertEqual(x.say.call_args[0][0], "clickthrough_off_msg")


    def test_clickthrough_failure_rolls_back_state(self):
        x = pet()
        x._clickthrough_on = True
        x.clickthrough_var = Mock()
        x.root = types.SimpleNamespace(wm_frame=lambda: "0x12345")
        x.say = Mock()
        with patch.object(cp._tray_mod, "set_clickthrough", return_value=False):
            cp.ClippyPet._set_clickthrough(x, False)
        self.assertTrue(x._clickthrough_on)
        x.clickthrough_var.set.assert_called_once_with(True)
        self.assertEqual(x.say.call_args[0][0], "clickthrough_fail")


class DialogHideTests(unittest.TestCase):
    def test_dialog_hide_releases_and_notify_without_cancel(self):
        for cls in (cp.BubbleInput, cp.BubbleHotkeys, cp.SettingsDialog):
            obj = cls.__new__(cls)
            cb = Mock()
            obj._hide_cb = cb
            obj.on_cancel = Mock()
            obj._on_close = Mock()
            obj._capturing = "save"
            obj.grab_release = Mock()
            obj.destroy = Mock()
            cls.hide(obj)
            cb.assert_called_once()
            obj.grab_release.assert_called_once()
            obj.destroy.assert_called_once()
            obj.on_cancel.assert_not_called()
            obj._on_close.assert_not_called()


class PomodoroTimerTests(unittest.TestCase):
    def test_work_end_schedules_only_one_break_timer(self):
        x = pet()
        x.root = Scheduler()
        x.pomo_running = True
        x.pomo_phase = "work"
        x.pomo_end_ts = time.time() - 1
        x.pomo_count = 0
        x.pomo_job = None

        def start_break():
            x.pomo_phase = "break"
            x.pomo_end_ts = time.time() + 300
            x.root.after(1000, x._tick_pomodoro)

        x._start_break_phase = start_break
        cp.ClippyPet._tick_pomodoro(x)
        self.assertEqual(len(x.root.jobs), 1,
                         "work end must not leave a second pomodoro timer")


class OneShotFrameTests(unittest.TestCase):
    def test_full_animation_keeps_photo_reference(self):
        """一次性动画帧不进缓存，但当前帧的 PhotoImage 必须被保活。"""
        x = pet()
        x.root = Scheduler()
        x._after_anim = None
        x._dnd_active = x._quitting = False
        x._seq = [{"f": "frm", "d": 16}, {"f": "frm2", "d": 16}]
        x._cur = None
        x._ai = 0
        x._use_exit = False
        x._anim_speed = 1
        x._full_anim = True
        x._steps = 0
        x._anim_ms = 0
        x._exit_steps = 0
        x._loop = False
        x._on_done = None
        x._exiting = False
        x._anim_priority = 0
        x._last_drawn = None
        x._photo = lambda key, cache=True: "PHOTO cache=%s" % cache

        class _Canvas:
            def itemconfig(self, *a, **k):
                pass

        x.canvas = _Canvas()
        x._img_item = 1
        cp.ClippyPet._step(x)
        self.assertEqual(x._cur_img, "PHOTO cache=False")


class HotkeyBubbleTests(unittest.TestCase):
    def test_hotkey_bubble_render(self):
        import base64, io
        from PIL import Image
        bw, bh, rows, edits, reset, close = cp._hotkey_layout(
            cp.HOTKEY_ACTIONS, {})
        data = cp.render_hotkeys_png(
            bw + 22, bh, bw, bh, "Hotkeys", cp.HOTKEY_ACTIONS,
            {a: a for a in cp.HOTKEY_ACTIONS}, {}, "",
            "Reset", "Close", "Edit", "bottom", 200, accent=cp.OTA_ACCENT)
        im = Image.open(io.BytesIO(base64.b64decode(data)))
        self.assertEqual(im.size, (bw + 22, bh))
        self.assertEqual(len(edits), len(cp.HOTKEY_ACTIONS))

    def test_hotkey_settings_uses_bubble(self):
        x = pet()
        x._save_settings = Mock()
        x._start_hotkeys = Mock()
        calls = {}

        class FakeBubble:
            def __init__(self, *args, **kw):
                calls["args"] = args
                calls["kw"] = kw

        with patch.object(cp, "BubbleHotkeys", FakeBubble):
            cp.ClippyPet._hotkey_settings(x, from_menu=True)
        self.assertIn("hide_cb", calls["kw"])
        self.assertEqual(x._bubble_prio, 30)
        self.assertIsInstance(x.bubble, FakeBubble)
        # 取消/关闭回调会在关闭后回到设置菜单
        x._settings_hub = Mock()
        calls["args"][8]()   # on_close positional arg
        x._settings_hub.assert_called_once()


class GreenFringeTests(unittest.TestCase):
    def test_remove_green_fringe_clears_chroma_pixels(self):
        from PIL import Image
        im = Image.new("RGBA", (4, 4), (255, 0, 255, 255))
        im.putpixel((0, 0), (192, 220, 192, 255))   # 淡绿残留
        im.putpixel((1, 0), (0, 128, 0, 255))       # 深绿残留
        im.putpixel((2, 0), (220, 180, 50, 255))    # 黄褐色（rover 本体）
        out = cp._remove_green_fringe(im)
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((1, 0))[3], 0)
        self.assertEqual(out.getpixel((2, 0))[3], 255)

    def test_rover_source_frames_have_no_green_opaque_pixels(self):
        import glob
        from PIL import Image
        base = Path(__file__).resolve().parents[1]
        files = glob.glob(str(base / "assets" / "rover" / "frames" / "*.png"))
        self.assertTrue(files)
        bad = []
        for p in files:
            im = Image.open(p).convert("RGBA")
            px = im.load()
            for y in range(im.height):
                for x in range(im.width):
                    r, g, b, a = px[x, y]
                    if a > 0 and g > r + 20 and g > b + 20:
                        bad.append((p, x, y))
                        break
                if bad:
                    break
        self.assertEqual(bad, [], "rover source frames still have green pixels")

    def test_green_screen_detection_distinguishes_chroma_keys(self):
        from PIL import Image
        # 绿幕素材（rover 类）：透明像素 RGB 偏绿
        green_key = Image.new("RGBA", (10, 10), (0, 255, 0, 0))
        green_key.putpixel((5, 5), (120, 200, 120, 255))
        self.assertTrue(cp._is_green_screen(green_key))
        # 青幕素材（peedy 类）：透明像素 RGB 为青色 → 不算绿幕
        cyan_key = Image.new("RGBA", (10, 10), (0, 255, 255, 0))
        cyan_key.putpixel((5, 5), (60, 180, 60, 255))
        self.assertFalse(cp._is_green_screen(cyan_key))

    def test_peedy_green_body_not_removed_by_fringe_filter(self):
        """peedy 是绿色鹦鹉，不能套用 rover 的绿边清理（否则主体被抠空）。"""
        from PIL import Image
        import glob
        base = Path(__file__).resolve().parents[1]
        files = glob.glob(str(base / "assets" / "peedy" / "frames" / "*.png"))
        self.assertTrue(files)
        im = Image.open(files[0]).convert("RGBA")
        self.assertFalse(cp._is_green_screen(im))
        green_before = sum(1 for px in im.getdata()
                           if px[3] > 0 and px[1] > px[0] + 20 and px[1] > px[2] + 20)
        fake = types.SimpleNamespace(zoom=1, size=im.size)
        out = cp.ClippyPet._fix_edges(fake, im.copy())
        green_after = sum(1 for px in out.getdata()
                          if px[3] > 0 and px[1] > px[0] + 20 and px[1] > px[2] + 20)
        self.assertGreater(green_before, 1000)
        self.assertGreater(green_after, green_before * 0.8,
                           "peedy green body must survive _fix_edges")


class SkinZipSecurityTests(unittest.TestCase):
    def test_zip_slip_entry_rejected(self):
        import tempfile
        import zipfile
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "skins")
            zp = os.path.join(td, "bad.zip")
            with zipfile.ZipFile(zp, "w") as z:
                z.writestr("../evil.txt", "x")
            with patch.object(cp, "_skin_root", lambda: root):
                with self.assertRaises(RuntimeError):
                    cp._install_skin_zip(zp, "rover")
            self.assertFalse(os.path.exists(os.path.join(td, "evil.txt")))
            self.assertFalse(os.path.exists(os.path.join(root, "evil.txt")))


class HighDpiTests(unittest.TestCase):
    def test_font_scales_with_ui_scale(self):
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.0)
            s1 = cp._load_font(11).size
            cp._set_ui_scale_value(2.0)
            s2 = cp._load_font(11).size
            self.assertEqual(s1, 11)
            self.assertEqual(s2, 22)
        finally:
            cp._set_ui_scale_value(old)

    def test_render_png_scales_canvas(self):
        import base64, io
        from PIL import Image
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.0)
            data1 = cp.render_speech_png(300, 160, 260, 120, "T", ["x"],
                                         [], "bottom", 150)
            s1 = Image.open(io.BytesIO(base64.b64decode(data1))).size
            cp._set_ui_scale_value(2.0)
            data2 = cp.render_speech_png(300, 160, 260, 120, "T", ["x"],
                                         [], "bottom", 150)
            s2 = Image.open(io.BytesIO(base64.b64decode(data2))).size
            self.assertEqual(s1, (300, 160))
            self.assertEqual(s2, (600, 320))
        finally:
            cp._set_ui_scale_value(old)

    def test_menu_font_scales(self):
        """Tk 菜单字体不再手动缩放（Tk 自身按 DPI 换算）。"""
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.0)
            f1 = cp._menu_font(10)
            cp._set_ui_scale_value(1.5)
            f2 = cp._menu_font(10)
            self.assertEqual(f1, f2)
        finally:
            cp._set_ui_scale_value(old)

    def test_ui_scale_set_from_root_dpi(self):
        old = cp.UI_SCALE
        try:
            class FakeRoot:
                def winfo_fpixels(self, what):
                    return 144.0   # 150% DPI
            self.assertEqual(cp._set_ui_scale(FakeRoot()), 1.5)
            self.assertEqual(cp._bubble.UI_SCALE, 1.5)
        finally:
            cp._set_ui_scale_value(old)

    def test_menu_font_not_double_scaled(self):
        """Tk 菜单字体由 Tk 自身按 DPI 换算，不能再乘 UI_SCALE。"""
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.0)
            f1 = cp._menu_font(10)
            cp._set_ui_scale_value(2.0)
            f2 = cp._menu_font(10)
            self.assertEqual(f1, f2)
            self.assertEqual(f2[1], 10)
        finally:
            cp._set_ui_scale_value(old)

    def test_pet_size_scales_with_dpi(self):
        """Pillow 帧是显式像素，必须随 DPI 放大，否则宠物在高分屏过小。"""
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.0)
            p1 = cp._pet_pixel_size(124, 93, 1.5)
            cp._set_ui_scale_value(2.0)
            p2 = cp._pet_pixel_size(124, 93, 1.5)
            self.assertLessEqual(abs(p2[0] - p1[0] * 2), 1)
            self.assertLessEqual(abs(p2[1] - p1[1] * 2), 1)
        finally:
            cp._set_ui_scale_value(old)

    def test_plan_tail_bubble_uses_physical_size_at_high_dpi(self):
        """高 DPI 下气泡窗口按物理尺寸摆放，不能再压住宠物。"""
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.5)
            bx, by, w2, h2, edge, tp, ox, oy = cp.plan_tail_bubble(
                800, 400, 186, 140, 320, 130, 0, 0, 1920, 1080)
            win_h = int(round(h2 * 1.5))
            win_w = int(round(w2 * 1.5))
            self.assertEqual(edge, "bottom")
            # 气泡窗口底边应在宠物上方 6px（旧逻辑在 1.5x 会覆盖宠物 ~60px）
            self.assertEqual(by + win_h, 400 - 6)
            self.assertGreaterEqual(bx, 4)
            self.assertLessEqual(bx + win_w, 1920 - 4)
            # 尾巴尖折算回物理坐标后正对宠物中心
            self.assertLessEqual(abs(bx + tp * 1.5 - (800 + 186 // 2)), 2)
        finally:
            cp._set_ui_scale_value(old)

    def test_wrap_text_breaks_long_cjk_lines(self):
        """无空格中文长句要按字符折行，不能溢出气泡。"""
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.5)
            f = cp._load_logic_font(11)
            text = "这是一条较长的提醒消息，用来检查多行文本在气泡里的换行与按钮位置是否对齐。"
            lines = cp._wrap_text(text, f, 220)
            self.assertGreater(len(lines), 1)
            self.assertEqual("".join(lines), text)
            for line in lines:
                self.assertLessEqual(f.getlength(line), 220 + 12)
        finally:
            cp._set_ui_scale_value(old)

    def test_button_text_centered_at_high_dpi(self):
        """_draw_button 的文字 bbox 应居中于按钮（高 DPI 下不再偏移）。"""
        from PIL import Image
        old = cp.UI_SCALE
        try:
            cp._set_ui_scale_value(1.5)
            im = Image.new("RGB", (int(150 * 1.5), int(60 * 1.5)), (247, 247, 200))
            d = cp._ScaledDraw(im)
            cp._draw_button(d, 10, 10, 110, 40, "确定", cp._load_font(11))
            dark = [(x, y) for y in range(im.height) for x in range(im.width)
                    if all(c < 80 for c in im.getpixel((x, y)))]
            self.assertTrue(dark)
            xs = [p[0] for p in dark]
            ys = [p[1] for p in dark]
            cx = (min(xs) + max(xs)) / 2
            cy = (min(ys) + max(ys)) / 2
            self.assertLessEqual(abs(cx - 90), 3)
            self.assertLessEqual(abs(cy - 37.5), 3)
        finally:
            cp._set_ui_scale_value(old)


if __name__ == "__main__":
    unittest.main(verbosity=2)

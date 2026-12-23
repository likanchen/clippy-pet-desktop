# -*- coding: utf-8 -*-
"""v0.2.19 回归：日程/健康模式/待办/动作热键/主题/台词包/诊断导出/
会话恢复/目录版更新/ETag+镜像/皮肤校验/托盘暂停。纯逻辑，无桌面无网络。"""
import io
import json
import os
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clippy_actions
import clippy_ota
import clippy_reminders
import clippy_session
import clippy_update_helper
import clippy_pet as cp
from tests._helpers import Scheduler


class Root:
    def __init__(self):
        self.geometry_str = ""

    def winfo_width(self):
        return 100

    def winfo_height(self):
        return 80

    def winfo_rootx(self):
        return 100

    def winfo_rooty(self):
        return 200

    def geometry(self, value=None):
        if value is not None:
            self.geometry_str = value
        return self.geometry_str


def pet():
    x = cp.ClippyPet.__new__(cp.ClippyPet)
    x.root = Scheduler()
    x.root.winfo_rootx = lambda: 100
    x.root.winfo_rooty = lambda: 200
    x._quitting = x._dnd_active = x._session_locked = False
    x._session_suspend_ts = 0.0
    x.tr = lambda k, **kw: k
    x.say = Mock()
    x._ota_say = Mock()
    x._save_settings = Mock()
    x._build_menu = Mock()
    x._track_bubble = Mock()
    x._thumb_cache = {}
    x._alert = Mock()
    x.bubble = None
    x._bubble_prio = 0
    x._bubble_queue = []
    x._say_swapping = False
    x._tick_job = None
    x._tick_times = {}
    x._ota = None
    x._ota_pending = False
    x._tray_hidden = False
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
    x.action_hotkey_on = False
    x.action_hotkey_map = {}
    x.action_targets = {}
    x._history = []
    x.size = (100, 100)
    x.pos_x = x.pos_y = None
    x.water_enabled = x.exercise_enabled = True
    x.water_interval = 45 * 60000
    x.exercise_interval = 60 * 60000
    x.water_job = x.exercise_job = x.pomo_job = x._dnd_job = None
    x.eye_enabled = False
    x.eye_interval = 20 * 60000
    x.eye_job = None
    x.schedules = []
    x.todos = []
    x.schedule_job = None
    x._schedule_due = None
    x._ota_job = None
    x.sound_on = True
    x.sound_choice = cp.SOUND_DEFAULT
    x.sound_volume = 100
    x.custom_sound = ""
    x.bubble_theme = "classic"
    x.pomo_work_min, x.pomo_break_min = 25, 5
    x.pomo_running = False
    x.pomo_phase = None
    x.pomo_count = 0
    x.pomo_end_ts = 0.0
    x.pomo_job = None
    x._pomo_write_played = False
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
    x._wake_h = 0
    x._hk_event_mode = False
    x._tray_title = None
    x._start_hotkeys = Mock()
    x._stop_hotkeys = Mock()
    return x


# ---------- 设置校验 ----------
class SettingsV19Tests(unittest.TestCase):
    def test_new_fields_roundtrip_and_bounds(self):
        good = {
            "bubble_theme": "dark", "eye_enabled": True, "eye_interval": 30,
            "schedules": [
                {"id": 1, "time": "9:05", "days": [4, 0, 0, 9], "text": "站会"},
                {"id": 2, "time": "25:00", "text": "bad"},
                {"id": 3, "time": "10:00", "text": ""},
            ],
            "todos": [
                {"id": 1, "text": "写周报", "done": False, "created": "x"},
                {"id": 2, "text": "bad", "done": "yes"},
            ],
            "action_hotkey_on": True,
            "action_hotkey_map": {
                "pomo_toggle": {"mods": ["Ctrl", "Alt"], "key": "p"},
                "hack": {"mods": ["Ctrl"], "key": "x"},
                "mute_toggle": {"mods": [], "key": "m"},
            },
            "action_targets": {
                "open_url": "https://example.com", "hack": "x",
                "run_script": "C:/a.bat",
            },
        }
        out = cp._validate_settings(good)
        self.assertEqual(out["bubble_theme"], "dark")
        self.assertTrue(out["eye_enabled"])
        self.assertEqual(out["eye_interval"], 30)
        self.assertEqual(len(out["schedules"]), 1)
        s = out["schedules"][0]
        self.assertEqual(s["time"], "9:05")
        self.assertEqual(s["days"], [0, 4])          # 去重排序、过滤非法
        self.assertEqual(out["todos"][0]["text"], "写周报")
        self.assertEqual(len(out["todos"]), 1)       # done 非 bool 的项过滤
        self.assertIn("pomo_toggle", out["action_hotkey_map"])
        self.assertNotIn("hack", out["action_hotkey_map"])
        self.assertNotIn("mute_toggle", out["action_hotkey_map"])  # 无修饰键
        self.assertEqual(out["action_targets"]["open_url"], "https://example.com")
        self.assertNotIn("hack", out["action_targets"])

    def test_bad_values_dropped(self):
        out = cp._validate_settings({
            "bubble_theme": "neon", "eye_interval": 0,
            "schedules": "bad", "todos": [{"text": ""}],
            "action_targets": {"open_url": 5},
        })
        for key in ("bubble_theme", "eye_interval", "schedules"):
            self.assertNotIn(key, out)
        self.assertEqual(out.get("todos"), [])
        self.assertEqual(out.get("action_targets"), {})


# ---------- 定时日程 ----------
class ScheduleTimeTests(unittest.TestCase):
    def test_next_daily_today_or_tomorrow(self):
        base = time.mktime((2026, 1, 5, 9, 0, 0, 0, 0, -1))  # 周一 09:00
        s = [{"time": "10:30", "days": [], "enabled": True}]
        ts, idx = clippy_reminders.next_schedule_occurrence(s, base)
        self.assertEqual(idx, 0)
        self.assertEqual(time.localtime(ts)[:5], (2026, 1, 5, 10, 30))
        s[0]["time"] = "08:00"
        ts, _ = clippy_reminders.next_schedule_occurrence(s, base)
        self.assertEqual(time.localtime(ts)[:5], (2026, 1, 6, 8, 0))

    def test_weekday_and_weekend_rules(self):
        friday = time.mktime((2026, 1, 9, 20, 0, 0, 0, 0, -1))
        wk = [{"time": "09:00", "days": [0, 1, 2, 3, 4], "enabled": True}]
        ts, _ = clippy_reminders.next_schedule_occurrence(wk, friday)
        self.assertEqual(time.localtime(ts)[:5], (2026, 1, 12, 9, 0))  # 下周一
        we = [{"time": "10:00", "days": [5, 6], "enabled": True}]
        ts, _ = clippy_reminders.next_schedule_occurrence(we, friday)
        self.assertEqual(time.localtime(ts)[:5], (2026, 1, 10, 10, 0))

    def test_earliest_wins_and_disabled_or_bad_ignored(self):
        base = time.mktime((2026, 3, 2, 8, 0, 0, 0, 0, -1))
        items = [
            {"time": "bad", "days": [], "enabled": True},
            {"time": "09:00", "days": [], "enabled": False},
            {"time": "12:00", "days": [], "enabled": True},
            {"time": "10:00", "days": [], "enabled": True},
        ]
        ts, idx = clippy_reminders.next_schedule_occurrence(items, base)
        self.assertEqual(idx, 3)
        self.assertEqual(time.localtime(ts)[:5], (2026, 3, 2, 10, 0))
        self.assertEqual(clippy_reminders.next_schedule_occurrence([], base),
                         (None, None))


class ScheduleRuntimeTests(unittest.TestCase):
    def test_add_toggle_remove_and_fire(self):
        x = pet()
        x._add_schedule("09:30", "站会", [0, 1, 2, 3, 4])
        self.assertEqual(len(x.schedules), 1)
        self.assertIsNotNone(x.schedule_job)
        x._build_menu.assert_called_once()
        x.say.assert_called_once()
        sid = x.schedules[0]["id"]
        x._set_schedule_enabled(sid, False)
        self.assertFalse(x.schedules[0]["enabled"])
        x.say.reset_mock()
        x._schedule_due = (time.time() - 1, 0)
        x._fire_schedule()
        x.say.assert_not_called()         # 停用不触发
        x._set_schedule_enabled(sid, True)
        x._schedule_due = (time.time() - 1, 0)
        x._fire_schedule()
        x._alert.assert_called_once_with("water")
        self.assertEqual(x.say.call_args.kwargs.get("priority"), 25)
        self.assertEqual(x.say.call_args.kwargs.get("title"), "schedule_title")
        x._remove_schedule(sid)
        self.assertEqual(x.schedules, [])
        self.assertIsNone(x.schedule_job)

    def test_fire_skipped_in_dnd_and_quiet(self):
        x = pet()
        x._add_schedule("09:30", "站会", [])
        x.say.reset_mock()
        x._dnd_active = True
        x._fire_schedule()
        x.say.assert_not_called()
        x._dnd_active = False
        x.quiet_enabled = True
        # 当前若在安静时段：用全小时段保证命中
        x.quiet_start, x.quiet_end = 0, 23
        x._schedule_due = (time.time() - 1, 0)
        x._fire_schedule()
        x.say.assert_not_called()

    def test_prompt_add_schedule_two_steps(self):
        x = pet()
        dlg_calls = []

        class FakeInput:
            def __init__(self, *a, **kw):
                dlg_calls.append(kw["on_ok"])

        with patch.object(clippy_reminders, "BubbleInput", FakeInput):
            cp.ClippyPet._prompt_schedule_add(x, [0, 1, 2, 3, 4])
            self.assertEqual(len(dlg_calls), 1)
            dlg_calls[0]("7:05")             # 规范化为 07:05
            self.assertEqual(len(dlg_calls), 2)
            dlg_calls[1]("站会提醒")
        self.assertEqual(len(x.schedules), 1)
        s = x.schedules[0]
        self.assertEqual((s["time"], s["text"], s["days"]),
                         ("07:05", "站会提醒", [0, 1, 2, 3, 4]))


# ---------- 健康模式 / 护眼 ----------
class HealthTests(unittest.TestCase):
    def test_health_mode_enable_disable(self):
        x = pet()
        x.eye_enabled = False
        x.water_enabled = True
        x.exercise_enabled = True
        x.water_interval = 10 * 60000
        x._toggle_health_mode()
        self.assertTrue(x._health_mode_active())
        self.assertEqual(x.water_interval, 45 * 60000)
        self.assertEqual(x.exercise_interval, 60 * 60000)
        self.assertEqual(x.eye_interval, 20 * 60000)
        self.assertIsNotNone(x.water_job)
        self.assertIsNotNone(x.exercise_job)
        self.assertIsNotNone(x.eye_job)
        x._toggle_health_mode()
        self.assertFalse(x.water_enabled or x.exercise_enabled or x.eye_enabled)
        self.assertIsNone(x.water_job)
        self.assertIsNone(x.exercise_job)
        self.assertIsNone(x.eye_job)

    def test_fire_eye_and_snooze(self):
        x = pet()
        x.eye_enabled = True
        x._fire_eye()
        x._alert.assert_called_once_with("think")
        self.assertEqual(x.say.call_args.kwargs.get("title"), "eye_title")
        self.assertEqual(x.say.call_args.kwargs.get("priority"), 25)
        self.assertIsNotNone(x.eye_job)
        x.x = None
        x.say.reset_mock()
        x._on_action("eye_snooze")
        self.assertIn("eye_snooze_msg", x.say.call_args[0][0])
        x._on_action("eye_ok")

    def test_eye_reschedules_on_quiet(self):
        x = pet()
        x.eye_enabled = True
        x.quiet_enabled = True
        x.quiet_start, x.quiet_end = 0, 23
        x._fire_eye()
        x._alert.assert_not_called()
        x.say.assert_not_called()
        self.assertIsNotNone(x.eye_job)

    def test_reschedule_all_includes_eye_and_schedules(self):
        x = pet()
        x.eye_enabled = True
        x.schedules = [{"id": 1, "time": "23:59", "days": [], "enabled": True}]
        cp.ClippyPet._reschedule_all(x, first_run=True)
        self.assertIsNotNone(x.water_job)
        self.assertIsNotNone(x.exercise_job)
        self.assertIsNotNone(x.eye_job)
        self.assertIsNotNone(x.schedule_job)


# ---------- 待办 ----------
class TodoTests(unittest.TestCase):
    def test_add_complete_reopen_clear(self):
        x = pet()
        x._add_todo("写周报")
        x._add_todo("买牛奶")
        self.assertEqual(len(x.todos), 2)
        first = x.todos[0]["id"]
        x._complete_todo(first)
        self.assertTrue(x.todos[0]["done"])
        x._alert.assert_called_once_with("happy")
        self.assertEqual(x.say.call_args.kwargs.get("auto_hide_ms"), 5000)
        x._reopen_todo(first)
        self.assertFalse(x.todos[0]["done"])
        x._complete_todo(first)
        x._complete_todo(x.todos[1]["id"])
        x._clear_done_todos()
        self.assertEqual(x.todos, [])
        x._add_todo("保留")
        x._clear_todos()
        self.assertEqual(x.todos, [])

    def test_show_todos_and_empty(self):
        x = pet()
        cp.ClippyPet._show_todos(x)
        self.assertEqual(x.say.call_args[0][0], "todo_empty")
        x.say.reset_mock()
        for i in range(10):
            x.todos.append({"id": i + 1, "text": "事项%d" % i, "done": False})
        x.todos[0]["done"] = True
        cp.ClippyPet._show_todos(x)
        text = x.say.call_args[0][0]
        self.assertIn("事项1", text)
        self.assertIn("事项8", text)
        self.assertNotIn("事项9", text)      # 最多 8 条未完成
        self.assertIn("todo_more", text)
        self.assertIn("todo_done_count", text)

    def test_prompt_add_todo(self):
        x = pet()
        got = []

        class FakeInput:
            def __init__(self, *a, **kw):
                got.append(kw["on_ok"])

        with patch.object(clippy_reminders, "BubbleInput", FakeInput):
            cp.ClippyPet._prompt_todo_add(x)
            got[0]("  买咖啡  ")
            got[0]("   ")                 # 空内容忽略
        self.assertEqual([t["text"] for t in x.todos], ["买咖啡"])


# ---------- 动作热键 ----------
class ActionTargetTests(unittest.TestCase):
    def test_validate_targets_and_script_command(self):
        ok, _ = clippy_actions.validate_action_target(
            "open_url", "https://example.com/a b")
        self.assertFalse(ok)              # 含空格
        ok, _ = clippy_actions.validate_action_target(
            "open_url", "https://example.com/x")
        self.assertTrue(ok)
        self.assertFalse(clippy_actions.validate_action_target(
            "run_script", "C:/x.exe")[0])
        with tempfile.TemporaryDirectory() as td:
            bat = os.path.join(td, "a.bat")
            open(bat, "w").close()
            ps1 = os.path.join(td, "a.ps1")
            open(ps1, "w").close()
            self.assertTrue(clippy_actions.validate_action_target(
                "run_script", bat)[0])
            self.assertEqual(clippy_actions.script_command(bat),
                             ["cmd", "/c", bat])
            self.assertEqual(clippy_actions.script_command(ps1)[:4],
                             ["powershell", "-NoProfile", "-ExecutionPolicy",
                              "Bypass"])
            self.assertTrue(clippy_actions.validate_action_target(
                "open_app", bat)[0])
            self.assertFalse(clippy_actions.validate_action_target(
                "open_app", os.path.join(td, "missing.exe"))[0])

    def test_set_action_target_and_menu(self):
        x = pet()
        x._set_action_target("open_url", "ftp://x")
        self.assertEqual(x.action_targets, {})
        self.assertIn("acthot_target_bad", x.say.call_args[0][0])
        x.say.reset_mock()
        x._set_action_target("open_url", "https://example.com")
        self.assertEqual(x.action_targets["open_url"], "https://example.com")
        x._build_menu.assert_called_once()
        with tempfile.TemporaryDirectory() as td:
            script = os.path.join(td, "run.bat")
            open(script, "w").close()
            x.say.reset_mock()
            x._set_action_target("run_script", script)
            self.assertEqual(x.action_targets["run_script"], script)
            self.assertEqual(x.say.call_args_list[-1][0][0],
                             "acthot_target_warn")

    def test_run_action_toggles(self):
        x = pet()
        x._toggle_sound_quiet()
        self.assertFalse(x.sound_on)
        x._toggle_sound_quiet()
        self.assertTrue(x.sound_on)
        x._toggle_sound_quiet()
        # pomo toggle
        x.start_pomodoro = Mock()
        x.stop_pomodoro = Mock()
        cp.ClippyPet._run_action_hotkey(x, "pomo_toggle")
        x.start_pomodoro.assert_called_once()
        x.pomo_running = True
        cp.ClippyPet._run_action_hotkey(x, "pomo_toggle")
        x.stop_pomodoro.assert_called_once()
        # dnd toggle
        x._check_fullscreen = Mock()
        x._dnd_restore = Mock()
        cp.ClippyPet._run_action_hotkey(x, "dnd_toggle")
        self.assertTrue(x.dnd_on)
        x._check_fullscreen.assert_called_once()
        cp.ClippyPet._run_action_hotkey(x, "dnd_toggle")
        self.assertFalse(x.dnd_on)
        x._dnd_restore.assert_called_once()
        # screenshot / lock use patched helpers
        x._take_screenshot = Mock()
        x._lock_screen = Mock()
        cp.ClippyPet._run_action_hotkey(x, "screenshot")
        cp.ClippyPet._run_action_hotkey(x, "lock_screen")
        x._take_screenshot.assert_called_once()
        x._lock_screen.assert_called_once()

    def test_run_open_url_app_script(self):
        x = pet()
        x.say.reset_mock()
        cp.ClippyPet._run_action_hotkey(x, "open_url")
        self.assertEqual(x.say.call_args[0][0], "acthot_no_target")
        x.action_targets = {"open_url": "https://example.com"}
        with patch.object(clippy_actions.webbrowser, "open") as wo:
            cp.ClippyPet._run_action_hotkey(x, "open_url")
        wo.assert_called_once_with("https://example.com")
        self.assertEqual(x.say.call_args[0][0], "acthot_done_url")
        with tempfile.TemporaryDirectory() as td:
            app = os.path.join(td, "a.exe")
            open(app, "w").close()
            x.action_targets["open_app"] = app
            with patch.object(clippy_actions.os, "startfile",
                              create=True) as sf:
                cp.ClippyPet._run_action_hotkey(x, "open_app")
            sf.assert_called_once_with(app)
            bat = os.path.join(td, "a.bat")
            open(bat, "w").close()
            x.action_targets["run_script"] = bat
            with patch.object(clippy_actions.subprocess, "Popen") as pop:
                cp.ClippyPet._run_action_hotkey(x, "run_script")
            pop.assert_called_once()
            self.assertEqual(pop.call_args[0][0], ["cmd", "/c", bat])

    def test_action_combo_toggle_and_fire_dispatch(self):
        x = pet()
        x.action_hotkey_var = types.SimpleNamespace(get=lambda: True)
        cp.ClippyPet._toggle_action_hotkeys(x)
        self.assertTrue(x.action_hotkey_on)
        x._start_hotkeys.assert_called_once()
        self.assertEqual(x.say.call_args[0][0], "acthot_empty")
        x._run_action_hotkey = Mock()
        x._hk_fire("act:screenshot")
        x._run_action_hotkey.assert_called_once_with("screenshot")
        x.action_hotkey_on = False
        x._run_action_hotkey.reset_mock()
        x._hk_fire("act:screenshot")
        x._run_action_hotkey.assert_not_called()

    def test_action_hotkey_settings_conflict_in_bubble(self):
        x = pet()
        x._track_bubble = lambda dlg, from_menu=False: setattr(
            x, "bubble", dlg)
        x.action_hotkey_map = {"pomo_toggle": {"mods": ["Ctrl"], "key": "p"}}
        calls = {}

        class FakeBubble:
            def __init__(self, *a, **kw):
                calls["args"] = a
                calls["kw"] = kw
                self.status = None

            def _set_status(self, msg):
                self.status = msg

        with patch.object(clippy_actions, "BubbleActionHotkeys", FakeBubble):
            cp.ClippyPet._action_hotkey_settings(x)
        on_change = calls["args"][9]
        res = on_change("mute_toggle", ["Ctrl"], "p")
        self.assertFalse(res)
        self.assertEqual(x.bubble.status, "hotkey_conflict")
        self.assertNotIn("mute_toggle", x.action_hotkey_map)
        res = on_change("mute_toggle", ["Ctrl", "Alt"], "m")
        self.assertTrue(res)
        self.assertEqual(x.action_hotkey_map["mute_toggle"],
                         {"mods": ["Ctrl", "Alt"], "key": "m"})
        x._save_settings.assert_called()

    def test_action_labels_translated_and_target_ui_data(self):
        x = pet()
        x.tr = lambda k, **kw: cp.TR["zh"].get(k, k)
        x.action_hotkey_map = {"screenshot": {"mods": ["Ctrl", "Alt"],
                                              "key": "s"}}
        x.action_targets = {"open_url": "https://example.com"}
        calls = {}

        class FakeBubble:
            def __init__(self, *a, **kw):
                calls["args"] = a
                calls["kw"] = kw

            def _set_status(self, msg, error=True):
                self.status, self.error = msg, error

        with patch.object(clippy_actions, "BubbleActionHotkeys", FakeBubble):
            cp.ClippyPet._action_hotkey_settings(x)
        args = calls["args"]
        labels = args[3]
        self.assertEqual(labels["pomo_toggle"], "开始/停止番茄钟")
        self.assertEqual(labels["screenshot"], "截图（Win+PrintScreen）")
        self.assertEqual(labels["run_script"], "运行脚本")
        self.assertFalse(any(str(v).startswith("acthot_") for v in labels.values()), labels)
        self.assertEqual(args[5], {"open_url": "https://example.com"})
        self.assertEqual(tuple(args[6]),
                         ("open_url", "open_app", "run_script"))
        texts = args[8]
        self.assertEqual(texts["clear"], "清空热键")
        self.assertEqual(texts["target_btn"], "设置目标")
        self.assertEqual(texts["unset"], "未设置")
        self.assertIn("设置目标", texts["hint"])
        self.assertTrue(callable(calls["kw"]["on_target"]))
        self.assertTrue(callable(calls["kw"]["on_clear"]))

    def test_action_hotkey_layout_and_png(self):
        import base64
        import io
        from PIL import Image
        cp._set_ui_scale_value(1.0)
        try:
            labels = {a: cp.TR["zh"][clippy_actions.ACTION_LABEL_KEYS[a]]
                      for a in cp.ACTION_HOTKEY_ACTIONS}
            hint = cp.TR["zh"]["acthot_hint"]
            lay = cp._action_hotkey_layout(
                cp.ACTION_HOTKEY_ACTIONS, labels,
                cp.ACTION_TARGET_ACTIONS, hint)
            self.assertEqual(len(lay["rows"]), 8)
            self.assertEqual(len(lay["target_rects"]), 3)
            self.assertEqual(lay["body_w"], 480)
            # 8 行不得与状态行/提示/按钮重叠
            for row in lay["rows"]:
                bottom = row["y"] + (44 if row["target"] else 28)
                self.assertLessEqual(bottom, lay["status_y"] + 4)
            self.assertLess(lay["status_y"], lay["hint_y"])
            self.assertLess(lay["hint_y"], lay["btn_y"])
            self.assertLess(lay["btn_y"] + 24, lay["body_h"])
            self.assertGreaterEqual(len(lay["hint_lines"]), 2)
            # 编辑/目标按钮在行内且不与组合键列重叠
            for rect in lay["edits"]:
                self.assertGreaterEqual(rect[1], 40)
                self.assertGreaterEqual(rect[0], 348)
            for rect in lay["target_rects"].values():
                self.assertGreaterEqual(rect[0], 408)
                self.assertLessEqual(rect[2], 464)
            bw, bh = lay["body_w"], lay["body_h"]

            def render(targets, status=""):
                return base64.b64decode(cp.render_action_hotkeys_png(
                    bw + 22, bh, "动作热键设置", cp.ACTION_HOTKEY_ACTIONS,
                    labels, cp.ACTION_TARGET_ACTIONS, targets, status,
                    hint, "清空热键", "关闭", "修改", "设置目标", "目标：",
                    "未设置（点「设置目标」）", "bottom", 200,
                    accent=cp.OTA_ACCENT))

            data = render({})
            im = Image.open(io.BytesIO(data))
            self.assertEqual(im.size, (bw + 22, bh))
            self.assertNotEqual(
                data, render({"open_url": "https://example.com",
                              "open_app": r"C:\Tools\app.exe",
                              "run_script": r"C:\Tools\run.bat"}))
        finally:
            cp._set_ui_scale_value(1.0)


# ---------- 主题 / 台词包 / 诊断 ----------
class ThemePhraseDiagTests(unittest.TestCase):
    def tearDown(self):
        cp._bubble.set_bubble_theme("classic")

    def test_bubble_theme_changes_rendered_fill(self):
        import base64
        from PIL import Image
        cp._set_ui_scale_value(1.0)
        try:
            for name, rgb in (("classic", (247, 247, 200)),
                              ("dark", (43, 45, 49)),
                              ("light", (248, 250, 252))):
                self.assertEqual(cp._bubble.set_bubble_theme(name), name)
                data = cp.render_speech_png(320, 160, 300, 152, "T", ["hi"], [],
                                            "bottom", 158)
                im = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
                self.assertEqual(im.getpixel((150, 60)), rgb, name)
            self.assertEqual(cp._bubble.set_bubble_theme("bogus"), "classic")
        finally:
            cp._set_ui_scale_value(1.0)

    def test_phrase_pack_override_and_reload(self):
        orig = list(cp.TR["zh"]["water_tips"])
        with tempfile.TemporaryDirectory() as app, \
                tempfile.TemporaryDirectory() as ud:
            with open(os.path.join(app, "phrases_zh.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"water_tips": ["喝一口水吧", "  ", 5],
                           "unknown": ["x"]}, f, ensure_ascii=False)
            with open(os.path.join(ud, "phrases_zh.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"water_tips": ["用户台词覆盖"]}, f,
                          ensure_ascii=False)
            with patch.object(cp, "APP_DIR", app), \
                    patch.object(cp, "USER_DATA_DIR", ud):
                n = cp._apply_phrase_overrides(force=True)
                self.assertGreaterEqual(n, 1)
                self.assertEqual(cp.TR["zh"]["water_tips"],
                                 ["用户台词覆盖"])
            n = cp._apply_phrase_overrides(force=True)
            self.assertEqual(cp.TR["zh"]["water_tips"], orig)
            self.assertEqual(n, 0)

    def test_export_diagnostics_redacts(self):
        with tempfile.TemporaryDirectory() as td:
            log = os.path.join(td, "pet_diag.log")
            with open(log, "w", encoding="utf-8") as f:
                f.write("[t] START ver=9.9.9\n")
            with open(log + ".1", "w", encoding="utf-8") as f:
                f.write("old log\n")
            settings = os.path.join(td, "settings.json")
            with open(settings, "w", encoding="utf-8") as f:
                json.dump({
                    "water_enabled": True,
                    "history": [{"time": "t", "title": "私密", "text": "x"}],
                    "custom_sound": "C:/Users/me/secret/mine.wav",
                    "update_mirror": "https://user:pass@mirror.example/",
                }, f)
            out = os.path.join(td, "diag.zip")
            with patch.object(cp, "DIAG_LOG", log), \
                    patch.object(cp, "APP_DIR", td), \
                    patch.object(cp, "SETTINGS_FILE", settings), \
                    patch.object(cp, "USER_DATA_DIR", td):
                cp.export_diagnostics_zip(out)
            with zipfile.ZipFile(out) as z:
                names = set(z.namelist())
                self.assertIn("info.txt", names)
                self.assertIn("pet_diag.log", names)
                self.assertIn("pet_diag.log.1", names)
                info = z.read("info.txt").decode("utf-8")
                self.assertIn("version=%s" % cp.APP_VERSION, info)
                red = json.loads(z.read("settings.redacted.json").decode("utf-8"))
                self.assertNotIn("history", red)
                self.assertEqual(red["custom_sound"], "mine.wav")
                self.assertEqual(red["update_mirror"],
                                 "https://mirror.example/")


# ---------- 会话/锁屏/恢复 ----------
class SessionTests(unittest.TestCase):
    def test_message_mapping(self):
        m = clippy_session.session_event_from_message
        self.assertEqual(m(clippy_session.WM_WTSSESSION_CHANGE,
                           clippy_session.WTS_SESSION_LOCK), "lock")
        self.assertEqual(m(clippy_session.WM_WTSSESSION_CHANGE,
                           clippy_session.WTS_SESSION_UNLOCK), "unlock")
        self.assertEqual(m(clippy_session.WM_POWERBROADCAST,
                           clippy_session.PBT_APMSUSPEND), "suspend")
        self.assertEqual(m(clippy_session.WM_POWERBROADCAST,
                           clippy_session.PBT_APMRESUMEAUTOMATIC), "resume")
        self.assertEqual(m(0x1234, 0), "")

    def test_lock_resume_cycle_reschedules_and_shifts_pomo(self):
        x = pet()
        x._recheck_display = Mock()
        x._refresh_dpi = Mock()
        x._reschedule_all = Mock()
        x._resume_after_unhide = Mock()
        x.pomo_running = True
        x.pomo_end_ts = 1000.0
        x.pomo_job = None
        x._tick_pomodoro = Mock()
        cp.ClippyPet._on_session_event(x, "lock")
        self.assertTrue(x._session_locked)
        self.assertGreater(x._session_suspend_ts, 0)
        x._session_suspend_ts = time.time() - 30
        cp.ClippyPet._on_session_event(x, "unlock")
        self.assertFalse(x._session_locked)
        self.assertGreaterEqual(x.pomo_end_ts, 1029.0)
        x._recheck_display.assert_called_once()
        x._refresh_dpi.assert_called_once()
        x._reschedule_all.assert_called_once()
        x._resume_after_unhide.assert_called_once()
        x._tick_pomodoro.assert_called_once()
        self.assertEqual(x._session_suspend_ts, 0.0)

    def test_step_and_resume_paused_when_locked_or_hidden(self):
        x = pet()
        x._after_anim = None
        x._steps = 0
        x._session_locked = True
        x._tray_hidden = True
        cp.ClippyPet._step(x)
        self.assertEqual(x._steps, 0)
        x._session_locked = False
        x._seq = ["x"]
        x._step = Mock()
        x._idle_next = Mock()
        cp.ClippyPet._resume_after_unhide(x)
        x._step.assert_not_called()
        x._tray_hidden = False
        cp.ClippyPet._resume_after_unhide(x)
        x._step.assert_called_once()
        x._seq = None
        cp.ClippyPet._resume_after_unhide(x)
        x._idle_next.assert_called_once()

    def test_tick_drains_session_queue(self):
        x = pet()
        x._session_q = __import__("queue").Queue()
        x._session_q.put("lock")
        x._tray_pump = Mock()
        x._wake_pump = Mock()
        x._recheck_display = Mock()
        x._refresh_dpi = Mock()
        x._update_tray_status = Mock()
        x._tick_times = {}
        x._hk_event_mode = False
        x._wake_h = 0
        x._tick_job = None
        cp.ClippyPet._main_tick(x)
        self.assertTrue(x._session_locked)


# ---------- 皮肤校验 / ETag / 下载 ----------
class _Resp(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class SkinVerifyTests(unittest.TestCase):
    def _run_download(self, x, release, fake_dl):
        def fake_bg(fn, done):
            try:
                done(fn(), None)
            except Exception as e:
                done(None, e)
        x._update_busy = False
        x._ota = None
        with tempfile.TemporaryDirectory() as td, \
                patch.object(cp, "UPDATE_STAGE_DIR", td), \
                patch.object(cp, "_fetch_release_latest",
                             return_value=release), \
                patch.object(cp, "_download_to", side_effect=fake_dl), \
                patch.object(x, "_bg_call", side_effect=fake_bg), \
                patch.object(cp, "_install_skin_zip",
                             return_value=os.path.join(td, "x")) as inst:
            x._pending_skin_dl = "genie"
            cp.ClippyPet._download_skin(x)
        return inst

    def test_missing_hash_fails_closed(self):
        x = pet()
        x._set_skin = Mock()
        release = {"assets": [{
            "name": "ClippyPet-skin-genie.zip",
            "browser_download_url": "https://github.com/x/y.zip"}]}
        def fake_dl(url, dest, **kw):
            with open(dest, "wb") as f:
                f.write(b"payload")
            return dest
        inst = self._run_download(x, release, fake_dl)
        inst.assert_not_called()
        x._set_skin.assert_not_called()
        last = x._ota_say.call_args_list[-1]
        self.assertEqual(last[0][0], "ota_dl_fail")

    def test_bad_hash_retries_once_then_installs(self):
        import hashlib
        x = pet()
        x._set_skin = Mock()
        good = b"good-skin-payload"
        digest = hashlib.sha256(good).hexdigest()
        release = {"assets": [{
            "name": "ClippyPet-skin-genie.zip",
            "browser_download_url": "https://github.com/x/y.zip",
            "digest": "sha256:" + digest}]}
        attempts = []

        def fake_dl(url, dest, **kw):
            attempts.append(dest)
            with open(dest, "wb") as f:
                f.write(b"corrupt" if len(attempts) == 1 else good)
            return dest

        inst = self._run_download(x, release, fake_dl)
        self.assertEqual(len(attempts), 2)
        inst.assert_called_once()
        self.assertEqual(inst.call_args.kwargs.get("require_expected"), True)
        x._set_skin.assert_called_once_with("genie")


class ReleaseFetchTests(unittest.TestCase):
    def setUp(self):
        clippy_ota._reset_release_cache()

    def tearDown(self):
        clippy_ota._reset_release_cache()

    def test_etag_304_returns_cache(self):
        rel = {"tag_name": "v9.9.9", "assets": []}
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append(req)
            if len(calls) == 1:
                return _Resp(json.dumps(rel).encode(), headers={"ETag": 'W/"abc"'})
            raise clippy_ota.urllib.error.HTTPError(
                req.full_url, 304, "Not Modified", None, None)

        with patch.object(clippy_ota.urllib.request, "urlopen", fake_urlopen):
            first = clippy_ota._fetch_release_latest()
            second = clippy_ota._fetch_release_latest()
        self.assertEqual(first, rel)
        self.assertEqual(second, rel)
        self.assertEqual(calls[1].headers.get("If-none-match"), 'W/"abc"')

    def test_falls_back_to_api_mirror(self):
        rel = {"tag_name": "v9.9.9", "assets": []}
        calls = []
        state = {"n": 0}

        def fake_urlopen(req, timeout=0):
            calls.append(req.full_url)
            state["n"] += 1
            if state["n"] == 1:
                raise clippy_ota.urllib.error.URLError("blocked")
            return _Resp(json.dumps(rel).encode(), headers={"ETag": "x"})

        with patch.object(clippy_ota.urllib.request, "urlopen", fake_urlopen):
            got = clippy_ota._fetch_release_latest("https://mirror.example/")
        self.assertEqual(got, rel)
        self.assertEqual(calls[0], clippy_ota.GITHUB_API_LATEST)
        self.assertEqual(calls[1],
                         "https://mirror.example/" + clippy_ota.GITHUB_API_LATEST)
        self.assertNotIn("If-None-Match", calls[1] if isinstance(calls[1], dict) else {})

    def test_download_candidates_and_invalid_mirror(self):
        u = "https://github.com/x/y/releases/download/v1/a.zip"
        self.assertEqual(
            clippy_ota._download_candidates(u, "https://gh.example/"),
            [u, "https://gh.example/" + u])
        self.assertEqual(clippy_ota._download_candidates(u, "ftp://x"), [u])
        self.assertEqual(clippy_ota._download_candidates("http://evil/x", "https://m"), [])
        self.assertEqual(clippy_ota._api_mirror_url("https://api.github.com/x", "ftp://m"), "")


# ---------- 目录版更新辅助脚本 ----------
class DirUpdateHelperTests(unittest.TestCase):
    FAST = dict(wait_poll=1, launch_grace=2, launch_retry=2)

    def _make_app(self, td, with_cmd=False):
        app_dir = os.path.join(td, "app")
        old_exe = os.path.join(app_dir, "ClippyPet-v1.0.0.exe")
        os.makedirs(os.path.join(app_dir, "_internal"))
        with open(old_exe, "wb") as f:
            f.write(b"old-exe")
        with open(os.path.join(app_dir, "_internal", "old.txt"), "w") as f:
            f.write("old")
        return app_dir, old_exe

    def _make_stage(self, td, new_name, exe_src_bytes):
        staged = os.path.join(td, "staged", "ClippyPet-v2.0.0")
        os.makedirs(os.path.join(staged, "_internal"))
        new_exe = os.path.join(staged, new_name)
        with open(new_exe, "wb") as f:
            f.write(exe_src_bytes)
        with open(os.path.join(staged, "_internal", "new.txt"), "w") as f:
            f.write("new")
        return staged

    def test_helper_contains_rollback_and_cleanup(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app_dir, old_exe = self._make_app(td)
            new_exe = os.path.join(app_dir, "ClippyPet-v2.0.0.exe")
            staged = self._make_stage(td, "ClippyPet-v2.0.0.exe", b"x")
            helper = clippy_update_helper.write_dir_update_helper(
                staged, app_dir, old_exe, new_exe, stage_dir=os.path.join(td, "stage"),
                app_version="9.9.9", autostart_key="Software\\Test\\Run",
                autostart_name_default="ClippyPetTest", old_pid=1234,
                autostart=True)
            with open(helper, encoding="mbcs", errors="replace") as f:
                text = f.read()
        self.assertIn("robocopy", text)
        self.assertIn("_internal.bak", text)
        self.assertIn("update_failed.txt", text)
        self.assertIn("restoring old version", text)
        self.assertIn("ClippyPet-v2.0.0.exe", text)
        self.assertIn("reg add", text)

    def test_rollback_when_new_exe_exits(self):
        whoami = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                              "System32", "whoami.exe")
        if not os.path.exists(whoami):
            self.skipTest("whoami unavailable")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app_dir, old_exe = self._make_app(td)
            with open(whoami, "rb") as f:
                with open(old_exe, "wb") as g:
                    g.write(f.read())
            new_exe = os.path.join(app_dir, "ClippyPet-v2.0.0.exe")
            with open(whoami, "rb") as f:
                data = f.read()
            staged = self._make_stage(td, "ClippyPet-v2.0.0.exe", data)
            stage = os.path.join(td, "stage")
            helper = clippy_update_helper.write_dir_update_helper(
                staged, app_dir, old_exe, new_exe, stage_dir=stage,
                app_version="9.9.9", autostart_key="Software\\Test\\Run",
                autostart_name_default="ClippyPetTest", old_pid=None,
                **self.FAST)
            subprocess_ret = __import__("subprocess").run(
                ["cmd", "/c", helper], timeout=30)
            self.assertEqual(subprocess_ret.returncode, 0)
            time.sleep(0.3)
            # whoami 秒退 → 新进程检查失败 → 回滚旧 exe 与 _internal
            self.assertFalse(os.path.exists(new_exe))
            self.assertTrue(os.path.exists(old_exe))
            self.assertFalse(os.path.exists(os.path.join(app_dir, "_internal", "new.txt")))
            self.assertTrue(os.path.exists(os.path.join(app_dir, "_internal", "old.txt")))
            self.assertTrue(os.path.exists(os.path.join(stage, "update_failed.txt")))
            # 清理可能的回退启动进程
            __import__("subprocess").run(
                ["taskkill", "/F", "/IM", "ClippyPet-v1.0.0.exe"],
                capture_output=True)
            time.sleep(0.3)

    def test_success_replaces_files_and_removes_old(self):
        cmd_src = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                               "System32", "cmd.exe")
        if not os.path.exists(cmd_src):
            self.skipTest("cmd.exe unavailable")
        import shutil
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app_dir, old_exe = self._make_app(td)
            new_exe = os.path.join(app_dir, "ClippyPet-v2.0.0.exe")
            staged = os.path.join(td, "staged", "ClippyPet-v2.0.0")
            os.makedirs(os.path.join(staged, "_internal"))
            shutil.copy(cmd_src, os.path.join(staged, "ClippyPet-v2.0.0.exe"))
            with open(os.path.join(staged, "_internal", "new.txt"), "w") as f:
                f.write("new")
            stage = os.path.join(td, "stage")
            helper = clippy_update_helper.write_dir_update_helper(
                staged, app_dir, old_exe, new_exe, stage_dir=stage,
                app_version="9.9.9", autostart_key="Software\\Test\\Run",
                autostart_name_default="ClippyPetTest", old_pid=None,
                **self.FAST)
            try:
                r = __import__("subprocess").run(["cmd", "/c", helper],
                                                  timeout=30)
                self.assertEqual(r.returncode, 0)
                self.assertTrue(os.path.exists(new_exe))
                self.assertFalse(os.path.exists(old_exe))
                self.assertFalse(os.path.exists(old_exe + ".bak"))
                self.assertFalse(os.path.exists(os.path.join(app_dir, "_internal", "old.txt")))
                self.assertTrue(os.path.exists(os.path.join(app_dir, "_internal", "new.txt")))
                self.assertFalse(os.path.exists(os.path.join(stage, "update_failed.txt")))
                self.assertFalse(os.path.exists(staged))
            finally:
                __import__("subprocess").run(
                    ["taskkill", "/F", "/IM", "ClippyPet-v2.0.0.exe"],
                    capture_output=True)
                time.sleep(0.3)


if __name__ == "__main__":
    unittest.main()

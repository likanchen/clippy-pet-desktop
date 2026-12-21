"""Deterministic regression checks; no desktop, keyboard injection or user settings."""
import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clippy_pet as cp


class Scheduler:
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
    x._quitting = x._dnd_active = x._skin_switching = False
    x._pending_skin = None
    x.skin = "clippy"
    x._idle_anim = "Idle"
    x.act = {"goodbye": "GoodBye", "greet": "Greeting", "surprise": "Alert",
             "sleep": "Sleep", "water": "Alert", "exercise": "Alert"}
    x.animations = {name: {"useExitBranching": False, "frames": [
        {"f": "one", "d": 100}, {"f": "two", "d": 100},
        {"f": "three", "d": 100}]} for name in
        ("Idle", "GoodBye", "Greeting", "Alert", "Sleep")}
    x._anim_priority = 0
    x._after_anim = None
    x._on_done = None
    x._seq = None
    x._last_drawn = None
    x.canvas = Mock()
    x._img_item = 1
    x._photo = Mock(return_value=object())
    x._blank_img = object()
    x._idle_next = Mock()
    x._hk_job = None
    x._hk_running = False
    x._hk_prev = {}
    x.hotkey_on = False
    x.hotkey_map = cp.DEFAULT_HOTKEYS
    x.sound_on = True
    x.sound_choice = cp.SOUND_DEFAULT
    x.bubble = None
    x.water_job = x.exercise_job = x.pomo_job = x._dnd_job = None
    x._ota_job = None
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
    x._reminders_paused_until = 0.0
    x._bubble_prio = 0
    x._bubble_queue = []
    x._say_swapping = False
    x.pos_x = None
    x.pos_y = None
    x._drag_moved = False
    x.water_enabled = x.exercise_enabled = True
    x.water_interval = 45 * 60000
    x.exercise_interval = 60 * 60000
    x.pomo_work_min, x.pomo_break_min = 25, 5
    x.pin_on, x.dnd_on, x.lang, x.zoom = True, False, "zh", 1.5
    x.say = Mock()
    x.tr = Mock(return_value="message")
    return x


class OptimizationTests(unittest.TestCase):
    def test_switch_callback_survives_double_click_and_reminder(self):
        x = pet()
        x._do_switch_skin = Mock()
        x.root.bell = Mock()
        x._set_skin("merlin")
        callback = x._on_done
        x._double_click(None)
        x._fire_water()
        self.assertEqual(x._anim_name, "GoodBye")
        self.assertEqual(x._on_done, callback)
        x._step(); x._step()
        x._do_switch_skin.assert_called_once()
        self.assertEqual(x._anim_priority, 0)

    def test_quit_preempts_switch_and_cannot_be_interrupted(self):
        x = pet()
        x._set_skin("merlin")
        x._do_exit = Mock()
        x.quit()
        x._double_click(None)
        self.assertFalse(x._skin_switching)
        self.assertIsNone(x._pending_skin)
        self.assertEqual(x._on_done, x._do_exit)
        x._step(); x._step()
        x._do_exit.assert_called_once()

    def test_failed_skin_load_restores_old_state_and_unlocks(self):
        x = pet()
        x.root.update_idletasks = Mock()
        for name in ("winfo_rootx", "winfo_rooty", "winfo_width", "winfo_height"):
            setattr(x.root,name,Mock(return_value=100))
        x.fw=x.fh=100; x.size=(100,100); x.frames_dir="old"
        x._idle_anims=["Idle"]; x._cache={}; x._cache_limit=200
        x._pending_skin="merlin"; x._skin_switching=True
        x._load_assets=Mock(side_effect=FileNotFoundError("missing"))
        with self.assertLogs(cp.logger,level="ERROR"):
            x._do_switch_skin()
        self.assertEqual(x.skin,"clippy")
        self.assertEqual(x.frames_dir,"old")
        self.assertFalse(x._skin_switching)
        x._idle_next.assert_called_once()

    def test_missing_semantic_uses_idle(self):
        x = pet(); x.act["missing"] = None
        self.assertEqual(x._a("missing"), "Idle")

    def test_bubble_switches_are_persisted_and_cancel_timer(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cp, "SETTINGS_FILE", str(Path(tmp)/"settings.json")):
            x = pet()
            x._schedule_water(100); x._schedule_exercise(100)
            x._on_action("water_off"); x._on_action("ex_off")
            data = cp._load_settings()
            self.assertFalse(data["water_enabled"])
            self.assertFalse(data["exercise_enabled"])
            self.assertIsNone(x.water_job)
            self.assertIsNone(x.exercise_job)

    def test_invalid_settings_fall_back(self):
        data = cp._validate_settings({"zoom": float("nan"), "lang": [],
            "skin": {}, "water_interval_min": -1, "exercise_interval_min": "60",
            "pomo_work_min": True, "pomo_break_min": 181, "pin_on": "false",
            "hotkey_map": {"save": {"key": "s", "mods": None}}})
        self.assertEqual(data, {"hotkey_map": {}})
        valid = {"zoom": 4, "pomo_work_min": 1, "pin_on": False, "lang": "en"}
        self.assertEqual(cp._validate_settings(valid), valid)

    def test_migration_reads_legacy_only_when_new_file_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            new, old = str(Path(tmp)/"user"/"settings.json"), str(Path(tmp)/"legacy.json")
            Path(old).write_text('{"lang":"en"}')
            with patch.object(cp,"SETTINGS_FILE",new), patch.object(cp,"DEFAULT_SETTINGS_FILE",new), patch.object(cp,"LEGACY_SETTINGS_FILE",old):
                self.assertEqual(cp._load_settings()["lang"], "en")
                x = pet(); self.assertTrue(x._save_settings())
                self.assertEqual(cp._load_settings()["lang"], "zh")
                self.assertTrue(Path(old).exists())

    def test_settings_file_is_portable_next_to_app(self):
        self.assertEqual(cp.SETTINGS_FILE, os.path.join(cp.APP_DIR, "settings.json"))
        self.assertEqual(cp.LEGACY_SETTINGS_FILE, cp.DEFAULT_SETTINGS_FILE)
        self.assertNotEqual(cp.SETTINGS_FILE, cp.DEFAULT_SETTINGS_FILE)

    def test_failed_atomic_save_keeps_original_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cp,"SETTINGS_FILE",str(Path(tmp)/"settings.json")):
            Path(cp.SETTINGS_FILE).write_text('{"lang":"en"}')
            with patch.object(cp.os,"replace",side_effect=PermissionError("denied")), self.assertLogs(cp.logger,level="ERROR"):
                self.assertFalse(pet()._save_settings())
            self.assertEqual(cp._load_settings()["lang"], "en")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_hotkey_edges_reset_on_modifier_release(self):
        x = pet(); x.hotkey_on = True; x._hk_fire = Mock()
        held = set()
        fake = types.SimpleNamespace(user32=types.SimpleNamespace(
            GetAsyncKeyState=lambda key: 0x8000 if key in held else 0))
        with patch.object(ctypes,"windll",fake,create=True):
            held.update([0x11,0x53]); x._hk_tick(); x._hk_tick()
            held.clear(); x._hk_tick()
            held.update([0x11,0x53]); x._hk_tick()
        self.assertEqual(x._hk_fire.call_count,2)

    def test_hotkey_timer_only_while_enabled_and_no_duplicates(self):
        x = pet(); x._hk_tick = Mock()
        x._start_hotkey_poll(); self.assertFalse(x.root.jobs)
        x.hotkey_on = True
        x._start_hotkey_poll(); x._start_hotkey_poll()
        self.assertEqual(len(x.root.jobs),1)
        self.assertEqual(x.root.jobs[x._hk_job][0],cp.HOTKEY_POLL_MS)
        x.root.run(x._hk_job); x._hk_tick.assert_called_once()
        self.assertEqual(len(x.root.jobs),1)
        x._stop_hotkey_poll(); self.assertFalse(x.root.jobs)

    def test_cache_budget_and_lru_at_large_zoom(self):
        x = pet(); x.size = (800,640); x.frames_dir = "unused"
        x._fix_edges = lambda image: image
        del x._photo
        with patch.object(cp.ImageTk,"PhotoImage",side_effect=lambda im: object()):
            x._rebuild_cache()
            self.assertLessEqual(x._cache_limit * 800 * 640 * 4, cp.FRAME_CACHE_BUDGET)
            self.assertLess(x._cache_limit,cp.MAX_FRAME_CACHE)
            with patch.object(cp.Image,"open") as opened:
                opened.return_value.__enter__.return_value.convert.return_value = object()
                x._photo("pinned")
                for i in range(x._cache_limit+10):
                    x._photo(str(i)); x._photo("pinned")
                self.assertEqual(len(x._cache),x._cache_limit)
                self.assertIn("pinned",x._cache)
                self.assertNotIn("0",x._cache)

    def test_hidden_animation_pauses_and_resumes(self):
        x = pet(); x.play("Alert")
        x._dnd_active = True; x._pause_animation()
        calls, steps = x._photo.call_count, x._steps
        x._step()
        self.assertFalse(x.root.jobs)
        self.assertEqual(x._photo.call_count,calls)
        self.assertEqual(x._steps,steps)
        x.root.deiconify = Mock()
        x._dnd_restore()
        self.assertFalse(x._dnd_active)
        self.assertEqual(x._steps,steps+1)
        self.assertIsNotNone(x._after_anim)

    def test_quit_while_hidden_is_immediate(self):
        x = pet(); x.play("Alert"); x._dnd_active=True; x._do_exit=Mock()
        x.quit(); x._do_exit.assert_called_once()
        self.assertIsNone(x._after_anim)

    def test_packaging_only_contains_runtime_assets(self):
        base=Path(cp.BASE)
        class BuildComplete(Exception): pass
        def capture(*args,**kwargs):
            entries=kwargs["datas"]
            self.assertEqual(len(entries),13)  # 默认皮肤 + clippy.ico + 10 皮肤预览图
            for src,dst in entries:
                self.assertTrue(Path(src).exists(),src)
                if Path(src).name == "clippy.ico" or "skin_thumbs" in Path(dst).parts:
                    continue
                self.assertNotIn("skins",Path(dst).parts)
                self.assertNotIn("dl",Path(dst).parts)
            raise BuildComplete()
        with self.assertRaises(BuildComplete):
            exec(compile((base/"ClippyPet-v0.2.12.spec").read_text(encoding="utf-8"),"spec","exec"),
                 {"SPECPATH":str(base),"Analysis":capture})
        for skin,_ in cp.SKINS:
            root=base/"assets"/skin
            data=json.loads((root/"animations.json").read_text())
            for animation in data["animations"].values():
                for frame in animation["frames"]:
                    if frame["f"]:
                        self.assertTrue((root/"frames"/(frame["f"]+".png")).is_file())

    def test_single_frame_exit_branching_animation_does_not_crash(self):
        # 回归：useExitBranching=True 的单帧动画（peedy/GetAttentionReturn 即如此）
        # 曾使 _step 的末帧哨兵守卫把 _cur 留在 None，f["d"] 抛
        # TypeError: 'NoneType' object is not subscriptable。
        x = pet()
        x.animations["Solo"] = {"useExitBranching": True,
                                "frames": [{"f": "f_0_0", "d": 80}]}
        try:
            ok = x.play("Solo")
        except TypeError as exc:
            self.fail(f"single-frame useExit animation crashed: {exc}")
        self.assertTrue(ok)
        self.assertIsNotNone(x._cur)

    def test_bubble_button_hides_before_firing_action(self):
        # 回归：_on_click 曾先 on_action 后 hide()。on_action 内 say()（如 water_done）
        # 会先创建新气泡赋给 pet.bubble，随后旧气泡 hide() -> hide_cb() 无条件把
        # pet.bubble 置回 None，新气泡成孤儿（后续 say 不再隐藏它 → 叠屏）。
        # 正确顺序：先 hide 再触发回调。
        order = []
        fake = types.SimpleNamespace()
        fake._buttons = [((0, 0, 10, 10), "water_done")]
        fake._close_rect = (100, 100, 110, 110)
        fake._in_rect = lambda px, py, r: r[0] <= px <= r[2] and r[1] <= py <= r[3]
        fake.on_action = lambda key: order.append("action")
        fake.hide = lambda: order.append("hide")
        cp.SpeechBubble._on_click(fake, types.SimpleNamespace(x=5, y=5))
        self.assertEqual(order, ["hide", "action"])

    def test_rect_covers_monitor_helper(self):
        # 全屏几何判定的纯函数回归（窗口矩形 vs 显示器整屏区域）
        x = pet()
        self.assertTrue(x._rect_covers_monitor(0, 0, 1920, 1080, 0, 0, 1920, 1080))
        # 不可见边框外扩在容差内 → 仍算覆盖
        self.assertTrue(x._rect_covers_monitor(-7, -7, 1927, 1087, 0, 0, 1920, 1080))
        # 高度差一个任务栏（48px）→ 不算覆盖（任务栏可见时的最大化窗口）
        self.assertFalse(x._rect_covers_monitor(0, 0, 1920, 1032, 0, 0, 1920, 1080))
        # 位置不从显示器左上角开始 → 不算覆盖
        self.assertFalse(x._rect_covers_monitor(10, 10, 1930, 1090, 0, 0, 1920, 1080))
        # 普通小窗 → 不算覆盖
        self.assertFalse(x._rect_covers_monitor(100, 100, 500, 400, 0, 0, 1920, 1080))

    @unittest.skipUnless(sys.platform == "win32", "Windows-only")
    def test_hwnd_pid_identifies_own_window(self):
        # 回归：旧实现拿 winfo_id()（Tk 内部 ID，实测 0xe1536）当 HWND 与
        # GetForegroundWindow() 比较，永远不相等 →「前台是 clippy」分支成
        # 死代码，置顶点开宠物后全屏应用被漏判。修复按「窗口所属进程==
        # 自身 PID」识别本进程窗口（宠物/气泡/设置窗一并覆盖）。
        import tkinter as tk
        x = pet()
        root = tk.Tk()
        root.withdraw()
        try:
            root.update()
            hwnd = int(root.wm_frame(), 0)  # Windows 下 wm_frame 返回真实 HWND
            self.assertGreater(hwnd, 0)
            self.assertEqual(x._hwnd_pid(hwnd),
                             ctypes.windll.kernel32.GetCurrentProcessId())
            # 无效句柄 → 0，不会误判为本进程窗口
            self.assertEqual(x._hwnd_pid(0), 0)
        finally:
            root.destroy()

    def test_sound_settings_validate_and_persist(self):
        # sound_on 必须是真 bool；sound_choice 必须在 SOUND_KEYS 内
        self.assertEqual(cp._validate_settings(
            {"sound_on": "yes", "sound_choice": "nope"}), {})
        good = {"sound_on": True, "sound_choice": "ding"}
        self.assertEqual(cp._validate_settings(good), good)
        # 存取回环：_save_settings 写入、_load_settings 校验读回
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                cp, "SETTINGS_FILE", str(Path(tmp) / "settings.json")):
            x = pet()
            x.sound_on = False
            x.sound_choice = "chime"
            self.assertTrue(x._save_settings())
            back = cp._load_settings()
            self.assertIs(back["sound_on"], False)
            self.assertEqual(back["sound_choice"], "chime")

    def test_sound_wav_synthesis(self):
        # 合成 WAV：文件存在、格式正确、时长≈乐谱总长；未知键→None；二次命中缓存
        import wave
        orig = cp.USER_DATA_DIR
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cp.USER_DATA_DIR = tmp
                path = cp._ensure_sound_wav("ding")
                self.assertTrue(path and Path(path).is_file())
                with wave.open(path) as w:
                    self.assertEqual(w.getnchannels(), 1)
                    self.assertEqual(w.getsampwidth(), 2)
                    self.assertAlmostEqual(
                        w.getnframes() / w.getframerate(), 0.30, delta=0.02)
                self.assertIsNone(cp._ensure_sound_wav("nope"))
                self.assertEqual(cp._ensure_sound_wav("ding"), path)
        finally:
            cp.USER_DATA_DIR = orig

    def test_drag_moves_bubble_with_pet(self):
        # 回归：拖动本体时气泡应同步平移（旧实现只动 root，气泡留在原地）
        import re
        x = pet()
        moves = []

        class FakeRoot:
            def __init__(self):
                self.x = self.y = 500
            def winfo_rootx(self):
                return self.x
            def winfo_rooty(self):
                return self.y
            def geometry(self, s):
                moves.append(("root", s))
                m = re.match(r"\+(-?\d+)\+(-?\d+)$", s)
                self.x, self.y = int(m.group(1)), int(m.group(2))

        class FakeBubble:
            def __init__(self):
                self.x, self.y = 600, 400
            def winfo_exists(self):
                return True
            def winfo_rootx(self):
                return self.x
            def winfo_rooty(self):
                return self.y
            def geometry(self, s):
                moves.append(("bubble", s))
                m = re.match(r"\+(-?\d+)\+(-?\d+)$", s)
                self.x, self.y = int(m.group(1)), int(m.group(2))

        x.root = FakeRoot()
        x.bubble = FakeBubble()
        x._drag = (10, 10)
        # 本体 (500,500)→(510,520)：位移 (+10,+20)；气泡 (600,400)→(610,420)
        x._drag_move(types.SimpleNamespace(x_root=520, y_root=530))
        self.assertEqual(moves, [("root", "+510+520"), ("bubble", "+610+420")])

    def test_drag_survives_destroyed_bubble(self):
        # 气泡在拖动中恰好销毁 → 不动它、不崩溃
        x = pet()

        class FakeRoot:
            def winfo_rootx(self):
                return 500
            def winfo_rooty(self):
                return 500
            def geometry(self, s):
                pass

        class DeadBubble:
            def winfo_exists(self):
                return False
            def geometry(self, s):
                raise AssertionError("dead bubble must not move")

        dead = DeadBubble()
        x.root = FakeRoot()
        x.bubble = dead
        x._drag = (0, 0)
        x._drag_move(types.SimpleNamespace(x_root=501, y_root=501))
        self.assertIs(x.bubble, dead)


if __name__ == "__main__":
    unittest.main()

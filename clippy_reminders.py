# -*- coding: utf-8 -*-
"""提醒/专注/日程/待办/护眼 业务逻辑（Tk mixin，无主程序循环依赖）。

通过 Mixin 注入 ClippyPet，主程序仅保留生命周期与菜单；纯时间计算函数
（安静时段、下一次日程）可独立单测。
"""
import logging
import random
import re
import time
from datetime import datetime, timedelta

from clippy_bubble import BubbleInput, SettingsDialog

logger = logging.getLogger("clippy_pet")

FIRST_DELAY_S = 5


def _in_quiet_range(hour, start, end):
    """hour 是否落在 [start, end) 内（支持跨午夜；start==end 表示未启用）。"""
    start, end = int(start), int(end)
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _quiet_seconds_left(ts, start, end):
    """从时间戳 ts 起还需在安静时段停留的秒数（0 表示当前不安静）。"""
    lt = time.localtime(ts)
    if not _in_quiet_range(lt.tm_hour, start, end):
        return 0
    end_today = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday,
                             int(end), 0, 0, -1, -1, -1))
    if end_today <= ts:
        end_today += 86400
    return max(1, int(end_today - ts))


def next_schedule_occurrence(schedules, now=None):
    """返回 (timestamp, index)：最近的下一次启用日程；无有效日程返回 (None, None)。
    days 采用 Python weekday：周一=0 … 周日=6；缺省/空列表表示每天。"""
    now_ts = time.time() if now is None else float(now)
    now_dt = datetime.fromtimestamp(now_ts)
    best_ts = None
    best_idx = None
    for i, s in enumerate(schedules or []):
        if not isinstance(s, dict) or not s.get("enabled", True):
            continue
        m = re.match(r"^([01]?\d|2[0-3]):([0-5]\d)$",
                     str(s.get("time") or "").strip())
        if not m:
            continue
        hh, mm = int(m.group(1)), int(m.group(2))
        days = s.get("days")
        day_set = None
        if isinstance(days, list) and days:
            day_set = {d for d in days if isinstance(d, int) and 0 <= d <= 6}
            if not day_set:
                day_set = None
        for add in range(0, 8):
            cand = (now_dt + timedelta(days=add)).replace(
                hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now_dt:
                continue
            if day_set is not None and cand.weekday() not in day_set:
                continue
            ts = cand.timestamp()
            if best_ts is None or ts < best_ts:
                best_ts, best_idx = ts, i
            break
    return best_ts, best_idx


class ReminderMixin:
    """喝水/锻炼/护眼/番茄钟 + 定时日程 + 待办清单。"""

    # ---------- 调度 ----------
    def _cancel_job(self, attr):
        job = getattr(self, attr, None)
        if job:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            setattr(self, attr, None)

    def _reschedule_all(self, first_run=False):
        delay = FIRST_DELAY_S * 1000 if first_run else 0
        if self.water_enabled:
            self._schedule_water(self.water_interval + delay)
        if self.exercise_enabled:
            self._schedule_exercise(self.exercise_interval + delay)
        if getattr(self, "eye_enabled", False):
            self._schedule_eye(self.eye_interval + delay)
        self._reschedule_schedules()

    def _schedule_water(self, ms):
        self._cancel_job("water_job")
        self.water_job = self.root.after(int(ms), self._fire_water)

    def _schedule_exercise(self, ms):
        self._cancel_job("exercise_job")
        self.exercise_job = self.root.after(int(ms), self._fire_exercise)

    def _schedule_eye(self, ms):
        self._cancel_job("eye_job")
        self.eye_job = self.root.after(int(ms), self._fire_eye)

    def _reminder_deferred_ms(self, now=None):
        """需顺延的毫秒数（临时暂停 / 安静时段），0 表示现在可以提醒。"""
        now = time.time() if now is None else now
        until = getattr(self, "_reminders_paused_until", 0.0) or 0.0
        if until > now:
            return max(1000, int((until - now) * 1000))
        defer = 0
        for enabled_key, start_key, end_key, dflt in (
                ("quiet_enabled", "quiet_start", "quiet_end", (22, 8)),
                ("quiet2_enabled", "quiet2_start", "quiet2_end", (12, 13))):
            if not getattr(self, enabled_key, False):
                continue
            sec = _quiet_seconds_left(now, getattr(self, start_key, dflt[0]),
                                      getattr(self, end_key, dflt[1]))
            if sec > 0:
                defer = max(defer, max(1000, sec * 1000))
        return defer

    def _alert(self, semantic):
        if self._dnd_active or getattr(self, "_session_locked", False):
            return                # 全屏免打扰 / 锁屏：不响铃、不表演
        self._play_sound()
        self.play_semantic(semantic,
                           on_done=self._idle_next)

    # ---------- 喝水 / 锻炼 / 护眼 ----------
    def _fire_water(self):
        self.water_job = None
        if not self.water_enabled or self._quitting:
            return
        if self._dnd_active or getattr(self, "_session_locked", False):
            self._schedule_water(self.water_interval)
            return
        defer = self._reminder_deferred_ms()
        if defer:
            self._schedule_water(defer)
            return
        self._alert("water")
        self.say(random.choice(self.tr("water_tips")),
                 buttons=[(self.tr("btn_done"), "water_done"),
                          (self.tr("btn_snooze", n=self.snooze_min), "water_snooze"),
                          (self.tr("btn_off"), "water_off")],
                 priority=25)
        self._schedule_water(self.water_interval)

    def _fire_exercise(self):
        self.exercise_job = None
        if not self.exercise_enabled or self._quitting:
            return
        if self._dnd_active or getattr(self, "_session_locked", False):
            self._schedule_exercise(self.exercise_interval)
            return
        defer = self._reminder_deferred_ms()
        if defer:
            self._schedule_exercise(defer)
            return
        self._alert("exercise")
        self.say(random.choice(self.tr("ex_tips")),
                 buttons=[(self.tr("btn_ex_done"), "ex_done"),
                          (self.tr("btn_snooze", n=self.snooze_min), "ex_snooze"),
                          (self.tr("btn_off"), "ex_off")],
                 priority=25)
        self._schedule_exercise(self.exercise_interval)

    def _fire_eye(self):
        self.eye_job = None
        if not getattr(self, "eye_enabled", False) or self._quitting:
            return
        if self._dnd_active or getattr(self, "_session_locked", False):
            self._schedule_eye(self.eye_interval)
            return
        defer = self._reminder_deferred_ms()
        if defer:
            self._schedule_eye(defer)
            return
        self._alert("think")
        self.say(random.choice(self.tr("eye_tips")),
                 title=self.tr("eye_title"),
                 buttons=[(self.tr("btn_ok"), "eye_ok"),
                          (self.tr("btn_snooze", n=5), "eye_snooze")],
                 priority=25)
        self._schedule_eye(self.eye_interval)

    # ---------- 番茄钟 ----------
    def start_pomodoro(self):
        if self.pomo_running:
            self.say(self.tr("pomo_running"), auto_hide_ms=4000)
            return
        self.pomo_running = True
        self._start_work_phase()

    def _start_work_phase(self):
        self.pomo_phase = "work"
        self.pomo_end_ts = time.time() + self.pomo_work_min * 60
        self._pomo_write_played = False
        self.play(self._a("think"), on_done=self._idle_next)
        if not self._dnd_active:
            self.say(self.tr("pomo_start", n=self.pomo_work_min),
                     auto_hide_ms=5000)
        self._tick_pomodoro()

    def _start_break_phase(self):
        self.pomo_phase = "break"
        self.pomo_end_ts = time.time() + self.pomo_break_min * 60
        self.play(self._a("sleep"), on_done=self._idle_next)
        if not self._dnd_active:
            self.say(self.tr("pomo_break", n=self.pomo_break_min),
                     auto_hide_ms=6000)
        self._tick_pomodoro()

    def _tick_pomodoro(self):
        if not self.pomo_running:
            return
        remain = self.pomo_end_ts - time.time()
        if remain <= 0:
            if self.pomo_phase == "work":
                self.pomo_count += 1
                self._alert("happy")
                self._start_break_phase()
                return          # 休息阶段 tick 已由 _start_break_phase 排好
            else:
                self._alert("artsy")
                if not self._dnd_active:
                    self.say(self.tr("pomo_done", n=self.pomo_count),
                             buttons=[(self.tr("btn_pomo_next"), "pomo_next"),
                                      (self.tr("btn_pomo_stop"), "pomo_stop")],
                             priority=25)
            return
        if remain <= 60 and self.pomo_phase == "work" and \
                not self._pomo_write_played:
            self._pomo_write_played = True
            self.play(self._a("write"), on_done=self._idle_next)
        self.pomo_job = self.root.after(1000, self._tick_pomodoro)

    def stop_pomodoro(self):
        if not self.pomo_running:
            return
        self.pomo_running = False
        self.pomo_phase = None
        self._pomo_write_played = False
        self._cancel_job("pomo_job")
        self._idle_next()
        self.say(self.tr("pomo_stopped", n=self.pomo_count), auto_hide_ms=4000)

    # ---------- 设置气泡 ----------
    def _pomo_settings(self, from_menu=False):
        if self.pomo_running:
            self.say(self.tr("pomo_stop_first"), auto_hide_ms=4000)
            return
        dlg = SettingsDialog(
            self.root,
            title=self.tr("settings_title"),
            work_label=self.tr("settings_work"),
            break_label=self.tr("settings_break"),
            work=self.pomo_work_min,
            brk=self.pomo_break_min,
            ok_text=self.tr("btn_ok"),
            cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_pomo_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_pomo_settings(self, work, brk):
        self.pomo_work_min = work
        self.pomo_break_min = brk
        self.say(self.tr("settings_saved", w=work, b=brk), auto_hide_ms=4000)
        self._save_settings()

    def _water_settings(self, from_menu=False):
        dlg = SettingsDialog(
            self.root,
            title=self.tr("water_settings_title"),
            work_label=self.tr("water_settings_label"),
            break_label="", work=self.water_interval // 60000, brk=0,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_water_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            single=True,
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_water_settings(self, minutes):
        self.water_interval = minutes * 60 * 1000
        if self.water_enabled:
            self._schedule_water(self.water_interval)
        self._save_settings()
        self.say(self.tr("water_settings_saved", n=minutes),
                 auto_hide_ms=4000)

    def _exercise_settings(self, from_menu=False):
        dlg = SettingsDialog(
            self.root,
            title=self.tr("ex_settings_title"),
            work_label=self.tr("ex_settings_label"),
            break_label="", work=self.exercise_interval // 60000, brk=0,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_exercise_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            single=True,
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_exercise_settings(self, minutes):
        self.exercise_interval = minutes * 60 * 1000
        if self.exercise_enabled:
            self._schedule_exercise(self.exercise_interval)
        self._save_settings()
        self.say(self.tr("ex_settings_saved", n=minutes),
                 auto_hide_ms=4000)

    # ---------- 健康模式 / 护眼 ----------
    def _health_mode_active(self):
        return bool(getattr(self, "water_enabled", False)
                    and getattr(self, "exercise_enabled", False)
                    and getattr(self, "eye_enabled", False))

    def _toggle_health_mode(self):
        """一键健康模式：开=喝水 45 分 + 锻炼 60 分 + 护眼 20 分；关=停止三者。"""
        enable = not self._health_mode_active()
        if enable:
            self.water_enabled = True
            self.water_interval = 45 * 60 * 1000
            self.exercise_enabled = True
            self.exercise_interval = 60 * 60 * 1000
            self.eye_enabled = True
            self.eye_interval = 20 * 60 * 1000
            for attr, val in (("water_var", True), ("ex_var", True),
                              ("eye_var", True)):
                var = getattr(self, attr, None)
                if var is not None:
                    var.set(val)
            self._reschedule_all()
            self.say(self.tr("health_on_msg"), auto_hide_ms=6000)
        else:
            self.water_enabled = False
            self.exercise_enabled = False
            self.eye_enabled = False
            for attr in ("water_job", "exercise_job", "eye_job"):
                self._cancel_job(attr)
            for attr in ("water_var", "ex_var", "eye_var"):
                var = getattr(self, attr, None)
                if var is not None:
                    var.set(False)
            self.say(self.tr("health_off_msg"), auto_hide_ms=4000)
        self._save_settings()
        self._build_menu()

    def _toggle_eye(self):
        var = getattr(self, "eye_var", None)
        self.eye_enabled = bool(var.get()) if var is not None \
            else not getattr(self, "eye_enabled", False)
        if self.eye_enabled:
            self._schedule_eye(self.eye_interval)
        else:
            self._cancel_job("eye_job")
        self._save_settings()
        self.say(self.tr("eye_on_msg" if self.eye_enabled else "eye_off_msg"),
                 auto_hide_ms=3000)

    def _set_eye_interval(self, minutes):
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            return
        minutes = max(1, min(180, minutes))
        self.eye_interval = minutes * 60 * 1000
        if getattr(self, "eye_enabled", False):
            self._schedule_eye(self.eye_interval)
        self._save_settings()
        self.say(self.tr("eye_settings_saved", n=minutes), auto_hide_ms=3000)

    # ---------- 定时日程 ----------
    def _reschedule_schedules(self):
        self._cancel_job("schedule_job")
        self._schedule_due = None
        schedules = getattr(self, "schedules", None) or []
        if not schedules:
            return
        ts, idx = next_schedule_occurrence(schedules, time.time())
        if ts is None:
            return
        delay = max(1000, int((ts - time.time()) * 1000))
        self._schedule_due = (ts, idx)
        self.schedule_job = self.root.after(delay, self._fire_schedule)

    def _fire_schedule(self):
        self.schedule_job = None
        if self._quitting:
            return
        due = getattr(self, "_schedule_due", None)
        self._schedule_due = None
        now = time.time()
        if due and due[0] <= now + 5 and 0 <= due[1] < len(self.schedules):
            s = self.schedules[due[1]]
            if s.get("enabled", True):
                self._announce_schedule(s)
        self._reschedule_schedules()

    def _announce_schedule(self, s):
        if (self._quitting or self._dnd_active
                or getattr(self, "_session_locked", False)):
            return
        if self._reminder_deferred_ms():
            return
        text = str(s.get("text") or self.tr("schedule_default_text"))
        self._alert("water")
        self.say(text, title=self.tr("schedule_title"),
                 buttons=[(self.tr("btn_ok"), "schedule_ok")],
                 auto_hide_ms=20000, priority=25)

    def _schedule_label(self, s, short=False):
        tm = str(s.get("time") or "")
        days = sorted({int(d) for d in (s.get("days") or [])
                       if isinstance(d, int) and 0 <= d <= 6})
        if not days or days == [0, 1, 2, 3, 4, 5, 6]:
            day_txt = self.tr("day_daily")
        elif days == [0, 1, 2, 3, 4]:
            day_txt = self.tr("day_weekdays")
        elif days == [5, 6]:
            day_txt = self.tr("day_weekend")
        else:
            day_txt = ",".join(self.tr("day_short_%d" % d) for d in days)
        text = str(s.get("text") or "")
        if short and len(text) > 16:
            text = text[:15] + "…"
        return "%s %s  %s" % (tm, day_txt, text)

    def _set_schedule_enabled(self, sid, enabled):
        for s in self.schedules:
            if s.get("id") == sid:
                s["enabled"] = bool(enabled)
                break
        self._save_settings()
        self._reschedule_schedules()
        self._build_menu()

    def _add_schedule(self, tm, text, days):
        sid = self._new_item_id(self.schedules)
        self.schedules.append({
            "id": sid, "time": tm, "days": sorted({int(d) for d in days}),
            "text": str(text)[:120], "enabled": True})
        self._save_settings()
        self._reschedule_schedules()
        self._build_menu()
        self.say(self.tr("schedule_added", n=tm, text=str(text)[:40]),
                 auto_hide_ms=4000)

    def _remove_schedule(self, sid):
        self.schedules = [s for s in self.schedules if s.get("id") != sid]
        self._save_settings()
        self._reschedule_schedules()
        self._build_menu()
        self.say(self.tr("schedule_removed"), auto_hide_ms=3000)

    def _clear_schedules(self):
        self.schedules = []
        self._save_settings()
        self._reschedule_schedules()
        self._build_menu()
        self.say(self.tr("schedule_cleared"), auto_hide_ms=3000)

    def _prompt_text(self, title, label, initial, on_ok, accent=None,
                     on_cancel=None):
        return BubbleInput(
            self.root, title, label=label, value=initial,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=on_ok, on_cancel=on_cancel,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            accent=accent)

    def _prompt_schedule_add(self, days):
        days = list(days)

        def ask_text(tm):
            tm = str(tm).strip()
            if not re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", tm):
                self.say(self.tr("schedule_bad_time"), auto_hide_ms=4000)
                return
            hh, mm = tm.split(":")
            tm = "%02d:%02d" % (int(hh), int(mm))

            def save_text(text):
                text = str(text).strip()
                if not text:
                    return
                if len(self.schedules) >= 20:
                    self.say(self.tr("schedule_full"), auto_hide_ms=4000)
                    return
                self._add_schedule(tm, text, days)
            self._track_bubble(self._prompt_text(
                self.tr("schedule_ask_text"), self.tr("schedule_label"), "",
                save_text))

        self._track_bubble(self._prompt_text(
            self.tr("schedule_ask_time"), self.tr("schedule_time_label"),
            "10:00", ask_text))

    # ---------- 待办清单 ----------
    def _new_item_id(self, items):
        try:
            return max([int(i.get("id", 0)) for i in items] + [0]) + 1
        except Exception:
            return int(time.time() * 1000) % 1000000000 + 1

    def _prompt_todo_add(self):
        def save(text):
            text = str(text).strip()
            if not text:
                return
            if len(self.todos) >= 50:
                self.say(self.tr("todo_full"), auto_hide_ms=4000)
                return
            self._add_todo(text)
        self._track_bubble(self._prompt_text(
            self.tr("todo_add_title"), self.tr("todo_label"), "", save))

    def _add_todo(self, text):
        self.todos.append({
            "id": self._new_item_id(self.todos),
            "text": str(text)[:120], "done": False,
            "created": time.strftime("%Y-%m-%d %H:%M")})
        self._save_settings()
        self._build_menu()
        self.say(self.tr("todo_added", text=str(text)[:40]), auto_hide_ms=3000)

    def _complete_todo(self, tid):
        for t in self.todos:
            if t.get("id") == tid and not t.get("done"):
                t["done"] = True
                self._save_settings()
                self._build_menu()
                if not self._dnd_active:
                    self._alert("happy")
                self.say(self.tr("todo_done", text=str(t.get("text", ""))[:40]),
                         auto_hide_ms=5000)
                return

    def _reopen_todo(self, tid):
        for t in self.todos:
            if t.get("id") == tid and t.get("done"):
                t["done"] = False
                self._save_settings()
                self._build_menu()
                self.say(self.tr("todo_reopened",
                                 text=str(t.get("text", ""))[:40]),
                         auto_hide_ms=3000)
                return

    def _clear_done_todos(self):
        self.todos = [t for t in self.todos if not t.get("done")]
        self._save_settings()
        self._build_menu()
        self.say(self.tr("todo_cleared_done"), auto_hide_ms=3000)

    def _clear_todos(self):
        self.todos = []
        self._save_settings()
        self._build_menu()
        self.say(self.tr("todo_cleared"), auto_hide_ms=3000)

    def _show_todos(self):
        open_items = [t for t in self.todos if not t.get("done")]
        done = len(self.todos) - len(open_items)
        if not self.todos:
            self.say(self.tr("todo_empty"), auto_hide_ms=4000)
            return
        lines = []
        for t in open_items[:8]:
            text = str(t.get("text", ""))
            if len(text) > 44:
                text = text[:43] + "…"
            lines.append("☐ " + text)
        if len(open_items) > 8:
            lines.append(self.tr("todo_more", n=len(open_items) - 8))
        if not lines:
            lines.append(self.tr("todo_all_done"))
        if done:
            lines.append(self.tr("todo_done_count", n=done))
        self.say("\n".join(lines), title=self.tr("todo_title"),
                 auto_hide_ms=15000)

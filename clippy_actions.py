# -*- coding: utf-8 -*-
"""自定义动作热键：动作白名单执行 + 气泡式配置 + 目标校验。

与动画热键共用 Win32 全局热键线程（主程序注册），本模块负责动作语义与 UI。
安全：只执行用户显式配置的本地路径/URL；脚本仅允许 .bat/.cmd/.ps1 并提示。
"""
import ctypes
import logging
import os
import re
import subprocess
import webbrowser

from clippy_bubble import BubbleActionHotkeys, _hotkey_conflict

logger = logging.getLogger("clippy_pet")

ACTION_HOTKEY_ACTIONS = ("pomo_toggle", "mute_toggle", "dnd_toggle",
                         "screenshot", "lock_screen", "open_url",
                         "open_app", "run_script")
ACTION_TARGET_ACTIONS = ("open_url", "open_app", "run_script")
ACTION_SCRIPT_EXTS = (".bat", ".cmd", ".ps1")
ACTION_LABEL_KEYS = {
    "pomo_toggle": "acthot_pomo",
    "mute_toggle": "acthot_mute",
    "dnd_toggle": "acthot_dnd",
    "screenshot": "acthot_screenshot",
    "lock_screen": "acthot_lock",
    "open_url": "acthot_url",
    "open_app": "acthot_app",
    "run_script": "acthot_script",
}


def validate_action_target(action, target):
    """校验动作目标；返回 (ok, error_key 或空串)。"""
    t = str(target or "").strip()
    if action == "open_url":
        if len(t) <= 500 and re.match(r"^https?://[^\s]+$", t):
            return True, ""
        return False, "acthot_target_bad"
    if action == "open_app":
        if len(t) <= 500 and os.path.exists(t):
            return True, ""
        return False, "acthot_target_bad"
    if action == "run_script":
        ext = os.path.splitext(t)[1].lower()
        if ext not in ACTION_SCRIPT_EXTS:
            return False, "acthot_script_bad_ext"
        if len(t) <= 500 and os.path.isfile(t):
            return True, ""
        return False, "acthot_target_bad"
    return False, "acthot_target_bad"


def script_command(target):
    """按扩展名返回启动参数列表（不经过 shell 字符串拼接）。"""
    ext = os.path.splitext(target)[1].lower()
    if ext == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", target]
    return ["cmd", "/c", target]


class ActionHotkeyMixin:
    """动作热键配置/执行（依赖 ClippyPet 的 root/tr/say/保存/菜单重建）。"""

    def _action_label(self, action):
        return self.tr(ACTION_LABEL_KEYS.get(action, "acthot_" + action))

    def _target_prompt_title(self, action):
        return self.tr({
            "open_url": "acthot_target_title_url",
            "open_app": "acthot_target_title_app",
            "run_script": "acthot_target_title_script",
        }.get(action, "menu_action_hotkeys"))

    def _action_target_prompt(self, action):
        label_key = {
            "open_url": "acthot_url_label",
            "open_app": "acthot_app_label",
            "run_script": "acthot_script_label",
        }.get(action, "acthot_url_label")
        current = str((getattr(self, "action_targets", {}) or {})
                      .get(action, ""))

        def on_ok(value):
            self._set_action_target(action, value)

        dlg = self._prompt_text(
            self._target_prompt_title(action), self.tr(label_key), current,
            on_ok)
        self._track_bubble(dlg)

    def _set_action_target(self, action, value, quiet=False):
        value = str(value or "").strip()
        ok, err_key = validate_action_target(action, value)
        if not ok:
            if not quiet:
                self.say(self.tr("acthot_target_bad", err=self.tr(err_key)),
                         auto_hide_ms=5000)
            return False
        targets = dict(getattr(self, "action_targets", {}) or {})
        targets[action] = value
        self.action_targets = targets
        self._save_settings()
        self._build_menu()
        if not quiet:
            self.say(self.tr("acthot_target_set",
                             n=self._action_label(action),
                             v=os.path.basename(value) if action != "open_url"
                             else value), auto_hide_ms=4000)
            if action == "run_script":
                self.say(self.tr("acthot_target_warn"), auto_hide_ms=7000)
        return True

    def _toggle_action_hotkeys(self):
        var = getattr(self, "action_hotkey_var", None)
        self.action_hotkey_on = bool(var.get()) if var is not None \
            else not getattr(self, "action_hotkey_on", False)
        try:
            self._start_hotkeys()
        except Exception:
            logger.exception("action hotkey start failed")
        self._save_settings()
        if self.action_hotkey_on:
            if not getattr(self, "action_hotkey_map", None):
                self.say(self.tr("acthot_empty"), auto_hide_ms=5000)
            else:
                self.say(self.tr("acthot_on_msg"), auto_hide_ms=3000)
        else:
            self.say(self.tr("acthot_off_msg"), auto_hide_ms=3000)

    def _action_hotkey_settings(self, from_menu=False, status="",
                                status_error=True):
        """动作热键设置气泡：8 个动作 + 目标动作的当前目标与「目标…」按钮。"""
        holder = {"dlg": None, "status": status,
                  "status_error": status_error}

        def apply_hotkeys():
            self._save_settings()
            if getattr(self, "action_hotkey_on", False):
                self._start_hotkeys()

        def on_change(action, mods, key):
            other = _hotkey_conflict(self.action_hotkey_map, action, mods, key)
            if other:
                msg = self.tr("hotkey_conflict",
                              n=self._action_label(other))
                dlg = holder["dlg"]
                if dlg is not None:
                    dlg._set_status(msg)
                else:
                    self.say(msg, auto_hide_ms=4000)
                return False
            if getattr(self, "hotkey_on", False):
                other2 = _hotkey_conflict(self.hotkey_map, action, mods, key)
                if other2:
                    msg = self.tr("hotkey_conflict",
                                  n=self.tr("act_" + other2))
                    dlg = holder["dlg"]
                    if dlg is not None:
                        dlg._set_status(msg)
                    return False
            self.action_hotkey_map[action] = {"mods": list(mods), "key": key}
            apply_hotkeys()
            return True

        def reset_defaults():
            # 原地清空：BubbleActionHotkeys 持有同一个映射对象
            self.action_hotkey_map.clear()
            apply_hotkeys()

        def on_target(action):
            if holder["dlg"] is not None:
                holder["dlg"].hide()
            current = str((getattr(self, "action_targets", {}) or {})
                          .get(action, ""))
            label_key = {
                "open_url": "acthot_url_label",
                "open_app": "acthot_app_label",
                "run_script": "acthot_script_label",
            }.get(action, "acthot_url_label")

            def submit(value):
                value = str(value or "").strip()
                ok, err_key = validate_action_target(action, value)
                if not ok:
                    holder["status"] = self.tr("acthot_target_bad",
                                               err=self.tr(err_key))
                    holder["status_error"] = True
                else:
                    self._set_action_target(action, value, quiet=True)
                    if action == "run_script":
                        holder["status"] = self.tr("acthot_target_warn")
                        holder["status_error"] = True
                    else:
                        holder["status"] = self.tr(
                            "acthot_target_set",
                            n=self._action_label(action),
                            v=os.path.basename(value)
                            if action != "open_url" else value)
                        holder["status_error"] = False
                self.root.after(
                    120, lambda: self._action_hotkey_settings(
                        status=holder["status"],
                        status_error=holder["status_error"]))

            def cancelled():
                self.root.after(80, self._action_hotkey_settings)

            self._track_bubble(self._prompt_text(
                self._target_prompt_title(action), self.tr(label_key),
                current, submit, on_cancel=cancelled))

        def on_close():
            if from_menu:
                self._return_to_settings()

        labels = {a: self._action_label(a)
                  for a in ACTION_HOTKEY_ACTIONS}
        texts = {
            "title": self.tr("acthot_title"),
            "clear": self.tr("acthot_clear_hotkeys"),
            "close": self.tr("hotkey_btn_close"),
            "edit": self.tr("hotkey_btn_edit"),
            "target_btn": self.tr("acthot_btn_target"),
            "target_prefix": self.tr("acthot_target_prefix"),
            "target_unset": self.tr("acthot_target_unset"),
            "hint": self.tr("acthot_hint"),
            "press": self.tr("hotkey_press"),
            "need_mod": self.tr("hotkey_need_mod"),
            "unset": self.tr("hotkey_unset"),
            "cleared": self.tr("acthot_hotkeys_cleared"),
        }
        try:
            dlg = BubbleActionHotkeys(
                self.root, texts["title"], list(ACTION_HOTKEY_ACTIONS),
                labels, self.action_hotkey_map,
                dict(getattr(self, "action_targets", {}) or {}),
                list(ACTION_TARGET_ACTIONS),
                (self.root.winfo_rootx(), self.root.winfo_rooty()),
                texts, on_change, on_close, on_target=on_target,
                on_clear=reset_defaults,
                hide_cb=self._clear_bubble)
        except Exception:
            logger.exception("action hotkey bubble failed")
            return
        holder["dlg"] = dlg
        self._track_bubble(dlg, from_menu)
        if holder.get("status"):
            dlg._set_status(holder["status"],
                            error=holder.get("status_error", True))

    # ---------- 动作执行 ----------
    def _run_action_hotkey(self, action):
        if self._quitting or action not in ACTION_HOTKEY_ACTIONS:
            return
        try:
            if action == "pomo_toggle":
                if getattr(self, "pomo_running", False):
                    self.stop_pomodoro()
                else:
                    self.start_pomodoro()
            elif action == "mute_toggle":
                self._toggle_sound_quiet()
            elif action == "dnd_toggle":
                self._set_dnd_from_action(not self.dnd_on)
            elif action == "screenshot":
                self._take_screenshot()
            elif action == "lock_screen":
                self._lock_screen()
            elif action == "open_url":
                target = str((self.action_targets or {}).get("open_url", ""))
                if not target:
                    self._action_missing_target(action)
                    return
                if not re.match(r"^https?://[^\s]+$", target):
                    self.say(self.tr("acthot_target_bad", err="URL"),
                             auto_hide_ms=5000)
                    return
                webbrowser.open(target)
                self.say(self.tr("acthot_done_url"), auto_hide_ms=2500)
            elif action == "open_app":
                target = str((self.action_targets or {}).get("open_app", ""))
                if not target:
                    self._action_missing_target(action)
                    return
                if not os.path.exists(target):
                    self.say(self.tr("acthot_target_bad",
                                     err=os.path.basename(target)),
                             auto_hide_ms=5000)
                    return
                os.startfile(target)       # noqa: S606 - user configured path
                self.say(self.tr("acthot_done_app",
                                 v=os.path.basename(target)),
                         auto_hide_ms=2500)
            elif action == "run_script":
                target = str((self.action_targets or {}).get("run_script", ""))
                if not target:
                    self._action_missing_target(action)
                    return
                ok, err_key = validate_action_target(action, target)
                if not ok:
                    self.say(self.tr("acthot_target_bad",
                                     err=self.tr(err_key)),
                             auto_hide_ms=5000)
                    return
                subprocess.Popen(
                    script_command(target),
                    cwd=os.path.dirname(os.path.abspath(target)) or None,
                    close_fds=True)
                self.say(self.tr("acthot_done_script",
                                 v=os.path.basename(target)),
                         auto_hide_ms=3000)
        except Exception as e:
            logger.exception("action hotkey failed: %s", action)
            self.say(self.tr("acthot_run_fail", err=str(e)[:60]),
                     auto_hide_ms=6000)

    def _action_missing_target(self, action):
        self.say(self.tr("acthot_no_target", n=self._action_label(action)),
                 auto_hide_ms=5000)

    def _toggle_sound_quiet(self):
        self.sound_on = not getattr(self, "sound_on", True)
        var = getattr(self, "sound_var", None)
        if var is not None:
            var.set(self.sound_on)
        self._save_settings()
        self.say(self.tr("sound_on_msg" if self.sound_on
                         else "sound_off_msg"), auto_hide_ms=2500)

    def _set_dnd_from_action(self, enable):
        self.dnd_on = bool(enable)
        var = getattr(self, "dnd_var", None)
        if var is not None:
            var.set(self.dnd_on)
        if self.dnd_on:
            self._check_fullscreen()
        else:
            self._dnd_restore()
        self._save_settings()
        self.say(self.tr("acthot_dnd_on" if self.dnd_on
                         else "acthot_dnd_off"), auto_hide_ms=2500)

    def _take_screenshot(self):
        """发送 Win+PrintScreen（系统截图键；Win10 自动保存到图片\\截图）。"""
        user32 = ctypes.windll.user32
        vk_lwin, vk_snapshot = 0x5B, 0x2C
        keyup = 0x0002
        user32.keybd_event(vk_lwin, 0, 0, 0)
        user32.keybd_event(vk_snapshot, 0, 0, 0)
        user32.keybd_event(vk_snapshot, 0, keyup, 0)
        user32.keybd_event(vk_lwin, 0, keyup, 0)
        self.say(self.tr("acthot_shot_done"), auto_hide_ms=2500)

    def _lock_screen(self):
        self.say(self.tr("acthot_lock_sent"), auto_hide_ms=1500)
        ctypes.windll.user32.LockWorkStation()

# -*- coding: utf-8 -*-
"""设置中心（Cliproxy 风格气泡菜单）与二级设置入口分发。

从主程序拆出；不直接依赖主程序，所需方法由 ClippyPet 混入提供。
"""
import logging

from clippy_bubble import BubbleMenu

logger = logging.getLogger("clippy_pet")

_ACCENT = (37, 116, 214)   # 与 OTA_ACCENT 一致的标题蓝


class SettingsHubMixin:
    """设置中心气泡菜单：按分类列出设置入口，点击后弹出对应对话框。"""

    def _settings_hub(self):
        """设置选单：气泡菜单贴在宠物旁；点击选项后菜单收起并打开对应设置。"""
        if (self._dnd_active or self._quitting
                or getattr(self, "_tray_hidden", False)):
            return
        if self.bubble is not None:
            self._say_swapping = True
            try:
                self.bubble.hide()
            except Exception:
                pass
            finally:
                self._say_swapping = False
            self.bubble = None
        health = self._health_mode_active()
        sections = [
            (self.tr("menu_health"), [
                (self.tr("health_disable" if health else "health_enable"),
                 "health_mode"),
                (self.tr("menu_eye"), "eye_toggle"),
            ]),
            (self.tr("menu_reminders"), [
                (self.tr("menu_water_settings"), "water"),
                (self.tr("menu_ex_settings"), "exercise"),
                (self.tr("menu_snooze"), "snooze"),
                (self.tr("menu_quiet"), "quiet"),
                (self.tr("menu_quiet2"), "quiet2"),
            ]),
            (self.tr("menu_pomodoro"), [
                (self.tr("menu_pomo_settings"), "pomo"),
            ]),
            (self.tr("menu_window"), [
                (self.tr("settings_hotkeys"), "hotkeys"),
                (self.tr("menu_action_hotkey_cfg"), "action_hotkeys"),
                (self.tr("menu_mirror"), "mirror"),
                (self.tr("menu_check_update"), "update"),
                (self.tr("menu_reset_pos"), "resetpos"),
                (self.tr("menu_export_diag"), "diag"),
            ]),
        ]
        try:
            menu = BubbleMenu(
                self.root, self.tr("settings_hub_title"), sections,
                on_action=self._on_settings_menu, hide_cb=self._clear_bubble,
                anchor=(self.root.winfo_rootx(), self.root.winfo_rooty()),
                close_label=self.tr("settings_hub_close"),
                accent=_ACCENT)
        except Exception:
            logger.exception("settings bubble menu failed")
            return
        self._bubble_prio = 30
        self.bubble = menu

    def _return_to_settings(self):
        """二级设置对话框取消/关闭后回到一级设置气泡菜单。"""
        if (not self._quitting and not self._dnd_active
                and not getattr(self, "_tray_hidden", False)):
            self._settings_hub()

    def _toggle_eye_from_hub(self):
        """设置中心里的护眼开关：同步菜单变量后复用统一开关逻辑。"""
        var = getattr(self, "eye_var", None)
        if var is not None:
            try:
                var.set(not bool(getattr(self, "eye_enabled", False)))
            except Exception:
                pass
        self._toggle_eye()

    def _on_settings_menu(self, key):
        actions = {
            "health_mode": self._toggle_health_mode,
            "eye_toggle": self._toggle_eye_from_hub,
            "water": lambda: self._water_settings(from_menu=True),
            "exercise": lambda: self._exercise_settings(from_menu=True),
            "snooze": lambda: self._snooze_settings(from_menu=True),
            "quiet": lambda: self._quiet_settings(from_menu=True),
            "quiet2": lambda: self._quiet2_settings(from_menu=True),
            "pomo": lambda: self._pomo_settings(from_menu=True),
            "hotkeys": lambda: self._hotkey_settings(from_menu=True),
            "action_hotkeys": lambda: self._action_hotkey_settings(
                from_menu=True),
            "mirror": lambda: self._mirror_settings(from_menu=True),
            "update": lambda: self._check_updates(manual=True),
            "resetpos": self._reset_position,
            "diag": self._export_diagnostics,
        }
        fn = actions.get(key)
        if fn is not None:
            fn()

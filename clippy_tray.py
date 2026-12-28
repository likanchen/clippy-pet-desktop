# -*- coding: utf-8 -*-
"""系统托盘（pystray）：图标/角标、菜单刷新、显隐/穿透与托盘动作泵。

从主程序拆出；通过 `configure()` 注入数据目录、诊断函数与启动计时基准，
菜单模型复用 `clippy_menu`（托盘菜单与右键菜单同源）。
"""
import logging
import queue
import sys
import threading
import time
import tkinter as tk

from PIL import ImageDraw

import clippy_menu as _menu
from clippy_win import set_clickthrough

logger = logging.getLogger("clippy_pet")

_DATA_DIR = None
_DIAG = lambda msg: None  # noqa: E731
_PROCESS_T0 = time.perf_counter()


def configure(data_dir=None, diag=None, process_t0=None):
    """由主程序注入数据目录/诊断日志/进程起始时间（避免循环导入）。"""
    global _DATA_DIR, _DIAG, _PROCESS_T0
    if data_dir is not None:
        _DATA_DIR = data_dir
    if diag is not None:
        _DIAG = diag
    if process_t0 is not None:
        _PROCESS_T0 = process_t0


def _tray_icon_image(size=64):
    """托盘图标：裁掉 clippy.ico 四周的透明留白再放大，让角色占满图标，
    系统托盘里明显更大更清晰；返回 RGBA PIL Image。"""
    import os
    from PIL import Image as _Image
    im = None
    try:
        with _Image.open(os.path.join(_DATA_DIR or "", "clippy.ico")) as ico:
            try:
                im = ico.ico.getimage((64, 64)).convert("RGBA")
            except Exception:
                im = ico.convert("RGBA").resize((64, 64), _Image.LANCZOS)
    except Exception:
        pass
    if im is None:
        return _Image.new("RGBA", (size, size), (37, 116, 214, 255))
    bbox = im.getchannel("A").getbbox()
    if bbox:
        pad = 1
        bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad))
        im = im.crop(bbox)
    # 居中补成正方形，避免拉伸变形
    side = max(im.size)
    square = _Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.alpha_composite(im, ((side - im.width) // 2,
                                (side - im.height) // 2))
    return square.resize((size, size), _Image.LANCZOS)


def _tray_icon_with_badge(image, show=True):
    """在托盘图标右下角叠加红色角标（OTA 更新可用）。"""
    if not show:
        return image
    im = image.convert("RGBA").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    r = max(6, w // 5)
    d.ellipse([w - 2 * r - 1, h - 2 * r - 1, w - 1, h - 1],
              fill=(220, 32, 48, 255), outline=(255, 255, 255, 255), width=2)
    return im


class TrayMixin:
    """托盘图标、菜单刷新与显隐/穿透控制（由 ClippyPet 混入）。"""

    def _tray_init(self):
        if sys.platform != "win32":
            return
        try:
            import pystray
            from PIL import Image
        except Exception:
            logger.exception("tray unavailable")
            return
        try:
            image = _tray_icon_image(64)
        except Exception:
            logger.exception("tray icon image failed")
            image = Image.new("RGBA", (64, 64), (37, 116, 214, 255))

        def post(action):
            self._tray_q.put(action)

        self._sync_menu_vars()
        menu = _menu.build_tray_menu(self, post, pystray=pystray)
        try:
            self._tray = pystray.Icon("ClippyPet", image, "Clippy Pet", menu)
            # 用 daemon 线程跑 pystray 的消息循环：run_detached() 内部线程不是
            # daemon，测试/异常在 quit 前中断时会令整个进程无法退出（CI 曾挂住）。
            self._tray._start_setup(None)
            threading.Thread(target=self._tray._run, daemon=True).start()
            self._tray_menu_sig = self._tray_menu_signature()
            _DIAG("TRAY started ms=%.1f" % (
                (time.perf_counter() - _PROCESS_T0) * 1000))
            self._update_tray_status()
        except Exception:
            logger.exception("tray start failed")
            self._tray = None

    def _tray_menu_signature(self):
        """托盘菜单依赖的状态签名：仅这些值/菜单结构变化时才重建托盘菜单。"""
        attrs = (
            "water_enabled", "water_interval", "exercise_enabled",
            "exercise_interval", "eye_enabled", "eye_interval",
            "quiet_enabled", "quiet2_enabled", "pin_on", "dnd_on",
            "autostart_on", "hotkey_on", "action_hotkey_on", "sound_on",
            "sound_choice", "sound_volume", "auto_check_update",
            "update_check_hours", "zoom", "skin", "bubble_theme",
            "_clickthrough_on", "_tray_hidden", "lang",
        )
        return (getattr(self, "_menu_rev", 0),) + tuple(
            getattr(self, a, None) for a in attrs)

    def _refresh_tray_menu(self):
        """按状态签名刷新托盘菜单（签名未变时跳过，避免无谓重建/打断菜单）。"""
        tray = getattr(self, "_tray", None)
        if tray is None or getattr(self, "_quitting", False):
            return
        if not hasattr(tray, "update_menu"):
            return
        sig = self._tray_menu_signature()
        if sig == getattr(self, "_tray_menu_sig", None):
            return
        try:
            sync = getattr(self, "_sync_menu_vars", None)
            if callable(sync):
                sync()
            # 重建纯数据菜单快照（不在托盘线程访问 Tk）；setter 内部会 update_menu
            t0 = time.perf_counter()
            tray.menu = _menu.build_tray_menu(self, self._tray_q.put)
            self._tray_menu_sig = sig
            _DIAG("TRAY-MENU ms=%.1f items=%d" % (
                (time.perf_counter() - t0) * 1000,
                _menu.count_items(getattr(self, "_menu_spec", []) or [])))
        except Exception:
            logger.exception("tray menu refresh failed")

    def _set_tray_badge(self, show):
        """切换托盘图标的「更新可用」红点角标。"""
        self._tray_badge = bool(show)
        tray = getattr(self, "_tray", None)
        if tray is None:
            return
        try:
            base = _tray_icon_image(64)
            tray.icon = _tray_icon_with_badge(base, self._tray_badge)
        except Exception:
            logger.exception("tray badge update failed")

    def _tray_status_text(self):
        """托盘图标悬停提示：反映免打扰 / 暂停提醒 / 穿透 / 隐藏状态。"""
        if getattr(self, "_dnd_active", False):
            return self.tr("tray_status_dnd")
        until = getattr(self, "_reminders_paused_until", 0.0) or 0.0
        if until > time.time():
            return self.tr("tray_status_paused")
        if getattr(self, "_clickthrough_on", False):
            return self.tr("tray_status_clickthrough")
        if getattr(self, "_tray_hidden", False):
            return self.tr("tray_status_hidden")
        return "Clippy Pet"

    def _update_tray_status(self):
        tray = getattr(self, "_tray", None)
        if tray is None:
            return
        title = self._tray_status_text()
        if title == getattr(self, "_tray_title", None):
            return
        self._tray_title = title
        try:
            tray.title = title
        except queue.Empty:
            pass
        except Exception:
            logger.exception("tray pump failed")

    def _toggle_clickthrough(self):
        """切换点击穿透：开启后鼠标事件直接传给下层窗口，宠物不再可拖动。"""
        self._set_clickthrough(self.clickthrough_var.get())

    def _set_clickthrough(self, on):
        """统一的穿透开关（右键菜单与托盘共用）。"""
        desired = bool(on)
        # 托盘是关闭穿透的唯一兜底入口；托盘不可用时拒绝开启，避免卡死
        if desired and getattr(self, "_tray", "missing") is None:
            if hasattr(self, "clickthrough_var"):
                self.clickthrough_var.set(self._clickthrough_on)
            self.say(self.tr("clickthrough_no_tray"), auto_hide_ms=6000)
            return
        try:
            hwnd = int(self.root.wm_frame(), 0)
        except Exception:
            hwnd = 0
        ok = set_clickthrough(hwnd, desired) if hwnd else False
        if not ok:
            # 切换失败：保留原状态，把勾选状态同步回真实值并提示
            if hasattr(self, "clickthrough_var"):
                self.clickthrough_var.set(self._clickthrough_on)
            self.say(self.tr("clickthrough_fail"), auto_hide_ms=4000)
            return
        self._clickthrough_on = desired
        if hasattr(self, "clickthrough_var"):
            self.clickthrough_var.set(desired)
        refresh = getattr(self, "_refresh_tray_menu", None)
        if callable(refresh):
            refresh()
        if desired:
            # 开启后宠物不再接收点击，明确告知用户可在托盘关闭
            self.say(self.tr("clickthrough_hint"), auto_hide_ms=6000)
        else:
            self.say(self.tr("clickthrough_off_msg"), auto_hide_ms=3000)

    def _tray_pump(self):
        if self._quitting:
            return
        handled = False
        try:
            while True:
                action = self._tray_q.get_nowait()
                handled = True
                if action == "toggle":
                    self._tray_toggle_pet()
                elif action == "toggle_clickthrough":
                    self._set_clickthrough(
                        not getattr(self, "_clickthrough_on", False))
                elif action == "quit":
                    self.quit()
                elif (isinstance(action, tuple) and len(action) == 2
                      and action[0] == "menu"):
                    node = action[1]
                    if (getattr(self, "_tray_hidden", False)
                            and node.needs_visible
                            and node.key != "menu_exit"):
                        # 纯状态开关保持隐藏；需要 UI/动画的动作先显示宠物
                        self._tray_toggle_pet()
                    try:
                        _menu.invoke_node(node)
                    except Exception:
                        logger.exception("tray menu action failed")
                elif callable(action):
                    action()
        except Exception:
            pass
        if handled and not getattr(self, "_quitting", False):
            refresh = getattr(self, "_refresh_tray_menu", None)
            if callable(refresh):
                refresh()

    def _tray_toggle_pet(self):
        try:
            if getattr(self, "_tray_hidden", False):
                self._tray_hidden = False
                if not getattr(self, "_dnd_active", False):
                    self.root.deiconify()
                    if self.pin_on:
                        self.root.wm_attributes("-topmost", True)
                    self.root.after(150, self._drain_bubbles)
                    self.root.after(200, self._flush_pending_ota)
                    self.root.after(60, self._resume_after_unhide)
            else:
                self._tray_hidden = True
                if self.bubble is not None:
                    try:
                        self.bubble.hide()
                    except Exception:
                        pass
                    self.bubble = None
                self.root.withdraw()
        except tk.TclError:
            pass
        refresh = getattr(self, "_refresh_tray_menu", None)
        if callable(refresh):
            refresh()

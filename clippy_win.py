# -*- coding: utf-8 -*-
"""Windows 平台辅助：DPI 感知 / 虚拟桌面 / PyInstaller 子进程环境清理 / _MEI 目录名解析。"""
import logging
import os
import sys

logger = logging.getLogger("clippy_pet")


def _set_dpi_awareness():
    """Per-monitor DPI awareness（Win10 1703+），逐级降级；解决缩放屏发虚。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            if ctypes.windll.user32.SetProcessDpiAwarenessContext(
                    ctypes.c_void_p(-4)):
                return
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        logger.exception("DPI awareness setup failed")


def _virtual_screen():
    """多屏虚拟桌面矩形 (x0, y0, w, h)；取不到时退回主屏。"""
    try:
        import ctypes
        u = ctypes.windll.user32
        x, y = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
        w, h = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
        if w > 0 and h > 0:
            return x, y, w, h
    except Exception:
        pass
    return 0, 0, 1920, 1080


def _get_window_dpi(hwnd):
    """返回窗口当前所在显示器的 DPI（Windows 10 1607+）；取不到返回 0。"""
    try:
        import ctypes
        if sys.platform != "win32" or not hwnd:
            return 0
        return int(ctypes.windll.user32.GetDpiForWindow(hwnd))
    except Exception:
        return 0


_PYI_CHILD_ENV_VARS = ("_PYI_APPLICATION_HOME_DIR",
                       "_PYI_PARENT_PROCESS_LEVEL",
                       "_PYI_ARCHIVE_FILE", "_PYI_SPLASH_IPC",
                       "_MEIPASS", "_MEIPASS2")


def _clean_child_env(env=None):
    """去掉 PyInstaller onefile 注入的子进程环境变量，返回新字典。
    否则 OTA helper 启动的新 exe 会被 bootloader 当成旧实例的子进程，
    不解包新 _MEI 而直接加载已被清理的旧 _MEI → Failed to load Python DLL。"""
    out = dict(os.environ if env is None else env)
    for key in _PYI_CHILD_ENV_VARS:
        out.pop(key, None)
    return out


def _mei_pid_candidates(basename):
    """从 _MEI 目录名提取可能的 PID。PyInstaller 6 命名为
    `_MEI<父进程PID><级别数字>`（例如 PID 23176 → _MEI231762），
    老版本为 `_MEI<pid>`；两种都返回。"""
    digits = "".join(ch for ch in str(basename)[4:] if ch.isdigit())
    if not digits:
        return []
    out = [int(digits)]
    if len(digits) > 1:
        out.append(int(digits[:-1]))
    return out



def set_clickthrough(hwnd, enabled):
    """切换窗口点击穿透（WS_EX_TRANSPARENT | WS_EX_LAYERED）。
    返回是否成功；非 Windows 或失败返回 False。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int,
                                        ctypes.c_ssize_t]
        style = u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if enabled:
            new = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new = style & ~WS_EX_TRANSPARENT
        result = u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)
        if result == 0:
            return False
        # 通知系统样式已变更，否则某些情况下不立即生效
        u.SetWindowPos.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_uint]
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0020)
        return True
    except Exception:
        logger.exception("clickthrough toggle failed")
        return False

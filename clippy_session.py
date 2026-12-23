# -*- coding: utf-8 -*-
"""Windows 会话锁屏/电源挂起监听（独立线程 + message-only 窗口）。

主线程只读队列，事件映射函数纯逻辑可单测；监听失败静默降级（不影响主程序）。
"""
import ctypes
import logging
import sys
import threading
from ctypes import wintypes

logger = logging.getLogger("clippy_pet")

WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1

WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
PBT_APMSUSPEND = 0x4
PBT_APMRESUMESUSPEND = 0x7
PBT_APMRESUMEAUTOMATIC = 0x12

HWND_MESSAGE = -3


def session_event_from_message(msg, wparam, lparam=0):
    """把窗口消息映射为 'lock'/'unlock'/'suspend'/'resume'；无关消息返回 ''。"""
    if msg == WM_WTSSESSION_CHANGE:
        if wparam == WTS_SESSION_LOCK:
            return "lock"
        if wparam == WTS_SESSION_UNLOCK:
            return "unlock"
    elif msg == WM_POWERBROADCAST:
        if wparam == PBT_APMSUSPEND:
            return "suspend"
        if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
            return "resume"
    return ""


class SessionListener:
    """创建隐藏窗口接收 WM_WTSSESSION_CHANGE / WM_POWERBROADCAST。

    事件以字符串放入 events 队列；start() 等待窗口就绪（最多 2s），失败返回 False。
    """

    def __init__(self, events):
        self.events = events
        self.hwnd = 0
        self.thread = None
        self._ready = threading.Event()
        self._wndproc = None

    def start(self, wait_s=2.0):
        if sys.platform != "win32":
            return False
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name="clippy-session")
        self.thread.start()
        self._ready.wait(wait_s)
        return bool(self.hwnd)

    def stop(self):
        hwnd = self.hwnd
        if hwnd and sys.platform == "win32":
            try:
                ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass

    def _run(self):
        try:
            self._run_window()
        except Exception:
            logger.exception("session listener failed")
        finally:
            self.hwnd = 0
            self._ready.set()

    def _run_window(self):
        user32 = ctypes.windll.user32
        wtsapi32 = ctypes.windll.wtsapi32
        kernel32 = ctypes.windll.kernel32
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM]
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID]
        user32.RegisterClassExW.restype = wintypes.ATOM
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                        wintypes.WPARAM, wintypes.LPARAM]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),
                                       wintypes.HWND, wintypes.UINT,
                                       wintypes.UINT]
        wndproc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
                ("lpfnWndProc", wndproc_type),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        cls_name = "ClippyPetSessionWindow"
        events = self.events

        def wndproc(hwnd, msg, wparam, lparam):
            try:
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                ev = session_event_from_message(msg, int(wparam), int(lparam))
                if ev:
                    events.put(ev)
            except Exception:
                pass
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = wndproc_type(wndproc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW.argtypes = [
            ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW(ctypes.byref(wc))   # 已注册失败可忽略
        hwnd = user32.CreateWindowExW(
            0, cls_name, "ClippyPetSession", 0, 0, 0, 0, 0,
            wintypes.HWND(HWND_MESSAGE), None, hinst, None)
        if not hwnd:
            self._ready.set()
            return
        self.hwnd = int(hwnd)
        try:
            wtsapi32.WTSRegisterSessionNotification.argtypes = [
                wintypes.HWND, wintypes.DWORD]
            wtsapi32.WTSRegisterSessionNotification(hwnd, 0)
        except Exception:
            pass
        try:
            user32.RegisterSuspendResumeNotification.argtypes = [
                wintypes.HWND, wintypes.DWORD]
            user32.RegisterSuspendResumeNotification(hwnd, 0)
        except Exception:
            pass
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        try:
            wtsapi32.WTSUnRegisterSessionNotification(hwnd)
        except Exception:
            pass

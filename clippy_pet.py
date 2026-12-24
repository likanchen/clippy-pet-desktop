# -*- coding: utf-8 -*-
"""
Clippy 桌面宠物 v0.2.6 —— 官方 Clippy 素材逐帧动画 + 换肤/提醒/番茄钟/快捷键
素材: smore-inc/clippy.js 官方 Clippy agent (map.png 精灵表 + agent.js 动画定义)
功能: 喝水提醒 / 锻炼提醒 / 番茄钟 / 交互动作 / 拖动 / 右键菜单 / 中英文切换。
运行: python clippy_pet.py    （依赖 Pillow：pip install Pillow）
"""
import collections
import json
import os
import hashlib
import random
import queue
import re
import shutil
import stat
import subprocess
import sys
import logging
from logging.handlers import RotatingFileHandler
import tempfile
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
import zipfile

from PIL import Image, ImageDraw, ImageFilter, ImageTk
import clippy_ota
import clippy_settings as _settings
import clippy_update_helper as _update_helper
import clippy_sound as _sound
import clippy_session as _session
import clippy_menu as _menu
from clippy_reminders import (ReminderMixin, _in_quiet_range,
                             _quiet_seconds_left, next_schedule_occurrence)
from clippy_actions import (ActionHotkeyMixin, ACTION_HOTKEY_ACTIONS,
                            ACTION_TARGET_ACTIONS, validate_action_target,
                            script_command)
from clippy_ota import (_parse_version, _is_newer, _short_err, _fetch_release_latest,
                        _pick_update_assets, _expected_sha256, _expected_digest,
                        _is_allowed_update_url, _sha256_of, _download_to,
                        _apply_mirror, _notes_excerpt, _release_notes_text,
                        _classify_update_error, _download_candidates,
                        _pick_onedir_asset)

from clippy_win import (_set_dpi_awareness, _virtual_screen,
                        _clean_child_env, _mei_pid_candidates,
                        set_clickthrough, _get_window_dpi)
import clippy_bubble as _bubble
from clippy_bubble import (
    SpeechBubble, TAIL_LEN, MAGENTA, _ScaledDraw, _tl, _punch_transparent,
    _wrap_text, UI_SCALE, _set_ui_scale, _menu_font, _load_font,
    _load_logic_font,
    _draw_button, render_bubble_png, render_speech_png, plan_tail_bubble,
    _pick_side,
    plan_bubble_placement, _menu_layout, render_menu_png, BubbleMenu,
    render_input_png, BubbleInput, render_hotkeys_png, BubbleHotkeys,
    _hotkey_layout, _FONT_CACHE, SettingsDialog,
    render_action_hotkeys_png, BubbleActionHotkeys, _action_hotkey_layout)

__all__ = [
    "SpeechBubble", "TAIL_LEN", "MAGENTA", "_ScaledDraw", "_tl",
    "_punch_transparent", "_wrap_text", "UI_SCALE", "_set_ui_scale",
    "_menu_font", "_load_font", "_load_logic_font", "_draw_button",
    "render_bubble_png",
    "render_speech_png", "plan_tail_bubble", "_pick_side",
    "plan_bubble_placement", "_menu_layout", "render_menu_png", "BubbleMenu",
    "render_input_png", "BubbleInput", "render_hotkeys_png", "BubbleHotkeys",
    "_hotkey_layout", "_FONT_CACHE", "SettingsDialog",
    "render_action_hotkeys_png", "BubbleActionHotkeys",
    "_action_hotkey_layout",
    "_parse_version", "_notes_excerpt", "urllib",
    "_in_quiet_range", "_quiet_seconds_left", "next_schedule_occurrence",
    "validate_action_target", "script_command",
    "ACTION_HOTKEY_ACTIONS", "ACTION_TARGET_ACTIONS",
]

# ---------------- 配置 ----------------
BASE = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, "frozen", False):
    # PyInstaller 打包后：exe 目录仅用于查找旧配置以便迁移，
    # 素材在 _MEIPASS（onefile）或 exe 旁 _internal（onedir），只读。
    APP_DIR = os.path.dirname(sys.executable)
    DATA_DIR = getattr(sys, "_MEIPASS",
                       os.path.join(APP_DIR, "_internal"))
else:
    APP_DIR = BASE
    DATA_DIR = BASE
CLIPPY_DIR = os.path.join(DATA_DIR, "assets", "clippy")
FRAMES_DIR = os.path.join(CLIPPY_DIR, "frames")
ANIM_JSON = os.path.join(CLIPPY_DIR, "animations.json")
ZOOM = 1.5                      # 精灵放大倍数（默认 150%）
ZOOM_STEPS = [1, 1.5, 2, 2.5, 3, 4]   # 可调大小档位（倍率）
WATER_INTERVAL_MIN = 45
EXERCISE_INTERVAL_MIN = 60
SNOOZE_MIN = 10
FIRST_DELAY_S = 5
POMO_WORK_MIN = 25
POMO_BREAK_MIN = 5

# 皮肤（clippyjs/clippy.js 官方 agents）
SKINS = [
    ("clippy", "Clippy"),
    ("merlin", "Merlin"),
    ("genie", "Genie"),
    ("bonzi", "Bonzi"),
    ("peedy", "Peedy"),
    ("rover", "Rover"),
    ("links", "Links"),
    ("rocky", "Rocky"),
    ("f1", "F1"),
    ("genius", "Genius"),
]

# 语义 -> 候选动画（皮肤缺省动画时依次回退，见 _load_assets）
SEM_ALT = {
    "blink":      ["IdleAtom", "Blink", "IdleBlink"],
    "water":      ["Alert", "GetAttention"],
    "exercise":   ["GetAttention", "GetAttentionMinor", "Alert"],
    "greet":      ["Greeting", "Greet", "Wave"],
    "wave":       ["Wave", "Pleased", "GestureLeft"],
    "pointdown":  ["GestureDown", "LookDown"],
    "write":      ["Writing", "Write", "WriteContinued"],
    "think":      ["Thinking", "Think", "Searching"],
    "nod":        ["GestureDown", "GestureUp", "Acknowledge"],
    "surprise":   ["Alert", "Surprised", "DontRecognize"],
    "sleep":      ["IdleSnooze", "IdleFallsAsleep", "IdleYawn",
                   "Idle2_1", "RestPose"],
    "happy":      ["Congratulate", "Pleased", "CharacterSucceeds"],
    "artsy":      ["GetArtsy", "DoMagic1", "DoMagic2"],
    "search":     ["Searching", "Search", "ImageSearching"],
    "print":      ["Print", "Shopping"],
    "save":       ["Save", "Money"],
    "lookup":     ["LookUp"],
    "lookdown":   ["LookDown"],
    "lookleft":   ["LookLeft", "GestureLeft"],
    "lookright":  ["LookRight", "GestureRight"],
    "hearing":    ["Hearing_1", "StartListening", "Hearing_2"],
    "mail":       ["SendMail", "Announce"],
    "check":      ["CheckingSomething", "Process", "Pleased"],
    "processing": ["Processing", "Process", "Cooking"],
    "goodbye":    ["GoodBye", "Goodbye", "Hide"],
    "attention":  ["GetAttention", "GetAttentionMinor", "GetAttentionContinued"],
    "trash":      ["EmptyTrash", "Decline"],
    "greeting":   ["Greeting", "Greet", "Wave"],
    "gestureleft":  ["GestureLeft", "MoveLeft"],
    "gestureright": ["GestureRight", "MoveRight"],
    "gestureup":    ["GestureUp", "MoveUp"],
    "lookupright":  ["LookUpRight", "LookUp"],
    "lookupleft":   ["LookUpLeft", "LookUp"],
    "lookdownleft": ["LookDownLeft", "LookDown"],
    "lookdownright":["LookDownRight", "LookDown"],
}
USER_DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or
                             os.path.join(os.path.expanduser("~"), ".local", "share"),
                             "ClippyPet")
# 设置随程序走：settings.json 与 exe（打包版）/脚本（源码版）同目录；
# 旧用户数据目录仅作为首次运行的迁移兜底
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
DEFAULT_SETTINGS_FILE = os.path.join(USER_DATA_DIR, "settings.json")
LEGACY_SETTINGS_FILE = DEFAULT_SETTINGS_FILE

# ---------------- OTA 更新（GitHub Releases） ----------------
APP_VERSION = "0.2.24"
clippy_ota.USER_AGENT = "ClippyPet/%s" % APP_VERSION
GITHUB_REPO = "likanchen/clippy-pet-desktop"
GITHUB_API_LATEST = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
GITHUB_RELEASES_PAGE = "https://github.com/%s/releases/latest" % GITHUB_REPO
UPDATE_CHECK_INTERVAL_MS = 24 * 3600 * 1000  # 自动检查间隔（毫秒）：24 小时
UPDATE_HTTP_TIMEOUT = 10                     # 网络超时（秒）
UPDATE_STAGE_DIR = os.path.join(USER_DATA_DIR, "update")  # 下载暂存目录
OTA_ACCENT = (37, 116, 214)                  # OTA 气泡主题色（标题蓝）
DIAG_LOG = os.path.join(USER_DATA_DIR, "pet_diag.log")  # 统一诊断日志（frozen 也可见）
DIAG_LOG_MAX_BYTES = 1 << 20                          # 单文件上限 1 MiB，超出轮转 .1
logger = logging.getLogger("clippy_pet")


def _configure_logging():
    if logger.handlers:
        return
    try:
        os.makedirs(USER_DATA_DIR, exist_ok=True)
        handler = RotatingFileHandler(os.path.join(USER_DATA_DIR, "clippy.log"),
                                      maxBytes=512 * 1024, backupCount=2,
                                      encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING)

MAX_ANIM_MS = 5000            # 非循环动画最长播放时长（超时优雅退出）
MAX_EXIT_STEPS = 30           # 退出序列最大帧数（防二次循环）
IDLE_ANIM_SPEED = 1.0         # 待机动画帧时长系数（1.0=官方速度，勿过大否则卡顿）
FRAME_CACHE_BUDGET = 64 * 1024 * 1024  # RGBA pixel budget; Tk overhead is extra
HOTKEY_POLL_MS = 15
MAX_FRAME_CACHE = 200         # 帧缓存 LRU 上限（防内存回涨）
FULL_ANIM_LIMIT = 30000       # 完整动画（进入/退出/换肤）极长兜底，避免卡死

# 全局快捷键 -> 动画（默认映射，可在「快捷键动画设置」中编辑）
DEFAULT_HOTKEYS = {
    "save":       {"mods": ["Ctrl"], "key": "s"},
    "print":      {"mods": ["Ctrl"], "key": "p"},
    "search":     {"mods": ["Ctrl"], "key": "f"},
    "mail":       {"mods": ["Ctrl", "Shift"], "key": "m"},
    "trash":      {"mods": ["Ctrl"], "key": "Delete"},
    "processing": {"mods": ["Ctrl", "Shift"], "key": "p"},
}
HOTKEY_ACTIONS = list(DEFAULT_HOTKEYS)   # 顺序即设置列表顺序
HK_MOD_KEYS = ("Ctrl", "Shift", "Alt")

# ---------------- 提示声音 ----------------
SOUND_BELL = "bell"            # 系统提示音（root.bell，无需文件）
# 合成提示音：[(频率Hz, 时长s)]，频率 0 = 静音间隔；22050Hz 16bit 单声道 WAV
SOUND_TONES = {
    "ding":  [(880.0, 0.30)],
    "chime": [(880.0, 0.22), (1174.7, 0.32)],
    "dong":  [(392.0, 0.42)],
    "pop":   [(660.0, 0.09)],
    "alert": [(880.0, 0.10), (0.0, 0.07), (880.0, 0.10), (0.0, 0.07), (880.0, 0.10)],
}
SOUND_KEYS = (SOUND_BELL,) + tuple(SOUND_TONES)   # 顺序即菜单顺序
SOUND_DEFAULT = SOUND_BELL

_menu.configure(tk=tk, menu_font=_menu_font, skins=SKINS,
                zoom_steps=ZOOM_STEPS, sound_keys=SOUND_KEYS)


def _validate_settings(data):
    """Normalize external JSON before any values reach Tk or timers."""
    return _settings.validate_settings(
        data, skins=SKINS, zoom_steps=ZOOM_STEPS, sound_keys=SOUND_KEYS,
        default_hotkeys=DEFAULT_HOTKEYS, hk_mod_keys=HK_MOD_KEYS,
        key_vk=ClippyPet._key_vk,
        action_hotkeys=ACTION_HOTKEY_ACTIONS)


def _load_settings():
    return _settings.load_settings(SETTINGS_FILE, LEGACY_SETTINGS_FILE,
                                   _validate_settings)


# ---------------- 平台工具：诊断 / 单实例 / DPI / 多屏 / 翻译覆盖 ----------------
def _diag_paths():
    """诊断日志落点：用户数据目录（frozen 可见）+ exe/脚本目录（源码直观）。"""
    paths = [DIAG_LOG]
    alt = os.path.join(APP_DIR, "pet_diag.log")
    if os.path.normcase(alt) != os.path.normcase(DIAG_LOG):
        paths.append(alt)
    return paths


_diag_rotated = False


def _rotate_diag_once():
    """本进程首次写诊断前做一次大小轮转，避免日志无限增长。"""
    global _diag_rotated
    if _diag_rotated:
        return
    _diag_rotated = True
    for path in _diag_paths():
        try:
            if os.path.getsize(path) > DIAG_LOG_MAX_BYTES:
                os.replace(path, path + ".1")
        except OSError:
            pass


def _diag(msg):
    """追加一行诊断（版本/pid/可执行路径），任何失败都静默。"""
    _rotate_diag_once()
    target = os.path.abspath(sys.executable if getattr(sys, "frozen", False)
                             else os.path.abspath(__file__))
    line = "[%s] %s pid=%s ver=%s exe=%s\n" % (
        time.strftime("%Y-%m-%d %H:%M:%S"), msg, os.getpid(), APP_VERSION, target)
    for path in _diag_paths():
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass


def _diag_redacted_settings():
    """读取当前设置并脱敏：去提醒历史、自定义音只留文件名、镜像去凭据。"""
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = dict(data)
    out.pop("history", None)
    cs = out.get("custom_sound")
    if isinstance(cs, str) and cs:
        out["custom_sound"] = os.path.basename(cs)
    mir = out.get("update_mirror")
    if isinstance(mir, str) and mir:
        try:
            from urllib.parse import urlsplit, urlunsplit
            u = urlsplit(mir)
            if u.username or u.password:
                host = u.hostname or ""
                if u.port:
                    host += ":%d" % u.port
                out["update_mirror"] = urlunsplit(
                    (u.scheme, host, u.path, "", ""))
        except Exception:
            pass
    return out


def export_diagnostics_zip(target):
    """打包诊断日志 + 脱敏设置 + 环境信息到 zip；返回 target。"""
    info = [
        "version=%s" % APP_VERSION,
        "frozen=%s" % bool(getattr(sys, "frozen", False)),
        "platform=%s" % sys.platform,
        "python=%s" % sys.version.replace("\n", " "),
        "exe=%s" % (sys.executable if getattr(sys, "frozen", False)
                    else __file__),
        "app_dir=%s" % APP_DIR,
        "user_data=%s" % USER_DATA_DIR,
        "timestamp=%s" % time.strftime("%Y-%m-%d %H:%M:%S"),
        "dpi_scale=%.2f" % UI_SCALE,
    ]
    try:
        vx, vy, sw, sh = _virtual_screen()
        info.append("virtual_screen=%d,%d %dx%d" % (vx, vy, sw, sh))
    except Exception:
        pass
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.txt", "\n".join(info) + "\n")
        z.writestr("settings.redacted.json",
                   json.dumps(_diag_redacted_settings(), ensure_ascii=False,
                              indent=2))
        seen = set()
        for base in _diag_paths():
            for p in (base, base + ".1"):
                name = os.path.basename(p)
                if name in seen or not os.path.isfile(p):
                    continue
                seen.add(name)
                try:
                    z.write(p, name)
                except OSError:
                    pass
    return target


_INSTANCE_MUTEX = None


def _instance_mutex_name():
    """按可执行文件路径派生互斥名：同一份程序单实例，不同目录可并存。"""
    target = os.path.abspath(sys.executable if getattr(sys, "frozen", False)
                             else os.path.abspath(__file__))
    return "Local\\ClippyPetDesktop_" + hashlib.sha1(
        target.encode("utf-8")).hexdigest()[:16]


def _acquire_single_instance(wait_s=5.0):
    """CreateMutex 单实例守卫。ERROR_ALREADY_EXISTS 时先等旧进程退出
    （OTA 覆盖重启的交接窗口），超时仍占用则视为重复启动。"""
    if sys.platform != "win32":
        return 0
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                          ctypes.c_wchar_p]
        deadline = time.time() + wait_s
        while True:
            handle = kernel32.CreateMutexW(None, False, _instance_mutex_name())
            if handle and ctypes.get_last_error() != 183:
                global _INSTANCE_MUTEX
                _INSTANCE_MUTEX = handle      # 持住句柄防回收
                return 0
            if time.time() >= deadline:
                return 1
            time.sleep(0.5)
    except Exception as e:
        logger.exception("single-instance check failed; continuing anyway")
        _diag("SINGLE-INSTANCE-FAIL %s" % _short_err(e))
        return 0


_WAKE_EVENT = None


def _wake_event_name():
    return _instance_mutex_name() + "_wake"


def _create_wake_event():
    """首实例创建（或打开已存在的）唤起事件句柄；失败返回 0。"""
    global _WAKE_EVENT
    if _WAKE_EVENT:
        return _WAKE_EVENT
    if sys.platform != "win32":
        return 0
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateEventW.restype = ctypes.c_void_p
        k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_wchar_p]
        _WAKE_EVENT = k32.CreateEventW(None, True, False, _wake_event_name())
        return _WAKE_EVENT
    except Exception:
        logger.exception("wake event create failed")
        return 0


def _signal_existing_instance():
    """二次启动：对唤起事件 SetEvent 唤醒运行中的实例；成功返回 True。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenEventW.restype = ctypes.c_void_p
        k32.OpenEventW.argtypes = [ctypes.c_uint, ctypes.c_int,
                                   ctypes.c_wchar_p]
        k32.SetEventW.restype = ctypes.c_int
        k32.SetEventW.argtypes = [ctypes.c_void_p]
        h = k32.OpenEventW(0x00100002, False, _wake_event_name())
        if not h:
            return False
        ok = k32.SetEventW(h)
        k32.CloseHandle(h)
        return bool(ok)
    except Exception:
        return False


def _already_running_notice():
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, "Clippy 已在运行 / already running.", "Clippy Pet", 0x40)
    except Exception:
        pass


def _consume_update_failed_marker():
    """OTA 重启兜底失败时 helper 会留 marker；启动时读走并删，返回其版本号。"""
    path = os.path.join(UPDATE_STAGE_DIR, "update_failed.txt")
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                ver = f.read().strip()
            os.unlink(path)
            return ver
    except Exception:
        pass
    return ""


def _consume_update_success_marker():
    """退出更新前写下的 pending_update.txt（旧版本\n新 tag）；
    启动时读走并删，返回 (from_ver, tag) 或 None。"""
    path = os.path.join(UPDATE_STAGE_DIR, "pending_update.txt")
    try:
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        os.unlink(path)
        return (lines[0] if lines else "",
                lines[1] if len(lines) > 1 else "")
    except Exception:
        return None


def _hotkey_conflict(hotkey_map, action, mods, key):
    """返回把 (mods,key) 用在 action 上时冲突的动作名；无冲突返回 None。"""
    mk = sorted(str(m).lower() for m in (mods or []))
    kk = str(key or "").lower()
    for other, combo in (hotkey_map or {}).items():
        if other == action or not isinstance(combo, dict):
            continue
        om = sorted(str(m).lower() for m in (combo.get("mods") or []))
        if om == mk and str(combo.get("key") or "").lower() == kk:
            return other
    return None


_bubble._set_deps(_diag, _short_err, _virtual_screen, OTA_ACCENT,
                  HOTKEY_ACTIONS, DEFAULT_HOTKEYS, _hotkey_conflict, None)

def _set_ui_scale_value(value):
    """测试/运行时统一设置 UI 缩放（同步主模块与气泡模块）。"""
    global UI_SCALE
    UI_SCALE = value
    _bubble.UI_SCALE = value
    _FONT_CACHE.clear()


def _pet_pixel_size(fw, fh, zoom):
    """宠物帧的物理像素尺寸：用户缩放档位 × 系统 DPI 缩放。
    Tk 原生控件字体会自动按 DPI 换算，但 Pillow 帧是显式像素，必须手动乘，
    否则高 DPI 屏上宠物会显得过小而菜单却过大。"""
    return (max(1, int(round(fw * zoom * UI_SCALE))),
            max(1, int(round(fh * zoom * UI_SCALE))))

def _hotkey_mod_flags(mods):
    """mods 列表 -> Win32 MOD_* 组合（含 MOD_NOREPEAT）。"""
    flags = 0x4000
    mods = mods or []
    if "Ctrl" in mods:
        flags |= 0x0002
    if "Shift" in mods:
        flags |= 0x0004
    if "Alt" in mods:
        flags |= 0x0001
    return flags


_TR_OVERRIDES_APPLIED = False


def _pid_is_this_app(pid):
    """核对进程映像名是否为本程序（ClippyPet-v*.exe），避免误保护无关进程。
    取不到映像名时保守返回 True（宁可跳过也不误删）。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL,
                                    wintypes.DWORD]
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return True
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if k32.QueryFullProcessImageNameW(
                    h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value).lower()
                if name.startswith("clippypet-v") and name.endswith(".exe"):
                    return True
                # 源码运行模式（pythonw.exe）无法从映像名区分，保守保护
                return name.startswith("python") or name.startswith("py")
            return True
        finally:
            k32.CloseHandle(h)
    except Exception:
        return True


def _sweep_stale_mei(max_age_h=1.0):
    """清理残留的 PyInstaller onefile 解包目录（_MEI*）。
    仅删除「所有候选 pid 均不存活、非本进程 _MEIPASS、且超过 max_age_h」的目录；
    pid 存活或 OpenProcess 拒绝访问（可能是活进程）时跳过。"""
    try:
        import glob
        base = tempfile.gettempdir()
        now = time.time()
        own = getattr(sys, "_MEIPASS", "") or ""
        try:
            own = os.path.normcase(os.path.abspath(own)) if own else ""
        except Exception:
            own = ""
        k32 = None
        if sys.platform == "win32":
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = ctypes.c_void_p
            k32.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int,
                                        ctypes.c_uint]
        for path in glob.glob(os.path.join(base, "_MEI*")):
            if own and os.path.normcase(os.path.abspath(path)) == own:
                continue
            pids = _mei_pid_candidates(os.path.basename(path))
            if not pids:
                continue
            alive = False
            if k32 is not None:
                for pid in pids:
                    ctypes.set_last_error(0)
                    h = k32.OpenProcess(0x1000, False, pid)
                    if h:
                        k32.CloseHandle(h)
                        # 进程存活：核对映像名，只有本程序实例才保护该目录
                        if _pid_is_this_app(pid):
                            alive = True
                            break
                    if ctypes.get_last_error() == 5:  # 拒绝访问：可能仍存活
                        alive = True
                        break
            if alive:
                continue
            try:
                if now - os.path.getmtime(path) < max_age_h * 3600:
                    continue
                shutil.rmtree(path, ignore_errors=True)
                _diag("MEI-SWEEP removed %s" % os.path.basename(path))
            except Exception:
                pass
    except Exception:
        logger.exception("stale _MEI sweep failed")


def _apply_tr_overrides():
    """社区翻译：exe/脚本目录或用户数据目录下的 tr_<lang>.json 覆盖内置翻译。"""
    global _TR_OVERRIDES_APPLIED
    if _TR_OVERRIDES_APPLIED:
        return
    _TR_OVERRIDES_APPLIED = True
    for lang in list(TR):
        for base in (APP_DIR, USER_DATA_DIR):
            path = os.path.join(base, "tr_%s.json" % lang)
            try:
                with open(path, encoding="utf-8") as f:
                    extra = json.load(f)
            except Exception:
                continue
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(v, str) and k in TR[lang]:
                        TR[lang][k] = _scrub_symbols(v)


_PHRASE_OVERRIDES_APPLIED = False
_PHRASE_BASE = None


def _phrase_keys():
    """可被台词包覆盖的键：所有内置为字符串列表的文案。"""
    keys = set()
    for table in TR.values():
        for k, v in table.items():
            if isinstance(v, list) and all(isinstance(x, str) for x in v):
                keys.add(k)
    return keys


def _apply_phrase_overrides(force=False):
    """加载 phrases_<lang>.json 台词包（用户数据目录覆盖脚本/exe 目录）。
    只接受文案列表键；文件损坏/未知键/非法值均忽略。返回生效条目数。"""
    global _PHRASE_OVERRIDES_APPLIED, _PHRASE_BASE
    if _PHRASE_OVERRIDES_APPLIED and not force:
        return 0
    _PHRASE_OVERRIDES_APPLIED = True
    if _PHRASE_BASE is None:
        _PHRASE_BASE = {
            lang: {k: list(v) for k, v in table.items()
                   if isinstance(v, list)
                   and all(isinstance(x, str) for x in v)}
            for lang, table in TR.items()
        }
    if force:
        for lang, table in _PHRASE_BASE.items():
            for k, v in table.items():
                TR[lang][k] = list(v)
    applied = 0
    keys = _phrase_keys()
    for lang in list(TR):
        for base in (APP_DIR, USER_DATA_DIR):
            path = os.path.join(base, "phrases_%s.json" % lang)
            try:
                with open(path, encoding="utf-8") as f:
                    extra = json.load(f)
            except Exception:
                continue
            if not isinstance(extra, dict):
                continue
            for k, v in extra.items():
                if k not in keys or not isinstance(v, list):
                    continue
                items = []
                for x in v:
                    if not isinstance(x, str):
                        continue
                    s = _scrub_symbols(x).strip()
                    if s:
                        items.append(s)
                    if len(items) >= 50:
                        break
                if items:
                    TR[lang][k] = items
                    applied += 1
    return applied


def _install_excepthook():
    """未捕获异常：写诊断 + 日志 + 友好对话框（windowed 包无控制台兜底）。"""
    def hook(t, v, tb):
        import traceback
        txt = "".join(traceback.format_exception(t, v, tb))
        logger.error("uncaught:\n%s", txt)
        _diag("UNCAUGHT %s: %s" % (t.__name__, v))
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, "程序遇到未处理异常，无法继续安全运行。\n"
                   "诊断已写入 pet_diag.log。\n"
                   "可重试启动，或从下载页重装。", "Clippy Pet", 0x10)
        except Exception:
            pass
    sys.excepthook = hook


def _skin_root():
    """下载皮肤的存放根目录。
    单文件（onefile，exe 旁无 _internal）且 exe 目录可写时用 exe 同目录的
    skins/（便携）；否则退回 USER_DATA_DIR/skins。"""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        if (not os.path.isdir(os.path.join(exe_dir, "_internal"))
                and os.access(exe_dir, os.W_OK)):
            return os.path.join(exe_dir, "skins")
    return os.path.join(USER_DATA_DIR, "skins")


def _skin_search_roots():
    """皮肤查找顺序：当前下载根目录 → 旧的 USER_DATA_DIR/skins（兼容迁移）。"""
    roots = [_skin_root()]
    legacy = os.path.join(USER_DATA_DIR, "skins")
    if os.path.normcase(os.path.abspath(legacy)) != os.path.normcase(
            os.path.abspath(roots[0])):
        roots.append(legacy)
    return roots


def _resolve_skin_dir(sid, data_dir=None, user_dir=None):
    """皮肤目录：优先下载目录（单文件版为 exe 同目录 skins），其次内置目录。"""
    data_dir = data_dir or DATA_DIR
    roots = [user_dir] if user_dir else _skin_search_roots()
    for root in roots:
        user = os.path.join(root, sid)
        if os.path.isfile(os.path.join(user, "animations.json")):
            return user
    return os.path.join(data_dir, "assets", sid)


def _download_asset(url, dest, mirror="", progress_cb=None, cancel=None,
                    keep_part_on_error=False):
    """按官方地址 + 用户镜像前缀依次下载（均需校验 URL 白名单）；返回 dest。"""
    urls = _download_candidates(url, mirror)
    if not urls:
        raise RuntimeError("untrusted url: %s" % (url or ""))
    last = None
    for u in urls:
        try:
            _download_to(u, dest, progress_cb=progress_cb, cancel=cancel,
                         keep_part_on_error=keep_part_on_error)
            return dest
        except Exception as e:
            last = e
            logger.warning("asset download failed (%s): %s", u, e)
    raise last


def _safe_extract_zip(zip_path, dest):
    """安全解压：拒绝 ../ 路径穿越与符号链接条目（Zip Slip）。"""
    root = os.path.realpath(dest)
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            target = os.path.realpath(os.path.join(dest, info.filename))
            if target != root and not target.startswith(root + os.sep):
                raise RuntimeError("unsafe zip entry: %s" % info.filename)
            if stat.S_ISLNK(info.external_attr >> 16):
                raise RuntimeError("unsafe zip symlink: %s" % info.filename)
        z.extractall(dest)


def _is_onedir_install():
    """当前是否 onedir 包（exe 同目录存在 _internal）。"""
    if not getattr(sys, "frozen", False):
        return False
    app_dir = os.path.dirname(os.path.abspath(sys.executable))
    return os.path.isdir(os.path.join(app_dir, "_internal"))


def _install_skin_zip(zip_path, sid, expected=None, require_expected=False):
    """校验（可选 sha256）并解压皮肤 zip 到 <skin_root>/<sid>。
    原子性：先解到 <sid>.tmp 再整体 move；成功返回真实目录。"""
    import shutil
    if require_expected and not expected:
        raise RuntimeError("checksum unavailable (sha256): %s"
                           % os.path.basename(zip_path))
    if expected and _sha256_of(zip_path) != expected:
        raise RuntimeError("sha256 mismatch: %s" % os.path.basename(zip_path))
    root = _skin_root()
    os.makedirs(root, exist_ok=True)
    tmp = os.path.join(root, sid + ".tmp")
    real = os.path.join(root, sid)
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        # 防 Zip Slip：拒绝绝对路径、.. 穿越与符号链接条目
        root_real = os.path.realpath(tmp)
        for info in z.infolist():
            target = os.path.realpath(os.path.join(tmp, info.filename))
            if target != root_real and not target.startswith(
                    root_real + os.sep):
                raise RuntimeError("unsafe zip entry: %s" % info.filename)
            if stat.S_ISLNK(info.external_attr >> 16):
                raise RuntimeError("unsafe zip symlink: %s" % info.filename)
        z.extractall(tmp)
    inner = os.path.join(tmp, sid)
    if not os.path.isfile(os.path.join(inner, "animations.json")):
        inner = tmp
    shutil.rmtree(real, ignore_errors=True)
    shutil.move(inner, real)
    shutil.rmtree(tmp, ignore_errors=True)
    os.unlink(zip_path)
    return real


def _tray_icon_image(size=64):
    """托盘图标：裁掉 clippy.ico 四周的透明留白再放大，让角色占满图标，
    系统托盘里明显更大更清晰；返回 RGBA PIL Image。"""
    from PIL import Image as _Image
    im = None
    try:
        with _Image.open(os.path.join(DATA_DIR, "clippy.ico")) as ico:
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


def _remove_green_fringe(im):
    """去掉绿幕素材（rover）残留的绿色像素：这类帧的透明像素 RGB 是
    (0,224,0)，部分边缘像素被误标为不透明且带淡绿（如 (192,220,192)），
    缩放/二值化后会表现为「绿边」。只处理「绿色明显主导」的不透明像素
    （rover 是黄褐色的狗，不含绿色本体）。
    注意：只应对绿幕素材调用（见 _is_green_screen）；peedy 等绿色角色
    如果无条件过滤会丢掉主体。
    """
    try:
        px = im.load()
        w, h = im.size
        changed = False
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a > 0 and g > r + 20 and g > b + 20:
                    px[x, y] = (r, g, b, 0)
                    changed = True
        return im if changed else im
    except Exception:
        return im


def _is_green_screen(im):
    """判断帧素材的透明色键是否为绿色（green screen）。
    仅绿幕素材（rover）需要清绿边；peedy 是青色幕、绿鹦鹉本体不能被清。"""
    try:
        px = im.load()
        w, h = im.size
        green = other = 0
        step = max(1, min(w, h) // 64)
        for y in range(0, h, step):
            for x in range(0, w, step):
                r, g, b, a = px[x, y]
                if a != 0:
                    continue
                if g > r + 40 and g > b + 40:
                    green += 1
                elif r > g + 40 or b > g + 40:
                    other += 1
        return green > 0 and green > other
    except Exception:
        return False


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


def _placeholder_skin_thumb(size=(44, 33)):
    """未下载/加载失败皮肤的占位缩略图：淡蓝圆角底 + 下载箭头。"""
    w, h = size
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((1, 1, w - 2, h - 2), radius=6,
                        fill=(232, 238, 247, 255),
                        outline=(37, 116, 214, 255), width=2)
    cx = w // 2
    d.line((cx, 7, cx, h - 13), fill=(37, 116, 214, 255), width=2)
    d.line((cx - 5, h - 18, cx, h - 13), fill=(37, 116, 214, 255), width=2)
    d.line((cx + 5, h - 18, cx, h - 13), fill=(37, 116, 214, 255), width=2)
    d.line((cx - 8, h - 8, cx + 8, h - 8), fill=(37, 116, 214, 255), width=2)
    return im


def _skin_thumb_image(sid, size=(44, 33)):
    """皮肤缩略图 PIL 图像。
    优先用已下载/内置皮肤的真实首帧；皮肤未下载时退回包内随程序分发的
    `assets/skin_thumbs/<sid>.png` 预览图——右键菜单始终显示该皮肤的真实外观，
    让人一眼看到下载的是什么；只有连预览图都缺失时才用下载占位图。"""
    try:
        sdir = _resolve_skin_dir(sid)
        with open(os.path.join(sdir, "animations.json"),
                  encoding="utf-8") as fp:
            data = json.load(fp)
        anims = data["animations"]
        if ANIM_IDLE in anims:
            idle = ANIM_IDLE
        else:
            idle = next((n for n in anims if n.startswith("Idle")),
                        next(iter(anims)))
        key = anims[idle]["frames"][0]["f"]
        with Image.open(os.path.join(sdir, "frames", key + ".png")) as src:
            im = src.convert("RGBA")
    except Exception:
        # 未下载皮肤：用包内真实外观预览图（单文件 onefile 也内置）
        try:
            with Image.open(os.path.join(DATA_DIR, "assets", "skin_thumbs",
                                         sid + ".png")) as src:
                im = src.convert("RGBA")
        except Exception:
            try:
                with Image.open(os.path.join(BASE, "assets", "skin_thumbs",
                                             sid + ".png")) as src:
                    im = src.convert("RGBA")
            except Exception:
                return _placeholder_skin_thumb(size)
    iw, ih = im.size
    scale = min(size[0] / iw, size[1] / ih)
    nw = max(1, int(iw * scale))
    nh = max(1, int(ih * scale))
    im = im.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.paste(im, ((size[0] - nw) // 2, (size[1] - nh) // 2), im)
    return canvas


# ---------------- OTA 更新：纯逻辑（GitHub Releases） ----------------
def _write_update_helper(staged, target, old_pid=None, new_target=None,
                         autostart=False, cleanup=(),
                         autostart_name=None, wait_poll=2, copy_retry=3,
                         launch_grace=8, launch_retry=8,
                         explorer_fallback=True):
    return _update_helper.write_update_helper(
        staged, target, stage_dir=UPDATE_STAGE_DIR, app_version=APP_VERSION,
        autostart_key=AUTOSTART_KEY, autostart_name_default=AUTOSTART_NAME,
        old_pid=old_pid, new_target=new_target, autostart=autostart,
        cleanup=cleanup, autostart_name=autostart_name,
        wait_poll=wait_poll, copy_retry=copy_retry,
        launch_grace=launch_grace, launch_retry=launch_retry,
        explorer_fallback=explorer_fallback)


# 按需合成提示音 WAV（USER_DATA_DIR/sounds/ 下只生成一次并缓存）；失败返回 None
def _ensure_sound_wav(key, volume=100):
    return _sound.ensure_sound_wav(
        key, SOUND_TONES, os.path.join(USER_DATA_DIR, "sounds"), volume)


# ---------------- 翻译表 ----------------
TR = {
    "zh": {
        "bubble_title": "回形针助手",
        "menu_water": "喝水提醒",
        "menu_ex": "锻炼提醒",
        "menu_pomo_start": "开始番茄钟",
        "menu_pomo_stop": "停止番茄钟",
        "menu_pomo_settings": "番茄钟设置",
        "menu_perform": "表演动作",
        "menu_water_now": "立即提醒喝水",
        "menu_ex_now": "立即提醒锻炼",
        "menu_greet": "打个招呼",
        "menu_about": "关于",
        "menu_exit": "退出",
        "menu_pin": "显示在最前",
        "menu_dnd": "全屏免打扰",
        "menu_auto": "开机自启动",
        "menu_hotkey": "全局快捷键动画",
        "hotkey_on_msg": "全局快捷键动画已开启",
        "hotkey_off_msg": "全局快捷键动画已关闭",
        "menu_sound": "提示声音",
        "menu_sound_pick": "提示音选择",
        "sound_bell": "系统提示音",
        "sound_ding": "清脆叮声",
        "sound_chime": "双音风铃",
        "sound_dong": "低沉咚声",
        "sound_pop": "短促啵声",
        "sound_alert": "三连提醒",
        "menu_lang": "切换为 English",
        "menu_size": "调整大小",
        "menu_skin": "换肤",
        "skin_switched": "已切换皮肤：{skin}",
        "act_wave": "挥手", "act_pointdown": "向下示意", "act_think": "思考",
        "act_write": "写字", "act_happy": "庆祝", "act_artsy": "画彩虹",
        "act_search": "搜索", "act_print": "打印", "act_save": "保存",
        "act_sleep": "睡觉", "act_hearing": "歪头听",
        "act_lookup": "看上面", "act_lookdown": "看下面",
        "act_lookleft": "看左边", "act_lookright": "看右边",
        "act_surprise": "惊讶",
        "act_mail": "发邮件",
        "act_check": "检查中", "act_processing": "处理中",
        "act_goodbye": "再见",
        "act_attention": "吸引注意", "act_trash": "清空回收站",
        "act_greeting": "打招呼",
        "act_gestureleft": "左示意", "act_gestureright": "右示意",
        "act_gestureup": "上示意",
        "act_lookupright": "看右上", "act_lookupleft": "看左上",
        "act_lookdownleft": "看左下", "act_lookdownright": "看右下",
        "water_tips": [
            "看起来你已经盯着屏幕好一会儿了。\n要去接杯水喝吗？",
            "温馨提示：身体缺水会让注意力下降哦，\n喝口水吧！",
"咕噜咕噜 我虽然是回形针，\n也知道人需要喝水！",
            "喝水时间到！一天 8 杯水，\n你完成几杯啦？",
        ],
        "ex_tips": [
            "久坐伤身！站起来伸展一下，\n活动活动脖子和肩膀吧。",
            "该起来动一动啦！\n走两步、看看远处，眼睛也需要休息。",
"我可以一辈子保持一个姿势，\n但你不行起来拉伸一下！",
            "锻炼提醒：做 5 个深蹲，\n或者绕桌子走一圈？",
        ],
        "btn_done": "喝过了 ", "btn_snooze": "{n}分钟后",
        "btn_off": "今天别再提醒", "btn_ex_done": "已活动 ",
        "btn_pomo_next": "继续工作", "btn_pomo_stop": "结束",
        "pomo_running": "番茄钟已经在走啦！\n右键菜单可以停止。",
"pomo_start":"番茄钟启动！专注工作 {n} 分钟。\n我会在这段时间里看着你哦～",
        "pomo_break": "工作辛苦啦！休息 {n} 分钟。\n喝口水、看看远处吧。",
"pomo_done":"第 {n} 个番茄完成！\n要继续下一轮吗？",
"pomo_stopped":"番茄钟已停止。\n本轮共完成 {n} 个",
        "pomo_stop_first": "请先停止当前的番茄钟，再修改设置。",
        "settings_title": "番茄钟设置",
        "settings_work": "工作时长（分钟）",
        "settings_break": "休息时长（分钟）",
        "menu_water_settings": "喝水提醒设置",
        "menu_ex_settings": "锻炼提醒设置",
        "water_settings_title": "喝水提醒设置",
        "water_settings_label": "提醒间隔（分钟）",
        "ex_settings_title": "锻炼提醒设置",
        "ex_settings_label": "提醒间隔（分钟）",
        "water_settings_saved": "喝水提醒间隔已设为 {n} 分钟",
        "ex_settings_saved": "锻炼提醒间隔已设为 {n} 分钟",
        "settings_saved": "番茄钟已设置：\n工作 {w} 分钟 / 休息 {b} 分钟。",
        "btn_cancel": "取消",
"water_done_msg":"好样的！保持水分，头脑更清醒",
        "snooze_msg": "好的，{n} 分钟后我再来叫你。",
        "water_off_msg": "明白，今天不再提醒喝水。\n（右键我可以重新开启）",
"ex_done_msg":"动起来真棒！给你点赞",
        "ex_snooze_msg": "好，{n} 分钟后再提醒你活动。",
        "ex_off_msg": "好的，今天不再提醒锻炼。\n（右键我可以重新开启）",
"water_on_msg":"喝水提醒已开启",
"ex_on_msg":"锻炼提醒已开启",
        "greet_msgs": [
            "你好呀！我是你的回形针助手。\n我会定时提醒你喝水和活动哦～",
            "看起来你在努力工作呢！\n别忘了照顾好自己。",
            "需要帮忙吗？\n右键我可以设置提醒、开番茄钟。",
            "新的一天，活力满满！\n开始专注前，先喝口水吧。",
            "我在这里陪你工作～\n累了就站起来伸个懒腰。",
            "番茄钟是个好工具！\n右键我开始一个专注 25 分钟的挑战吧。",
            "记得多喝水哦，\n我可是你的私人健康管家。",
            "今天也要加油！\n有任何需要，右键随时找我。",
            "屏幕盯久了容易累，\n休息一下，看看窗外吧。",
        ],
        "about": "Clippy 桌面宠物\n"
                 "官方 Clippy 素材逐帧动画\n"
                 "素材来源: smore-inc/clippy.js（MIT）\n"
                 "Python/tkinter + Pillow 打造。",
"lang_switched":"语言已切换为简体中文",
        "menu_check_update": "检查更新...",
        "menu_auto_update": "自动检查更新",
        "ota_title": "软件更新",
        "ota_checking": "正在检查更新...",
        "ota_latest": "已是最新版本 v{n}，\n继续保持！",
        "ota_found_title": "发现新版本 v{n}",
        "ota_found": "检测到新版本！\n当前版本 v{cur}。\n点击「立即更新」自动下载并安装。",
        "ota_btn_now": "立即更新",
        "ota_btn_page": "下载页",
        "ota_btn_later": "以后再说",
        "ota_downloading": "正在下载 v{n}...\n进度 {pct}%",
        "ota_verify_fail": "更新包校验失败，\n已取消本次更新。",
        "ota_dl_fail": "下载更新失败：\n{err}\n可打开下载页手动更新。",
        "ota_restarting": "更新已就绪！\n即将自动重启...",
        "ota_need_page": "当前目录无法自动覆盖安装，\n已为你打开下载页面。",
        "ota_manual_only": "源码运行模式不支持自动更新，\n已为你打开下载页面。",
        "ota_later_msg": "好的，v{n} 不再提醒。\n（右键菜单仍可随时手动检查）",
        "ota_net_fail": "连不上 GitHub（网络问题）。\n请检查网络/代理，或在 settings.json 的 update_mirror 写入镜像前缀后重试。\n（{err}）",
        "ota_ratelimit": "GitHub API 限流或发布未公开；\n请稍后再试。",
        "ota_install_uncertain": "上一次更新到 v{n} 未完全完成（新进程未启动）。\n请手动双击程序启动；若仍异常，请从下载页重装。",
        "ota_updated_ok": "已自动更新到 v{n}（原版本 {old}）",
        "ota_onedir_page": "目录版自动更新不可用（缺少目录包或安装目录不可写）；\n请从下载页手动下载目录包解压覆盖。",
        "menu_mirror": "更新镜像前缀…",
        "menu_update_interval": "自动检查间隔",
        "ota_mirror_bad": "镜像前缀须以 http:// 或 https:// 开头。",
        "ota_mirror_set": "镜像设置已保存：{v}\n（下次下载生效）",
        "btn_ok": "确定",
        "wake_msg": "我在呢~",
        "skin_title": "下载皮肤",
        "skin_need_dl": "皮肤 {n} 未内置于单文件包。\n下载后立即使用？（约几 MB）",
        "skin_btn_dl": "下载",
        "skin_downloading": "正在下载皮肤 {n}… {pct}%",
        "ota_check_fail": "检查更新失败：\n{err}",
        "ota_auto_on": "已开启自动检查更新",
        "ota_auto_off": "已关闭自动检查更新",
        "ota_busy_download": "正在下载更新，请稍候",
        "menu_reminders": "提醒",
        "menu_pomodoro": "番茄钟",
        "menu_appearance": "外观",
        "menu_window": "窗口与系统",
        "menu_misc": "其他",
        "menu_pause": "暂停提醒",
        "pause_30": "暂停 30 分钟",
        "pause_60": "暂停 1 小时",
        "pause_120": "暂停 2 小时",
        "pause_resume": "恢复提醒",
        "pause_msg": "已暂停提醒 {n} 分钟",
        "pause_resume_msg": "提醒已恢复",
        "menu_quiet": "安静时段设置...",
        "menu_quiet_on": "启用安静时段",
        "quiet_title": "安静时段",
        "quiet_start_label": "开始（0-23 时）",
        "quiet_end_label": "结束（0-23 时）",
        "quiet_saved": "安静时段已设置：\n{s} 时 至 {e} 时",
        "quiet_on_msg": "已开启安静时段",
        "quiet_off_msg": "已关闭安静时段",
        "menu_snooze": "稍后提醒时长...",
        "snooze_title": "稍后提醒",
        "snooze_label": "稍后提醒（分钟）",
        "snooze_saved": "稍后提醒已设为 {n} 分钟",

        "ota_btn_cancel": "取消",
        "ota_cancelled": "已取消更新下载",
        "menu_quiet2": "第二安静时段设置...",
        "menu_quiet2_on": "启用第二安静时段",
        "quiet2_title": "第二安静时段",
        "quiet2_saved": "第二安静时段已设置：\n{s} 时 至 {e} 时",
        "quiet2_on_msg": "已开启第二安静时段",
        "quiet2_off_msg": "已关闭第二安静时段",
        "menu_reset_pos": "重置窗口位置",
        "pos_reset_msg": "窗口位置已重置",
        "menu_settings": "设置...",
        "settings_hub_title": "设置",
        "settings_hub_close": "关闭",
        "settings_fallback_msg": "程序目录不可写，设置将改存到用户数据目录（%LOCALAPPDATA%\\ClippyPet）。",
        "tray_status_dnd": "Clippy Pet · 免打扰中",
        "tray_status_paused": "Clippy Pet · 提醒已暂停",
        "tray_status_clickthrough": "Clippy Pet · 点击穿透中（可在托盘菜单关闭）",
        "tray_status_hidden": "Clippy Pet · 已隐藏",
        "menu_sound_volume": "音量",
        "menu_sound_custom": "选择自定义提示音（WAV）…",
        "sound_custom": "自定义 WAV",
        "menu_history": "提醒历史",
        # 定时日程
        "menu_schedules": "定时日程",
        "schedule_add_daily": "添加每日提醒…",
        "schedule_add_weekdays": "添加工作日提醒…",
        "schedule_add_weekend": "添加周末提醒…",
        "schedule_manage": "管理 / 删除",
        "schedule_clear_all": "清空全部日程",
        "day_daily": "每日",
        "day_weekdays": "工作日",
        "day_weekend": "周末",
        "day_short_0": "一", "day_short_1": "二", "day_short_2": "三",
        "day_short_3": "四", "day_short_4": "五", "day_short_5": "六",
        "day_short_6": "日",
        "schedule_ask_time": "定时提醒 — 时间",
        "schedule_time_label": "时间（HH:MM，如 10:00 / 14:30）",
        "schedule_ask_text": "定时提醒 — 内容",
        "schedule_label": "提醒内容",
        "schedule_bad_time": "时间格式不对，请用 HH:MM（00:00–23:59）",
        "schedule_full": "日程已达上限（20 条）",
        "schedule_added": "已添加定时提醒：{n} {text}",
        "schedule_removed": "已删除定时提醒",
        "schedule_cleared": "已清空全部定时日程",
        "schedule_default_text": "到点啦，休息一下~",
        "schedule_title": "定时提醒",
        # 健康模式 / 护眼
        "menu_health": "健康模式",
        "health_enable": "一键开启健康模式（喝水+锻炼+护眼）",
        "health_disable": "关闭健康模式",
        "health_on_msg": "健康模式已开启：喝水 45 分 / 锻炼 60 分 / 护眼 20 分",
        "health_off_msg": "健康模式已关闭（喝水/锻炼/护眼已停用）",
        "menu_eye": "护眼提醒（20-20-20）",
        "eye_title": "护眼提醒",
        "eye_tips": [
            "看看 6 米外 20 秒，让眼睛歇一歇~",
            "20-20-20：远眺 20 秒，眨眨眼、转转肩~",
            "眼睛也需要休息：望向窗外 20 秒吧~",
        ],
        "eye_on_msg": "护眼提醒已开启",
        "eye_off_msg": "护眼提醒已关闭",
        "eye_settings_saved": "护眼提醒间隔：{n} 分钟",
        "eye_snooze_msg": "护眼提醒稍后 {n} 分钟",
        "eye_every": "每 {n} 分钟",
        "menu_eye_interval": "护眼间隔",
        # 待办清单
        "menu_todos": "待办清单",
        "todo_add": "添加待办…",
        "todo_add_title": "添加待办",
        "todo_label": "待办内容",
        "todo_added": "已添加待办：{text}",
        "todo_done": "完成：{text}",
        "todo_reopened": "重新打开待办：{text}",
        "todo_cleared_done": "已清除已完成待办",
        "todo_cleared": "已清空待办清单",
        "todo_full": "待办已达上限（50 条）",
        "todo_empty": "待办清单是空的，右键「待办清单 → 添加待办」",
        "todo_all_done": "全部完成，真棒！",
        "todo_done_count": "（已完成 {n} 条）",
        "todo_more": "…还有 {n} 条未完成",
        "todo_title": "待办清单",
        "todo_mark_done": "完成：{text}",
        "todo_reopen_item": "重开：{text}",
        "todo_done_group": "已完成（{n}）",
        "todo_clear_done_menu": "清除已完成",
        "todo_view": "查看待办清单",
        "todo_clear_all": "清空全部待办",
        # 气泡主题 / 台词包
        "menu_theme": "气泡主题",
        "theme_classic": "经典淡黄",
        "theme_dark": "深色",
        "theme_light": "浅色",
        "theme_set": "气泡主题：{n}",
        "menu_reload_phrases": "重载台词包",
        "phrases_reloaded": "台词包已重载（{n} 项覆盖）",
        # 动作热键
        "menu_action_hotkeys": "动作热键",
        "menu_action_hotkey_on": "启用动作热键（全局）",
        "menu_action_hotkey_cfg": "配置动作热键…",
        "menu_acthot_target": "{n}：{v}",
        "acthot_not_set": "未设置",
        "acthot_pomo": "开始/停止番茄钟",
        "acthot_mute": "提示音开/关",
        "acthot_dnd": "切换全屏免打扰",
        "acthot_screenshot": "截图（Win+PrintScreen）",
        "acthot_lock": "锁定屏幕",
        "acthot_url": "打开网址",
        "acthot_app": "打开程序/文件",
        "acthot_script": "运行脚本",
        "acthot_title": "动作热键设置",
        "acthot_on_msg": "动作热键已启用",
        "acthot_off_msg": "动作热键已关闭",
        "acthot_empty": "尚未配置动作热键，请打开「配置动作热键…」",
        "acthot_btn_target": "设置目标",
        "acthot_clear_hotkeys": "清空热键",
        "acthot_target_prefix": "目标：",
        "acthot_target_unset": "未设置（点「设置目标」）",
        "acthot_hint": "点「修改」后按下带修饰键（Ctrl / Alt / Shift）的组合键。\n网址、程序或脚本请点「设置目标」配置；未设目标时热键不会执行。",
        "acthot_hotkeys_cleared": "已清空全部动作热键",
        "acthot_target_title_url": "动作热键 — 打开网址",
        "acthot_target_title_app": "动作热键 — 打开程序/文件",
        "acthot_target_title_script": "动作热键 — 运行脚本",
        "acthot_url_label": "网址（http/https）",
        "acthot_app_label": "程序或文件完整路径",
        "acthot_script_label": "脚本路径（.bat/.cmd/.ps1）",
        "acthot_target_set": "已设置「{n}」目标：{v}",
        "acthot_target_bad": "目标无效：{err}",
        "acthot_script_bad_ext": "脚本仅支持 .bat / .cmd / .ps1",
        "acthot_target_warn": "提示：按下该热键将执行本地脚本，请确认路径可信。",
        "acthot_no_target": "「{n}」尚未设置目标（动作热键 → 设置目标）",
        "acthot_done_url": "已打开网址",
        "acthot_done_app": "已打开：{v}",
        "acthot_done_script": "已执行脚本：{v}",
        "acthot_run_fail": "动作执行失败：{err}",
        "acthot_dnd_on": "已开启全屏免打扰",
        "acthot_dnd_off": "已关闭全屏免打扰",
        "acthot_shot_done": "已发送截图快捷键（Win+PrintScreen）",
        "acthot_lock_sent": "正在锁定屏幕…",
        "sound_on_msg": "提示音已开启",
        "sound_off_msg": "提示音已关闭",
        "menu_export_diag": "导出诊断包…",
        "diag_exported": "诊断包已导出：{path}",
        "diag_export_fail": "诊断包导出失败：{err}",
        "history_title": "最近提醒",
        "history_empty": "暂无提醒历史",
        "settings_hotkeys": "快捷键设置...",
        "hotkey_title": "快捷键设置",
        "hotkey_press": "请按下新的组合键（需含 Ctrl/Shift/Alt）",
        "hotkey_unset": "未设置",
        "hotkey_btn_edit": "修改",
        "hotkey_btn_reset": "恢复默认",
        "hotkey_btn_close": "关闭",
        "hotkey_need_mod": "快捷键至少需要 Ctrl / Shift / Alt 之一",
        "hotkey_conflict": "该组合键已被「{n}」使用",
        "tray_toggle": "显示/隐藏 Clippy",
        "clickthrough_on_msg": "已开启点击穿透",
        "clickthrough_hint": "已开启点击穿透。\n宠物不再接收点击，可在托盘菜单的「点击穿透模式」关闭。",
        "clickthrough_off_msg": "已关闭点击穿透",
        "clickthrough_fail": "点击穿透切换失败（未改动当前状态）",
        "clickthrough_no_tray": "托盘图标不可用，无法安全开启点击穿透（否则将无法关闭）。",
        "menu_clickthrough": "点击穿透模式",
        "mirror_label": "镜像前缀（留空则清除）",
    },
    "en": {
        "bubble_title": "Clippy Assistant",
        "menu_water": "Water reminder",
        "menu_ex": "Exercise reminder",
        "menu_pomo_start": "Start Pomodoro",
        "menu_pomo_stop": "Stop Pomodoro",
        "menu_pomo_settings": "Pomodoro settings",
        "menu_perform": "Perform actions",
        "menu_water_now": "Remind me to drink now",
        "menu_ex_now": "Remind me to move now",
        "menu_greet": "Say hello",
        "menu_about": "About",
        "menu_exit": "Exit",
        "menu_pin": "Always on top",
        "menu_dnd": "Fullscreen DND",
        "menu_auto": "Launch at startup",
        "menu_hotkey": "Global hotkey animations",
        "hotkey_on_msg": "Global hotkey animations enabled",
        "hotkey_off_msg": "Global hotkey animations disabled",
        "menu_sound": "Notification sound",
        "menu_sound_pick": "Choose notification sound",
        "sound_bell": "System beep",
        "sound_ding": "Ding",
        "sound_chime": "Chime",
        "sound_dong": "Dong",
        "sound_pop": "Pop",
        "sound_alert": "Triple alert",
        "menu_lang": "Switch to 中文",
        "menu_size": "Resize",
        "menu_skin": "Skin",
        "skin_switched": "Skin switched: {skin}",
        "act_wave": "Wave", "act_pointdown": "Point down", "act_think": "Think",
        "act_write": "Write", "act_happy": "Celebrate",
        "act_artsy": "Draw rainbow", "act_search": "Search",
        "act_print": "Print", "act_save": "Save", "act_sleep": "Sleep",
        "act_hearing": "Listen",
        "act_lookup": "Look up", "act_lookdown": "Look down",
        "act_lookleft": "Look left", "act_lookright": "Look right",
        "act_surprise": "Surprise",
        "act_mail": "Mail",
        "act_check": "Check", "act_processing": "Process",
        "act_goodbye": "Goodbye",
        "act_attention": "Attention", "act_trash": "Empty trash",
        "act_greeting": "Greeting",
        "act_gestureleft": "Gest left", "act_gestureright": "Gest right",
        "act_gestureup": "Gest up",
        "act_lookupright": "Up-right", "act_lookupleft": "Up-left",
        "act_lookdownleft": "Down-left", "act_lookdownright": "Down-right",
        "water_tips": [
            "Looks like you've been staring at the screen.\nTime to grab some water?",
            "Heads up: dehydration hurts focus.\nTake a sip!",
"Gulp gulp I'm a paperclip,\nbut even I know humans need water!",
"Water break! 8 glasses a day \nhow many have you had?",
        ],
        "ex_tips": [
            "Sitting too long is bad! Stand up,\nstretch your neck and shoulders.",
            "Time to move around!\nWalk a few steps and look into the distance.",
"I can hold one pose forever,\nbut you can't  get up and stretch!",
            "Exercise alert: do 5 squats,\nor walk around your desk?",
        ],
        "btn_done": "Done ", "btn_snooze": "{n} min later",
        "btn_off": "Not today", "btn_ex_done": "Moved ",
        "btn_pomo_next": "Next round", "btn_pomo_stop": "Stop",
        "pomo_running": "A Pomodoro is already running!\nRight-click to stop it.",
"pomo_start":"Pomodoro started! Focus for {n} minutes.\nI'll be watching you～",
        "pomo_break": "Great work! Take a {n}-minute break.\nDrink some water, look away.",
"pomo_done":"Pomodoro #{n} complete!\nStart another round?",
"pomo_stopped":"Pomodoro stopped.\n{n}  completed this session.",
        "pomo_stop_first": "Please stop the running Pomodoro\nbefore changing the settings.",
        "settings_title": "Pomodoro Settings",
        "settings_work": "Work minutes",
        "settings_break": "Break minutes",
        "menu_water_settings": "Water reminder settings...",
        "menu_ex_settings": "Exercise reminder settings...",
        "water_settings_title": "Water Reminder Settings",
        "water_settings_label": "Interval (minutes)",
        "ex_settings_title": "Exercise Reminder Settings",
        "ex_settings_label": "Interval (minutes)",
        "water_settings_saved": "Water reminder interval set to {n} min",
        "ex_settings_saved": "Exercise reminder interval set to {n} min",
        "settings_saved": "Pomodoro set:\n{w} min work / {b} min break.",
        "btn_cancel": "Cancel",
"water_done_msg":"Nice! Stay hydrated, stay sharp",
        "snooze_msg": "OK, I'll remind you in {n} minutes.",
        "water_off_msg": "Understood, no more water reminders today.\n(Right-click to re-enable)",
"ex_done_msg":"Great job moving! Thumbs up",
        "ex_snooze_msg": "OK, I'll remind you to move in {n} minutes.",
        "ex_off_msg": "OK, no more exercise reminders today.\n(Right-click to re-enable)",
"water_on_msg":"Water reminders on",
"ex_on_msg":"Exercise reminders on",
        "greet_msgs": [
            "Hi! I'm your paperclip assistant.\nI'll remind you to drink water and move!",
            "Looks like you're working hard!\nDon't forget to take care of yourself.",
            "Need help? Right-click me for\nreminders, actions and Pomodoro.",
            "A fresh start, full of energy!\nHave a sip of water before you begin.",
            "I'm here with you while you work.\nStretch your legs when you're tired.",
            "Pomodoro is a great tool!\nRight-click to start a 25-minute focus session.",
            "Remember to stay hydrated,\nI'm your personal health buddy.",
            "Keep it up today!\nRight-click me anytime you need something.",
            "Staring at the screen too long is tiring.\nTake a break and look away.",
        ],
        "about": "Clippy Desktop Pet\n"
                 "Official Clippy sprite animations\n"
                 "Sprites: smore-inc/clippy.js (MIT)\n"
                 "Built with Python/tkinter + Pillow.",
"lang_switched":"Language switched to English",
        "menu_check_update": "Check for updates...",
        "menu_auto_update": "Auto-check updates",
        "ota_title": "Update",
        "ota_checking": "Checking for updates...",
        "ota_latest": "You are on the latest version v{n}.",
        "ota_found_title": "New version v{n} available",
        "ota_found": "A new version is available!\nCurrent: v{cur}.\nClick 'Update Now' to download and install.",
        "ota_btn_now": "Update Now",
        "ota_btn_page": "Download",
        "ota_btn_later": "Later",
        "ota_downloading": "Downloading v{n}...\n{pct}%",
        "ota_verify_fail": "Update verification failed.\nInstallation cancelled.",
        "ota_dl_fail": "Download failed:\n{err}\nYou can update manually from the download page.",
        "ota_restarting": "Update ready!\nRestarting...",
        "ota_need_page": "Cannot auto-install in this directory.\nOpening the download page.",
        "ota_manual_only": "Auto-update requires the packaged app.\nOpening the download page.",
        "ota_later_msg": "OK, I won't remind you about v{n} again.",
        "ota_net_fail": "Cannot reach GitHub (network issue).\nCheck network/proxy, or set update_mirror in settings.json and retry.\n({err})",
        "ota_ratelimit": "GitHub API rate-limited or release not public;\nplease retry later.",
        "ota_install_uncertain": "The previous update to v{n} did not finish (new process failed to start).\nPlease start the program manually; if it still misbehaves, reinstall from the download page.",
        "ota_updated_ok": "Updated automatically to v{n} (was {old})",
        "ota_onedir_page": "Automatic onedir update is unavailable (missing dir zip or install folder not writable);\nplease download the dir zip from the release page and replace the folder manually.",
        "menu_mirror": "Update mirror prefix...",
        "menu_update_interval": "Auto-check interval",
        "ota_mirror_bad": "Mirror prefix must start with http:// or https://.",
        "ota_mirror_set": "Mirror saved: {v}\n(applies to the next download)",
        "btn_ok": "OK",
        "wake_msg": "Still here~",
        "skin_title": "Download skin",
        "skin_need_dl": "Skin {n} is not bundled in the single-file build.\nDownload and use it now? (a few MB)",
        "skin_btn_dl": "Download",
        "skin_downloading": "Downloading skin {n}… {pct}%",
        "ota_check_fail": "Update check failed:\n{err}",
        "ota_auto_on": "Auto-check for updates: ON",
        "ota_auto_off": "Auto-check for updates: OFF",
        "ota_busy_download": "Downloading update, please wait",
        "menu_reminders": "Reminders",
        "menu_pomodoro": "Pomodoro",
        "menu_appearance": "Appearance",
        "menu_window": "Window & system",
        "menu_misc": "More",
        "menu_pause": "Pause reminders",
        "pause_30": "Pause for 30 min",
        "pause_60": "Pause for 1 hour",
        "pause_120": "Pause for 2 hours",
        "pause_resume": "Resume reminders",
        "pause_msg": "Reminders paused for {n} min",
        "pause_resume_msg": "Reminders resumed",
        "menu_quiet": "Quiet hours...",
        "menu_quiet_on": "Enable quiet hours",
        "quiet_title": "Quiet hours",
        "quiet_start_label": "Start hour (0-23)",
        "quiet_end_label": "End hour (0-23)",
        "quiet_saved": "Quiet hours set:\n{s}:00 - {e}:00",
        "quiet_on_msg": "Quiet hours: ON",
        "quiet_off_msg": "Quiet hours: OFF",
        "menu_snooze": "Snooze duration...",
        "snooze_title": "Snooze",
        "snooze_label": "Snooze (minutes)",
        "snooze_saved": "Snooze set to {n} minutes",

        "ota_btn_cancel": "Cancel",
        "ota_cancelled": "Update download cancelled",
        "menu_quiet2": "Second quiet period...",
        "menu_quiet2_on": "Enable second quiet period",
        "quiet2_title": "Second quiet period",
        "quiet2_saved": "Second quiet period set:\n{s}:00 - {e}:00",
        "quiet2_on_msg": "Second quiet period: ON",
        "quiet2_off_msg": "Second quiet period: OFF",
        "menu_reset_pos": "Reset window position",
        "pos_reset_msg": "Window position reset",
        "menu_settings": "Settings...",
        "settings_hub_title": "Settings",
        "settings_hub_close": "Close",
        "settings_fallback_msg": "The app folder is not writable; settings will be saved to the user data folder (%LOCALAPPDATA%\\ClippyPet).",
        "tray_status_dnd": "Clippy Pet · Do Not Disturb",
        "tray_status_paused": "Clippy Pet · Reminders paused",
        "tray_status_clickthrough": "Clippy Pet · Click-through on (disable from tray menu)",
        "tray_status_hidden": "Clippy Pet · Hidden",
        "menu_sound_volume": "Volume",
        "menu_sound_custom": "Choose custom sound (WAV)…",
        "sound_custom": "Custom WAV",
        "menu_history": "Reminder history",
        # scheduled reminders
        "menu_schedules": "Schedules",
        "schedule_add_daily": "Add daily reminder…",
        "schedule_add_weekdays": "Add weekday reminder…",
        "schedule_add_weekend": "Add weekend reminder…",
        "schedule_manage": "Manage / delete",
        "schedule_clear_all": "Clear all schedules",
        "day_daily": "Daily",
        "day_weekdays": "Weekdays",
        "day_weekend": "Weekends",
        "day_short_0": "Mon", "day_short_1": "Tue", "day_short_2": "Wed",
        "day_short_3": "Thu", "day_short_4": "Fri", "day_short_5": "Sat",
        "day_short_6": "Sun",
        "schedule_ask_time": "Scheduled reminder — time",
        "schedule_time_label": "Time (HH:MM, e.g. 10:00 / 14:30)",
        "schedule_ask_text": "Scheduled reminder — message",
        "schedule_label": "Message",
        "schedule_bad_time": "Invalid time; use HH:MM (00:00–23:59)",
        "schedule_full": "Schedule limit reached (20)",
        "schedule_added": "Scheduled reminder added: {n} {text}",
        "schedule_removed": "Scheduled reminder removed",
        "schedule_cleared": "All schedules cleared",
        "schedule_default_text": "Time for a break!",
        "schedule_title": "Scheduled reminder",
        # health mode / eye rest
        "menu_health": "Health mode",
        "health_enable": "Enable health mode (water + exercise + eye rest)",
        "health_disable": "Disable health mode",
        "health_on_msg": "Health mode on: water 45m / exercise 60m / eye rest 20m",
        "health_off_msg": "Health mode off (water/exercise/eye rest disabled)",
        "menu_eye": "Eye rest (20-20-20)",
        "eye_title": "Eye rest",
        "eye_tips": [
            "Look 20 feet (about 6 m) away for 20 seconds and relax your eyes~",
            "20-20-20: look far for 20 s, blink and roll your shoulders~",
            "Your eyes need a break too: gaze out the window for 20 seconds~",
        ],
        "eye_on_msg": "Eye rest reminders enabled",
        "eye_off_msg": "Eye rest reminders disabled",
        "eye_settings_saved": "Eye rest interval: {n} min",
        "eye_snooze_msg": "Eye rest snoozed for {n} min",
        "eye_every": "Every {n} min",
        "menu_eye_interval": "Eye rest interval",
        # to-do list
        "menu_todos": "To-do list",
        "todo_add": "Add to-do…",
        "todo_add_title": "Add to-do",
        "todo_label": "To-do",
        "todo_added": "To-do added: {text}",
        "todo_done": "Done: {text}",
        "todo_reopened": "Reopened: {text}",
        "todo_cleared_done": "Completed to-dos cleared",
        "todo_cleared": "To-do list cleared",
        "todo_full": "To-do limit reached (50)",
        "todo_empty": "No to-dos yet; right-click To-do list → Add to-do",
        "todo_all_done": "All done — nice!",
        "todo_done_count": "({n} completed)",
        "todo_more": "…{n} more open",
        "todo_title": "To-do list",
        "todo_mark_done": "Complete: {text}",
        "todo_reopen_item": "Reopen: {text}",
        "todo_done_group": "Completed ({n})",
        "todo_clear_done_menu": "Clear completed",
        "todo_view": "View to-do list",
        "todo_clear_all": "Clear all to-dos",
        # bubble theme / phrase packs
        "menu_theme": "Bubble theme",
        "theme_classic": "Classic cream",
        "theme_dark": "Dark",
        "theme_light": "Light",
        "theme_set": "Bubble theme: {n}",
        "menu_reload_phrases": "Reload phrase packs",
        "phrases_reloaded": "Phrase packs reloaded ({n} overrides)",
        # action hotkeys
        "menu_action_hotkeys": "Action hotkeys",
        "menu_action_hotkey_on": "Enable action hotkeys (global)",
        "menu_action_hotkey_cfg": "Configure action hotkeys…",
        "menu_acthot_target": "{n}: {v}",
        "acthot_not_set": "not set",
        "acthot_pomo": "Start/stop Pomodoro",
        "acthot_mute": "Toggle sound",
        "acthot_dnd": "Toggle fullscreen DND",
        "acthot_screenshot": "Screenshot (Win+PrintScreen)",
        "acthot_lock": "Lock screen",
        "acthot_url": "Open URL",
        "acthot_app": "Open app/file",
        "acthot_script": "Run script",
        "acthot_title": "Action hotkey settings",
        "acthot_on_msg": "Action hotkeys enabled",
        "acthot_off_msg": "Action hotkeys disabled",
        "acthot_empty": "No action hotkeys configured yet; open Configure action hotkeys…",
        "acthot_btn_target": "Set target",
        "acthot_clear_hotkeys": "Clear hotkeys",
        "acthot_target_prefix": "Target: ",
        "acthot_target_unset": "not set (click Set target)",
        "acthot_hint": "Click Edit, then press a combo with Ctrl / Alt / Shift.\nSet URL, app, or script via Set target; actions do nothing without a target.",
        "acthot_hotkeys_cleared": "All action hotkeys cleared",
        "acthot_target_title_url": "Action hotkey — open URL",
        "acthot_target_title_app": "Action hotkey — open app/file",
        "acthot_target_title_script": "Action hotkey — run script",
        "acthot_url_label": "URL (http/https)",
        "acthot_app_label": "Full path to app or file",
        "acthot_script_label": "Script path (.bat/.cmd/.ps1)",
        "acthot_target_set": "Target set for {n}: {v}",
        "acthot_target_bad": "Invalid target: {err}",
        "acthot_script_bad_ext": "Scripts must be .bat / .cmd / .ps1",
        "acthot_target_warn": "Note: this hotkey will run a local script; only use trusted paths.",
        "acthot_no_target": "{n} has no target yet (Action hotkeys → set target)",
        "acthot_done_url": "Opened URL",
        "acthot_done_app": "Opened: {v}",
        "acthot_done_script": "Script started: {v}",
        "acthot_run_fail": "Action failed: {err}",
        "acthot_dnd_on": "Fullscreen DND on",
        "acthot_dnd_off": "Fullscreen DND off",
        "acthot_shot_done": "Screenshot hotkey sent (Win+PrintScreen)",
        "acthot_lock_sent": "Locking screen…",
        "sound_on_msg": "Sound on",
        "sound_off_msg": "Sound off",
        "menu_export_diag": "Export diagnostics…",
        "diag_exported": "Diagnostics exported: {path}",
        "diag_export_fail": "Diagnostics export failed: {err}",
        "history_title": "Recent reminders",
        "history_empty": "No reminder history yet",
        "settings_hotkeys": "Hotkeys...",
        "hotkey_title": "Hotkey settings",
        "hotkey_press": "Press the new combination (needs Ctrl/Shift/Alt)",
        "hotkey_unset": "Not set",
        "hotkey_btn_edit": "Edit",
        "hotkey_btn_reset": "Reset defaults",
        "hotkey_btn_close": "Close",
        "hotkey_need_mod": "A hotkey needs at least one of Ctrl / Shift / Alt",
        "hotkey_conflict": "Already used by {n}",
        "tray_toggle": "Show/hide Clippy",
        "clickthrough_on_msg": "Click-through enabled",
        "clickthrough_hint": "Click-through enabled.\nThe pet no longer receives clicks; disable it from the tray menu's \"Click-through mode\".",
        "clickthrough_off_msg": "Click-through disabled",
        "clickthrough_fail": "Could not toggle click-through (state unchanged)",
        "clickthrough_no_tray": "Tray icon unavailable; click-through was not enabled because it could not be turned off safely.",
        "menu_clickthrough": "Click-through mode",
        "mirror_label": "Mirror prefix (empty to clear)",
    },
}


def _scrub_symbols(s):
    """移除会被窗口/气泡字体渲染成方框的符号与 emoji。
    保留汉字、ASCII、中文标点；删除 U+2000-2BFF（⌨⚙⏱ 等）与 U+1F000+（emoji）。"""
    return "".join(c for c in s
                   if not (ord(c) >= 0x1F000 or 0x2000 <= ord(c) <= 0x2BFF))


# 加载后统一清洗全部文案（覆盖菜单、气泡、按钮等所有键，含列表）
TR = {lang: {_k: (_scrub_symbols(_v) if isinstance(_v, str)
                  else [_scrub_symbols(x) for x in _v]
                  if isinstance(_v, list) else _v)
              for _k, _v in tab.items()}
      for lang, tab in TR.items()}


# 官方 Clippy 动画名（clippyjs/clippy.js）
ANIM_IDLE = "Idle1_1"

# 语义 -> 官方动画
ACT = {
    "blink":    "IdleAtom",
    "water":    "Alert",
    "exercise": "GetAttention",
    "greet":    "Greeting",
    "wave":     "Wave",
    "pointdown": "GestureDown",
    "write":    "Writing",
    "think":    "Thinking",
    "nod":      "GestureDown",
    "surprise": "Alert",
    "sleep":    "IdleSnooze",
    "happy":    "Congratulate",
    "artsy":    "GetArtsy",
    "search":   "Searching",
    "print":    "Print",
    "save":     "Save",
    "lookup":   "LookUp",
    "lookdown": "LookDown",
    "lookleft": "LookLeft",
    "lookright": "LookRight",
    "hearing":  "Hearing_1",
    "mail":     "SendMail",
    "check":    "CheckingSomething",
    "processing": "Processing",
    "goodbye":  "GoodBye",
    "attention": "GetAttention",
    "trash":    "EmptyTrash",
    "greeting": "Greeting",
    "gestureleft": "GestureLeft",
    "gestureright": "GestureRight",
    "gestureup": "GestureUp",
    "lookupright": "LookUpRight",
    "lookupleft": "LookUpLeft",
    "lookdownleft": "LookDownLeft",
    "lookdownright": "LookDownRight",
}

# 表演动作子菜单项：(翻译key, 语义名)
PERFORM_ITEMS = [
    ("act_wave", "wave"), ("act_pointdown", "pointdown"), ("act_think", "think"),
    ("act_write", "write"), ("act_happy", "happy"), ("act_artsy", "artsy"),
    ("act_search", "search"), ("act_print", "print"), ("act_save", "save"),
    ("act_sleep", "sleep"), ("act_hearing", "hearing"),
    ("act_lookup", "lookup"), ("act_lookdown", "lookdown"),
    ("act_lookleft", "lookleft"), ("act_lookright", "lookright"),
    ("act_surprise", "surprise"),
    ("act_mail", "mail"),
    ("act_check", "check"), ("act_processing", "processing"),
    ("act_goodbye", "goodbye"),
    ("act_attention", "attention"), ("act_trash", "trash"),
    ("act_greeting", "greeting"),
    ("act_gestureleft", "gestureleft"), ("act_gestureright", "gestureright"),
    ("act_gestureup", "gestureup"),
    ("act_lookupright", "lookupright"), ("act_lookupleft", "lookupleft"),
    ("act_lookdownleft", "lookdownleft"), ("act_lookdownright", "lookdownright"),
]


AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "ClippyPet"


def _autostart_enabled():
    """读取注册表，判断开机自启动是否已启用。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
            winreg.QueryValueEx(k, AUTOSTART_NAME)
            return True
    except OSError:
        return False


def _set_autostart(on):
    """写/删注册表 Run 项。源码运行：pythonw <脚本>；
    打包版（frozen）：单 exe 自启直接指向 exe 本身
    （__file__ 在 onefile 里指向临时解压目录，不能用）。"""
    import sys
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY,
                        0, winreg.KEY_SET_VALUE) as k:
        if on:
            if getattr(sys, "frozen", False):
                cmd = '"%s"' % sys.executable
            else:
                pyw = os.path.join(os.path.dirname(sys.executable),
                                   "pythonw.exe")
                if not os.path.exists(pyw):
                    pyw = sys.executable      # 回退：无 pythonw 时用当前解释器
                cmd = '"%s" "%s"' % (pyw, os.path.abspath(__file__))
            winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, AUTOSTART_NAME)
            except FileNotFoundError:
                pass


class ClippyPet(ActionHotkeyMixin, ReminderMixin):
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Clippy Pet")
        self.root.overrideredirect(True)
        # 高 DPI：计算并同步主模块/气泡模块的 UI_SCALE（宠物帧尺寸也依赖它）
        _set_ui_scale_value(_set_ui_scale(self.root))

        # 加载持久化设置（在窗口属性、资源加载之前应用）
        _configure_logging()
        self._s = _load_settings()
        self.lang = self._s.get("lang", "zh")
        _apply_tr_overrides()
        _apply_phrase_overrides()
        self.zoom = self._s.get("zoom", ZOOM)
        self.pin_on = self._s.get("pin_on", True)   # 置顶（默认开）
        self.dnd_on = self._s.get("dnd_on", False)  # 全屏免打扰
        self.root.wm_attributes("-topmost", self.pin_on)
        self.skin = self._s.get("skin", "clippy")
        if self.skin not in [s[0] for s in SKINS]:
            self.skin = "clippy"
        if not self._skin_available(self.skin):
            # 单文件包未内置该皮肤且未下载过：回退默认皮肤（菜单可按需下载）
            _diag("SKIN-FALLBACK %s -> clippy" % self.skin)
            self.skin = "clippy"
        self._skin_switching = False   # 换肤过渡动画进行中
        self._pending_skin = None

        try:
            self._load_assets()
        except Exception as e:
            # 解包不完整（_MEI 缺素材）等场景：友好提示而非裸 traceback
            logger.exception("asset load failed: %s", e)
            _diag("ASSET-FAIL %s" % e)
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    0, "资源加载失败（解包不完整），无法启动。\n"
                       "请再启动一次重试；若仍失败，请从下载页重装。\n（%s）" % e,
                    "Clippy Pet", 0x10)
            except Exception:
                pass
            sys.exit(1)
        w, h = self.size

        try:
            self.root.wm_attributes("-transparentcolor", "magenta")
            self.root.configure(bg="magenta")
        except tk.TclError:
            self.root.configure(bg="magenta")

        self.canvas = tk.Canvas(self.root, width=w, height=h,
                                bg="magenta", highlightthickness=0, bd=0)
        self.canvas.pack()
        first = self.animations[self._idle_anim]["frames"][0]["f"]
        self._img_item = self.canvas.create_image(
            0, 0, anchor="nw", image=self._photo(first))

        # 状态
        self._drag = None
        self._quitting = False
        self.bubble = None
        self.water_enabled = self._s.get("water_enabled", True)
        self.exercise_enabled = self._s.get("exercise_enabled", True)
        self.water_interval = self._s.get(
            "water_interval_min", WATER_INTERVAL_MIN) * 60 * 1000
        self.exercise_interval = self._s.get(
            "exercise_interval_min", EXERCISE_INTERVAL_MIN) * 60 * 1000
        self.water_job = None
        self.exercise_job = None
        self.eye_enabled = bool(self._s.get("eye_enabled", False))
        self.eye_interval = self._s.get("eye_interval", 20) * 60 * 1000
        self.eye_job = None
        self.schedule_job = None
        self._schedule_due = None

        # 显示选项
        self._dnd_active = False    # 当前是否因全屏而隐藏
        self._dnd_job = None        # 全屏检测的 after 链（quit 时可取消）
        self._dnd_last_fg = None    # 上次检测的前台 (hwnd, rect) 缓存
        self._dnd_last_result = False
        self.autostart_on = _autostart_enabled()   # 开机自启动

        # 全局快捷键动画
        self.hotkey_on = self._s.get("hotkey_on", False)
        self.hotkey_map = {a: {"mods": list(v["mods"]), "key": v["key"]}
                           for a, v in DEFAULT_HOTKEYS.items()}
        saved_hk = self._s.get("hotkey_map")
        if isinstance(saved_hk, dict):
            for a, v in saved_hk.items():
                if a in self.hotkey_map and isinstance(v, dict) \
                        and v.get("key"):
                    self.hotkey_map[a] = {
                        "mods": list(v.get("mods", [])),
                        "key": str(v["key"]),
                    }
        self._hk_running = False
        self._hk_job = None
        self._hk_prev = {}
        self._hk_prev_act = {}
        self.action_hotkey_on = bool(self._s.get("action_hotkey_on", False))
        self.action_hotkey_map = {
            a: {"mods": list(v.get("mods", [])), "key": str(v["key"])}
            for a, v in (self._s.get("action_hotkey_map") or {}).items()
            if a in ACTION_HOTKEY_ACTIONS and isinstance(v, dict)
            and v.get("key")}
        self.action_targets = {
            a: str(v) for a, v in (self._s.get("action_targets") or {}).items()
            if a in ACTION_TARGET_ACTIONS and isinstance(v, str) and v}

        # 提示声音
        self.sound_on = self._s.get("sound_on", True)
        self.sound_choice = self._s.get("sound_choice", SOUND_DEFAULT)
        if self.sound_choice not in SOUND_KEYS and self.sound_choice != "custom":
            self.sound_choice = SOUND_DEFAULT
        self.sound_volume = self._s.get("sound_volume", 100)
        if type(self.sound_volume) is not int or not 10 <= self.sound_volume <= 100:
            self.sound_volume = 100
        self.custom_sound = self._s.get("custom_sound", "")
        self._history = list(self._s.get("history", []))
        self.bubble_theme = self._s.get("bubble_theme", "classic")
        if self.bubble_theme not in ("classic", "dark", "light"):
            self.bubble_theme = "classic"
        _bubble.set_bubble_theme(self.bubble_theme)
        self.schedules = [dict(s) for s in self._s.get("schedules", [])
                          if isinstance(s, dict)]
        self.todos = [dict(t) for t in self._s.get("todos", [])
                      if isinstance(t, dict)]

        # OTA 更新状态
        self.auto_check_update = self._s.get("auto_check_update", True)
        self.last_update_check = self._s.get("last_update_check", "")
        self.ota_dismissed = self._s.get("ota_dismissed", "")
        self._ota = None               # 最新 release 信息（发现新版本后填充）
        self._update_busy = False      # 检查/下载进行中（防重入）
        self._ota_downloading = False  # 下载进度轮询开关
        self._ota_job = None           # 自动检查 after 句柄
        self._ota_cancel_event = None  # 下载取消事件
        self._ota_pending = False      # 免打扰期间发现新版，待恢复后提示
        self._tray = None              # pystray 图标（可选）
        self._tray_q = queue.Queue()
        self._tray_hidden = False      # 托盘隐藏了宠物
        self._tray_badge = False       # 托盘更新角标
        self._tray_title = None
        self._tick_job = None          # 主循环 after 句柄
        self._tick_times = {}          # 各子任务上次执行时间
        self._session_q = queue.Queue()  # 锁屏/休眠/恢复事件
        self._session_locked = False
        self._session_suspend_ts = 0.0
        self._session_listener = None
        self._clickthrough_on = False  # 点击穿透模式
        self.update_mirror = self._s.get("update_mirror", "")
        self.update_check_hours = self._s.get("update_check_hours", 24)
        self._pending_skin_dl = ""
        self._skin_downloading = False
        self._hk_event_mode = False    # 快捷键事件驱动（RegisterHotKey）模式
        self._hk_queue = None
        self._hk_tid = None
        self._hk_hwnd = None
        self._hk_ids = {}

        # 提醒增强：安静时段 / 稍后提醒间隔 / 临时暂停（暂停仅本次会话有效）
        self.quiet_enabled = self._s.get("quiet_enabled", False)
        self.quiet_start = self._s.get("quiet_start", 22)
        self.quiet_end = self._s.get("quiet_end", 8)
        self.quiet2_enabled = self._s.get("quiet2_enabled", False)
        self.quiet2_start = self._s.get("quiet2_start", 12)
        self.quiet2_end = self._s.get("quiet2_end", 13)
        self.snooze_min = self._s.get("snooze_min", SNOOZE_MIN)
        self._reminders_paused_until = 0.0

        # 气泡优先级队列：高优先级提示不会被普通 toast 顶掉
        self._bubble_prio = 0
        self._bubble_queue = []
        self._say_swapping = False

        # 窗口位置持久化
        self.pos_x = self._s.get("pos_x")
        self.pos_y = self._s.get("pos_y")
        self._drag_moved = False

        # 动画状态机
        self._seq = None
        self._ai = 0
        self._cur = None          # 当前帧（含 branching/exitBranch）
        self._anim_name = None    # 当前动画名
        self._use_exit = False    # 当前动画 useExitBranching
        self._exiting = False
        self._loop = False
        self._on_done = None
        self._anim_priority = 0
        self._after_anim = None
        self._thumb_cache = {}     # 换肤菜单缩略图缓存（只生成一次）
        self._last_drawn = None    # 最近绘制到 Canvas 的帧 key（防重复重绘）
        self._cur_img = None       # 当前显示帧的引用（一次性动画不缓存也要保活）

        # 番茄钟
        self.pomo_work_min = self._s.get("pomo_work_min", POMO_WORK_MIN)
        self.pomo_break_min = self._s.get("pomo_break_min", POMO_BREAK_MIN)
        self.pomo_running = False
        self.pomo_phase = None
        self.pomo_end_ts = None
        self.pomo_job = None
        self.pomo_count = 0
        self._pomo_write_played = False

        self._place_window()
        self._bind_events()
        self._build_menu()
        self._start_loops()
        self._reschedule_all(first_run=True)
        self._start_hotkeys()
        self._listen_wake()
        self._listen_session()
        self._tray_init()
        self._start_main_tick()
        if self.dnd_on:
            self._check_fullscreen()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        if not os.path.exists(SETTINGS_FILE):
            self._save_settings()  # 首次运行：在 exe/脚本目录落地 settings.json（含迁移来的旧值）

    def _save_settings(self):
        """将当前设置写入 settings.json（临时文件+原子替换，避免写坏）。"""
        data = {
            "water_enabled": self.water_enabled,
            "water_interval_min": int(self.water_interval // 60000),
            "exercise_enabled": self.exercise_enabled,
            "exercise_interval_min": int(self.exercise_interval // 60000),
            "pomo_work_min": self.pomo_work_min,
            "pomo_break_min": self.pomo_break_min,
            "pin_on": self.pin_on,
            "dnd_on": self.dnd_on,
            "lang": self.lang,
            "skin": self.skin,
            "zoom": self.zoom,
            "hotkey_on": self.hotkey_on,
            "hotkey_map": self.hotkey_map,
            "sound_on": self.sound_on,
            "sound_choice": self.sound_choice,
            "sound_volume": getattr(self, "sound_volume", 100),
            "custom_sound": getattr(self, "custom_sound", ""),
            "history": list(getattr(self, "_history", [])),
            "bubble_theme": getattr(self, "bubble_theme", "classic"),
            "eye_enabled": bool(getattr(self, "eye_enabled", False)),
            "eye_interval": max(1, int(getattr(
                self, "eye_interval", 20 * 60000) // 60000)),
            "schedules": list(getattr(self, "schedules", [])),
            "todos": list(getattr(self, "todos", [])),
            "action_hotkey_on": bool(getattr(self, "action_hotkey_on", False)),
            "action_hotkey_map": dict(getattr(self, "action_hotkey_map", {})),
            "action_targets": dict(getattr(self, "action_targets", {})),
            "auto_check_update": self.auto_check_update,
            "last_update_check": self.last_update_check,
            "ota_dismissed": self.ota_dismissed,
            "update_mirror": self.update_mirror,
            "update_check_hours": self.update_check_hours,
            "quiet_enabled": self.quiet_enabled,
            "quiet_start": self.quiet_start,
            "quiet_end": self.quiet_end,
            "quiet2_enabled": self.quiet2_enabled,
            "quiet2_start": self.quiet2_start,
            "quiet2_end": self.quiet2_end,
            "snooze_min": self.snooze_min,
        }
        for _k in ("pos_x", "pos_y"):
            _v = getattr(self, _k, None)
            if type(_v) is int:
                data[_k] = _v
        targets = [SETTINGS_FILE]
        try:
            if (os.path.normcase(os.path.abspath(DEFAULT_SETTINGS_FILE))
                    != os.path.normcase(os.path.abspath(SETTINGS_FILE))):
                targets.append(DEFAULT_SETTINGS_FILE)
        except OSError:
            pass
        try:
            for target in targets:
                try:
                    _settings.write_settings(target, data)
                    if target != SETTINGS_FILE:
                        # exe 目录只读（如 Program Files）：退到用户数据目录并提示一次
                        _diag("SETTINGS-FALLBACK %s" % target)
                        self._notify_settings_fallback()
                    return True
                except OSError:
                    logger.exception("Cannot save settings: %s", target)
            return False
        finally:
            # 状态变化可能只更新了 Tk 变量（未重建 Tk 菜单），同步刷新托盘菜单
            refresh = getattr(self, "_refresh_tray_menu", None)
            if callable(refresh):
                refresh()

    def _notify_settings_fallback(self):
        if getattr(self, "_settings_fallback_notified", False):
            return
        self._settings_fallback_notified = True
        try:
            self.root.after(300, lambda: self.say(
                self.tr("settings_fallback_msg"), auto_hide_ms=8000))
        except Exception:
            pass

    def _play_sound(self, preview=False):
        """播放提示音；sound_on 关闭时静默（preview 除外）。异常回退系统提示音。"""
        if not preview and not self.sound_on:
            return
        try:
            if self.sound_choice == SOUND_BELL:
                self.root.bell()
                return
            import winsound
            if self.sound_choice == "custom":
                path = getattr(self, "custom_sound", "")
                if path and os.path.isfile(path):
                    winsound.PlaySound(path, winsound.SND_FILENAME
                                       | winsound.SND_ASYNC)
                    return
                logger.warning("Custom sound missing: %s", path)
                self.root.bell()
                return
            path = _ensure_sound_wav(self.sound_choice,
                                     getattr(self, "sound_volume", 100))
            if path:
                winsound.PlaySound(path,
                                   winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                self.root.bell()
        except Exception:
            logger.exception("Cannot play notification sound")
            try:
                self.root.bell()
            except Exception:
                pass

    def _toggle_sound(self):
        self.sound_on = self.sound_var.get()
        self._save_settings()
        if self.sound_on:
            self._play_sound(preview=True)   # 开启时立即试听

    def _pick_sound(self, key):
        self.sound_choice = key
        self.sound_choice_var.set(key)
        self._save_settings()
        self._play_sound(preview=True)       # 切换时试听

    def _set_sound_volume(self, vol):
        try:
            vol = int(vol)
        except (TypeError, ValueError):
            return
        self.sound_volume = max(10, min(100, vol))
        self._save_settings()
        self._play_sound(preview=True)

    def _pick_custom_sound(self):
        """选择自定义 WAV 提示音；取消时回滚单选项。"""
        from tkinter import filedialog
        try:
            path = filedialog.askopenfilename(
                title=self.tr("menu_sound_custom"),
                filetypes=[("WAV", "*.wav")])
        except Exception:
            path = ""
        if not path:
            if hasattr(self, "sound_choice_var"):
                self.sound_choice_var.set(self.sound_choice)
            return
        self.custom_sound = path
        self.sound_choice = "custom"
        if hasattr(self, "sound_choice_var"):
            self.sound_choice_var.set("custom")
        self._save_settings()
        self._play_sound(preview=True)

    def _set_bubble_theme(self, name):
        """切换气泡主题：保存并重建菜单；已有气泡按旧主题收起。"""
        self.bubble_theme = _bubble.set_bubble_theme(name)
        self._save_settings()
        if self.bubble is not None:
            self._say_swapping = True
            try:
                self.bubble.hide()
            except Exception:
                pass
            finally:
                self._say_swapping = False
            self.bubble = None
        self._build_menu()
        self.say(self.tr("theme_set",
                         n=self.tr("theme_" + self.bubble_theme)),
                 auto_hide_ms=3000)

    def _reload_phrase_packs(self):
        """重载 phrases_<lang>.json 台词包（恢复内置后再应用文件覆盖）。"""
        n = _apply_phrase_overrides(force=True)
        self._save_settings()
        self.say(self.tr("phrases_reloaded", n=n), auto_hide_ms=4000)

    def _toggle_pin(self):
        """显示在最前开关：控制 clippy 主窗口置顶。"""
        self.pin_on = self.pin_var.get()
        try:
            self.root.wm_attributes("-topmost", self.pin_on)
        except tk.TclError:
            pass
        self._save_settings()

    def _toggle_autostart(self):
        """开机自启动开关：写/删 HKCU 注册表 Run 项（用户级，免管理员）。"""
        desired = bool(self.auto_var.get())
        try:
            _set_autostart(desired)
            self.autostart_on = desired
        except Exception as e:
            self.auto_var.set(self.autostart_on)   # 失败回滚勾选状态
            self.say("%s: %s" % (self.tr("menu_auto"), e), auto_hide_ms=4000)
        refresh = getattr(self, "_refresh_tray_menu", None)
        if callable(refresh):
            refresh()

    # ---------- 全局快捷键动画 ----------
    def _stop_hotkey_poll(self):
        self._hk_running = False
        if self._hk_job is not None:
            self.root.after_cancel(self._hk_job)
            self._hk_job = None
        self._hk_prev.clear()
        if hasattr(self, "_hk_prev_act"):
            self._hk_prev_act.clear()
        if getattr(self, "_hk_event_mode", False):
            self._hk_event_mode = False
            try:
                import ctypes
                user32 = ctypes.windll.user32
                hwnd = getattr(self, "_hk_hwnd", None)
                if hwnd:
                    # WM_CLOSE → DefWindowProc 销毁窗口 → WM_DESTROY → 退出消息循环
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)
                else:
                    tid = getattr(self, "_hk_tid", None)
                    if tid:
                        user32.PostThreadMessageW(tid, 0x0012, 0, 0)
            except Exception:
                pass
            self._hk_tid = None
            self._hk_hwnd = None
            self._hk_ids = {}
            self._hk_queue = None

    def _start_hotkey_poll(self):
        """Short, non-blocking polling on the Tk thread; disabled means no timer."""
        self._stop_hotkey_poll()
        if (self.hotkey_on or getattr(self, "action_hotkey_on", False)) \
                and not self._quitting:
            self._hk_running = True
            self._hk_job = self.root.after(HOTKEY_POLL_MS, self._hk_loop)

    def _hk_loop(self):
        self._hk_job = None
        if (not self._hk_running or self._quitting
                or not (self.hotkey_on
                        or getattr(self, "action_hotkey_on", False))):
            return
        try:
            self._hk_tick()
        except Exception:
            logger.exception("Hotkey polling failed; disabling poll until re-enabled")
            self._stop_hotkey_poll()
            return
        if self._hk_running:
            self._hk_job = self.root.after(HOTKEY_POLL_MS, self._hk_loop)

    def _hk_tick(self):
        if (not (self.hotkey_on or getattr(self, "action_hotkey_on", False))
                or self._quitting):
            return
        import ctypes
        user32 = ctypes.windll.user32
        mods_now = {
            "Ctrl": bool(user32.GetAsyncKeyState(0x11) & 0x8000),
            "Shift": bool(user32.GetAsyncKeyState(0x10) & 0x8000),
            "Alt": bool(user32.GetAsyncKeyState(0x12) & 0x8000),
        }
        if self.hotkey_on:
            actions = []
            for action, combo in self.hotkey_map.items():
                vk = self._key_vk(combo.get("key", ""))
                pressed = bool(vk and user32.GetAsyncKeyState(vk) & 0x8000)
                matched = pressed and all(
                    (m in combo.get("mods", [])) == mods_now[m]
                    for m in HK_MOD_KEYS)
                previous = self._hk_prev.get(action, False)
                self._hk_prev[action] = matched  # reset even when modifiers differ
                if matched and not previous:
                    actions.append(action)
            for action in actions:
                self._hk_fire(action)  # already on the main thread
        if getattr(self, "action_hotkey_on", False):
            act_actions = []
            prev_act = getattr(self, "_hk_prev_act", None)
            if prev_act is None:
                prev_act = self._hk_prev_act = {}
            for action, combo in self.action_hotkey_map.items():
                vk = self._key_vk(combo.get("key", ""))
                pressed = bool(vk and user32.GetAsyncKeyState(vk) & 0x8000)
                matched = pressed and all(
                    (m in combo.get("mods", [])) == mods_now[m]
                    for m in HK_MOD_KEYS)
                previous = prev_act.get(action, False)
                prev_act[action] = matched
                if matched and not previous:
                    act_actions.append(action)
            for action in act_actions:
                self._hk_fire("act:" + action)

    @staticmethod
    def _key_vk(key):
        """Tk keysym -> Windows 虚拟键码。"""
        k = str(key).lower()
        if len(k) == 1 and k.isalnum():
            return ord(k.upper())
        special = {"delete": 0x2E, "space": 0x20, "return": 0x0D,
                   "tab": 0x09, "left": 0x25, "up": 0x26, "right": 0x27,
                   "down": 0x28, "home": 0x24, "end": 0x23, "prior": 0x21,
                   "next": 0x22, "insert": 0x2D, "backspace": 0x08,
                   "escape": 0x1B}
        if k in special:
            return special[k]
        if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
            return 0x70 + int(k[1:]) - 1
        return 0

    def _hk_fire(self, action):
        """主线程内执行：非空闲/免打扰/已退出时不打断。"""
        if isinstance(action, str) and action.startswith("act:"):
            if self._quitting or not getattr(self, "action_hotkey_on", False):
                return
            self._run_action_hotkey(action[4:])
            return
        if self._quitting or not self.hotkey_on:
            return
        if self._dnd_active:
            return
        if not self._is_idle():
            return
        self.play_semantic(action, on_done=self._idle_next)

    # ---------- 快捷键：事件驱动（RegisterHotKey），失败回退轮询 ----------
    def _start_hotkeys(self):
        self._stop_hotkey_poll()
        if not (self.hotkey_on or getattr(self, "action_hotkey_on", False)):
            self._hk_event_mode = False
            return
        if self._start_hotkey_event_thread():
            self._hk_event_mode = True
            self._hk_event_pump()
        else:
            self._hk_event_mode = False
            self._start_hotkey_poll()

    def _hk_wndproc_cb(self, hwnd, msg, wp, lp):
        import ctypes
        user32 = ctypes.windll.user32
        if msg == 0x0312:                      # WM_HOTKEY
            action = self._hk_ids.get(int(wp) & 0xFFFF)
            if action and self._hk_queue is not None:
                self._hk_queue.put(action)
            return 0
        if msg == 0x0002:                      # WM_DESTROY
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _start_hotkey_event_thread(self):
        """消息线程内 RegisterHotKey + GetMessage；任何一步失败返回 False 回退轮询。"""
        if (sys.platform != "win32" or self._quitting
                or not (self.hotkey_on
                        or getattr(self, "action_hotkey_on", False))):
            return False
        try:
            import ctypes
            import threading
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.RegisterClassExW.restype = ctypes.c_uint
            user32.RegisterClassExW.argtypes = [ctypes.c_void_p]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.CreateWindowExW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p,
                                               ctypes.c_wchar_p, ctypes.c_uint,
                                               ctypes.c_int, ctypes.c_int,
                                               ctypes.c_int, ctypes.c_int,
                                               ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_void_p]
            user32.RegisterHotKey.restype = ctypes.c_int
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                              ctypes.c_uint, ctypes.c_uint]
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),
                                           wintypes.HWND, ctypes.c_uint,
                                           ctypes.c_uint]
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND,
                                         ctypes.c_uint, wintypes.WPARAM,
                                         wintypes.LPARAM)

            class WNDCLASSEXW(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("style", ctypes.c_uint),
                            ("lpfnWndProc", WNDPROC),
                            ("cbClsExtra", ctypes.c_int),
                            ("cbWndExtra", ctypes.c_int),
                            ("hInstance", ctypes.c_void_p),
                            ("hIcon", ctypes.c_void_p),
                            ("hIconSm", ctypes.c_void_p),
                            ("hCursor", ctypes.c_void_p),
                            ("hbrBackground", ctypes.c_void_p),
                            ("lpszMenuName", ctypes.c_wchar_p),
                            ("lpszClassName", ctypes.c_wchar_p)]

            self._hk_proc = WNDPROC(self._hk_wndproc_cb)   # 持引用防 GC
            cls = WNDCLASSEXW()
            cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
            cls.lpfnWndProc = self._hk_proc
            cls.hInstance = user32.GetModuleHandleW(None)
            cls.lpszClassName = "ClippyPetHotkeyWin"
            # 类可能已注册（切换热键/重新启用时）：忽略结果，以 CreateWindowExW 为准
            user32.RegisterClassExW(ctypes.byref(cls))
            hwnd = user32.CreateWindowExW(0, cls.lpszClassName, None, 0,
                                          0, 0, 0, 0, ctypes.c_void_p(-3),
                                          None, cls.hInstance, None)
            if not hwnd:
                return False
            self._hk_hwnd = hwnd
            self._hk_ids = {}
            self._hk_queue = queue.Queue()
            ready = threading.Event()
            ok = {"v": False}

            def main():
                try:
                    hid = 0
                    if self.hotkey_on:
                        for action, combo in self.hotkey_map.items():
                            vk = self._key_vk(combo.get("key", ""))
                            if not vk:
                                continue
                            hid += 1
                            if user32.RegisterHotKey(
                                    hwnd, hid,
                                    _hotkey_mod_flags(combo.get("mods")), vk):
                                self._hk_ids[hid] = action
                    if getattr(self, "action_hotkey_on", False):
                        amap = getattr(self, "action_hotkey_map", {}) or {}
                        for action in ACTION_HOTKEY_ACTIONS:
                            combo = amap.get(action)
                            if not isinstance(combo, dict):
                                continue
                            vk = self._key_vk(combo.get("key", ""))
                            if not vk:
                                continue
                            hid += 1
                            if user32.RegisterHotKey(
                                    hwnd, hid,
                                    _hotkey_mod_flags(combo.get("mods")), vk):
                                self._hk_ids[hid] = "act:" + action
                    ok["v"] = bool(self._hk_ids)
                except Exception:
                    logger.exception("hotkey registration failed")
                finally:
                    ready.set()
                try:
                    msg = wintypes.MSG()
                    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                        user32.TranslateMessage(ctypes.byref(msg))
                        user32.DispatchMessageW(ctypes.byref(msg))
                except Exception:
                    logger.exception("hotkey message loop failed")

            th = threading.Thread(target=main, daemon=True)
            th.start()
            ready.wait(3.0)
            if not ok["v"]:
                user32.DestroyWindow(hwnd)
                self._hk_hwnd = None
                return False
            self._hk_tid = user32.GetWindowThreadProcessId(hwnd, None)
            _diag("HOTKEY-EVENT-START ids=%s" % sorted(self._hk_ids.values()))
            return True
        except Exception:
            logger.exception("hotkey event mode unavailable; using poll")
            return False

    def _hk_event_pump(self):
        if not self._hk_event_mode or self._quitting:
            return
        try:
            while True:
                action = self._hk_queue.get_nowait()
                if action:
                    self._hk_fire(action)
        except queue.Empty:
            pass
        except Exception:
            logger.exception("hotkey pump failed; falling back to poll")
            self._hk_event_mode = False
            self._stop_hotkey_poll()
            self._start_hotkey_poll()
            return

    def _toggle_hotkey(self):
        self.hotkey_on = self.hotkey_var.get()
        self._start_hotkeys()
        self._save_settings()
        if self.hotkey_on:
            self.say(self.tr("hotkey_on_msg"), auto_hide_ms=3000)
        else:
            self.say(self.tr("hotkey_off_msg"), auto_hide_ms=3000)

    def _hotkey_settings(self, from_menu=False):
        """快捷键映射编辑：统一气泡窗口，与其余设置界面风格一致。"""
        holder = {"dlg": None}

        def apply_hotkeys():
            self._save_settings()
            if self.hotkey_on:
                self._start_hotkeys()

        def on_change(action, mods, key):
            other = _hotkey_conflict(self.hotkey_map, action, mods, key)
            if other:
                msg = self.tr("hotkey_conflict",
                              n=self.tr("act_" + other))
                dlg = holder["dlg"]
                if dlg is not None:
                    # 在快捷键气泡内显示冲突，不再用 OTA 气泡顶掉设置窗口
                    dlg._set_status(msg)
                else:
                    self._ota_say(msg, auto_hide_ms=4000)
                return False
            self.hotkey_map[action] = {"mods": mods, "key": key}
            apply_hotkeys()
            return True

        def reset_defaults():
            self.hotkey_map = {a: {"mods": list(v["mods"]), "key": v["key"]}
                               for a, v in DEFAULT_HOTKEYS.items()}
            apply_hotkeys()

        def on_close():
            if from_menu:
                self._return_to_settings()

        labels = {a: self.tr("act_" + a) for a in HOTKEY_ACTIONS}
        texts = {
            "title": self.tr("hotkey_title"),
            "reset": self.tr("hotkey_btn_reset"),
            "close": self.tr("hotkey_btn_close"),
            "edit": self.tr("hotkey_btn_edit"),
            "press": self.tr("hotkey_press"),
            "need_mod": self.tr("hotkey_need_mod"),
        }
        try:
            dlg = BubbleHotkeys(
                self.root, texts["title"], HOTKEY_ACTIONS, labels,
                 self.hotkey_map,
                 (self.root.winfo_rootx(), self.root.winfo_rooty()),
                 texts, on_change, on_close, on_reset=reset_defaults,
                 hide_cb=self._clear_bubble)
        except Exception:
            logger.exception("hotkey bubble failed")
            return
        holder["dlg"] = dlg
        self._track_bubble(dlg, from_menu)

    # ---------- 全屏免打扰 ----------
    def _toggle_dnd(self):
        """全屏免打扰开关：启用后轮询前台窗口，检测到全屏应用
        （视频/游戏/演示）时隐藏 clippy 并静默提醒，退出全屏自动恢复。"""
        self.dnd_on = self.dnd_var.get()
        if self.dnd_on:
            self._check_fullscreen()
        else:
            # 关闭免打扰时取消已排程的检测链，避免退出/切换后仍被轮询
            if self._dnd_job:
                try:
                    self.root.after_cancel(self._dnd_job)
                except Exception:
                    pass
                self._dnd_job = None
            self._dnd_restore()
        self._save_settings()

    def _check_fullscreen(self):
        """检测一次全屏状态（由主循环按 3s 间隔调用）。"""
        try:
            if self.dnd_on:
                if self._is_fullscreen():
                    if not self._dnd_active:
                        self._dnd_active = True
                        self._pause_animation()
                        if self.bubble is not None:
                            try:
                                self.bubble.hide()
                            except Exception:
                                logger.exception("hide bubble on dnd failed")
                                self.bubble = None
                        try:
                            # 全屏免打扰优先于「显示在最前」：
                            # 检测到全屏时先取消置顶再隐藏，避免置顶
                            # 窗口残留覆盖在全屏应用之上。
                            self.root.wm_attributes("-topmost", False)
                        except tk.TclError:
                            pass
                        try:
                            self.root.withdraw()
                        except tk.TclError:
                            pass
                else:
                    self._dnd_restore()
            else:
                self._dnd_restore()
        except Exception:
            logger.exception("fullscreen check failed")

    def _dnd_restore(self):
        if self._dnd_active:
            self._dnd_active = False
            if not getattr(self, "_tray_hidden", False):
                try:
                    self.root.deiconify()
                except tk.TclError:
                    return
                # deiconify 是异步重映射：立即设置 -topmost 可能被映射过程
                # 覆盖且此后不再重设（_dnd_active 已 False），导致置顶永久
                # 丢失。延迟到重映射完成后重设窗口属性。
                self.root.after(50, self._dnd_apply_attrs)
            if not self._quitting:
                if self._seq is not None:
                    self._step()
                else:
                    self._idle_next()
                self.root.after(300, self._drain_bubbles)
                self.root.after(350, self._flush_pending_ota)

    def _dnd_apply_attrs(self):
        try:
            self.root.update_idletasks()
            self.root.wm_attributes("-topmost", self.pin_on)
            try:
                self.root.wm_attributes("-transparentcolor", "magenta")
            except tk.TclError:
                pass
        except tk.TclError:
            pass

    @staticmethod
    def _rect_covers_monitor(rl, rt, rr, rb, ml, mt, mr, mb, tol=4):
        """纯几何判定：矩形是否覆盖显示器整屏区域（容差内允许阴影/不可见边框外扩）。"""
        mw = mr - ml
        mh = mb - mt
        return (rr - rl >= mw - tol and rb - rt >= mh - tol
                and rl <= ml + tol and rt <= mt + tol)

    @staticmethod
    def _hwnd_is_fullscreen(hwnd):
        """判定指定窗口是否处于真全屏（覆盖整块显示器，非最大化窗口）。

        判定要点（逐条对应一类历史误判）：
        1) 桌面壳层（Progman/WorkerW）与任务栏不算全屏应用；
        2) 不可见/最小化窗口（-32000 偏移的隐藏全屏窗）不参与判定；
        3) 带 WS_MAXIMIZE 的窗口一律不算真全屏：用户/应用最大化窗口
           时 Windows 置该位；真全屏（游戏独占/无边框、浏览器 F11、
           播放器全屏）都是把窗口改为整屏尺寸、不置 maximize 位。
           旧规则只排除「最大化+带标题栏/可调边框」，无边框最大化
           窗口（Discord 等 Electron 应用）在任务栏自动隐藏时可视
           矩形恰等于整屏 → 非全屏误隐藏；
        4) 用 DwmGetWindowAttribute 取真实可视矩形（剔除阴影/边框），
           以窗口所在显示器整屏区域作比较，并校验位置从显示器左上角
           开始，支持多显示器。
        """
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32

            if not hwnd:
                return False
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
                return False  # 桌面/任务栏不是全屏应用

            # 取根窗口：避免浮动子层（如 CEF-OSC-WIDGET）干扰判定
            user32.GetAncestor.restype = wintypes.HWND  # 防 64 位截断
            root = user32.GetAncestor(hwnd, 2)  # GA_ROOT

            # 不可见/最小化窗口不参与判定：隐藏的全屏窗口、最小化的
            # 全屏游戏（其矩形位置为 -32000 且尺寸等于屏幕）都会导致
            # 非全屏状态下的误隐藏。
            if not user32.IsWindowVisible(root):
                return False
            if user32.IsIconic(root):
                return False

            # 「最大化」一律不算真全屏（见 docstring 第 3 条）：真全屏
            # 不置 WS_MAXIMIZE 位，只有最大化操作才置位。
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            style = user32.GetWindowLongPtrW(root, -16)  # GWL_STYLE
            WS_MAXIMIZE = 0x01000000
            if style & WS_MAXIMIZE:
                return False

            # 真实可视矩形（DWM 扩展边框，剔除阴影外框）
            rect = wintypes.RECT()
            hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
                root, 9, ctypes.byref(rect), ctypes.sizeof(rect))
            if hr != 0:
                # 独占全屏/DWM 不可用等场景：回退 GetWindowRect
                # （阴影外框对判定无碍：全屏窗口仍覆盖整屏）
                if not user32.GetWindowRect(root, ctypes.byref(rect)):
                    return False

            # 窗口所在显示器的整屏区域（含任务栏）
            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]
            user32.MonitorFromWindow.restype = wintypes.HMONITOR
            mon = user32.MonitorFromWindow(
                root, 2)  # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            if not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                return False
            m = mi.rcMonitor
            return ClippyPet._rect_covers_monitor(
                rect.left, rect.top, rect.right, rect.bottom,
                m.left, m.top, m.right, m.bottom)
        except Exception:
            return False

    def _is_fullscreen(self):
        """检测当前是否有真全屏窗口。

        不能只信 GetForegroundWindow：clippy 置顶后用户点击/拖拽过它，
        前台句柄会一直停在 clippy 自己身上，导致全屏应用漏判——
        「显示在最前」+「全屏免打扰」同开时失效。因此前台属于本进程
        （宠物/气泡/设置窗/注入的 IME 窗）时改为遍历 Z 序顶层窗口。

        本进程窗口识别用「窗口所属进程 == 自身 PID」：旧实现拿
        winfo_id() 与 GetForegroundWindow() 比较，但 winfo_id() 返回的
        是 Tk 内部窗口 ID 而非真实 HWND（实测 0xe1536，真实 TkTopLevel
        的 HWND 是 0x1c40ff4），永远不相等 → 「前台是 clippy」分支形同
        虚设，置顶点开宠物后全屏应用被持续漏判。

        遍历规则（Z 序自上而下，跳过本进程窗口、驻留/壳层类、不可见/
        最小化与过小辅助窗口）：
        1) 第一个「覆盖整屏」的窗口 → 用户正处在全屏应用中（True）；
        2) 第一个「非置顶」的有意义窗口 → 用户实际在用的窗口，它的
           全屏状态即答案（通常为 False）；
        3) 置顶但不覆盖整屏 → 视为叠加层（Discord/Steam 覆盖层、输入法
           候选窗、通知等），跳过后继续往下找，全屏判定不再被叠加层截断。
        """
        import ctypes
        from ctypes import wintypes
        try:
            user32 = ctypes.windll.user32
            # 64 位系统 HWND 是 64 位指针，默认 c_int restype 会截断高位
            user32.GetForegroundWindow.restype = wintypes.HWND
            user32.GetWindow.restype = wintypes.HWND
            user32.GetTopWindow.restype = wintypes.HWND
            user32.GetAncestor.restype = wintypes.HWND
            my_pid = ctypes.windll.kernel32.GetCurrentProcessId()

            fg = user32.GetForegroundWindow()
            if fg and self._hwnd_pid(fg) != my_pid:
                # 前台快速变化检测：前台句柄与矩形均未变 → 结果不变，
                # 跳过 DWM/显示器查询（消除每 2 秒轮询的 Win32 开销）。
                fr = wintypes.RECT()
                if user32.GetWindowRect(fg, ctypes.byref(fr)):
                    key = (fg, fr.left, fr.top, fr.right, fr.bottom)
                    if key == self._dnd_last_fg:
                        return self._dnd_last_result
                    self._dnd_last_fg = key
                    result = self._hwnd_is_fullscreen(fg)
                    self._dnd_last_result = result
                    return result
                return False
            # 前台是本进程窗口（或不可用）：遍历 Z 序顶层窗口。
            # 注意不能 GetWindow(NULL, GW_HWNDFIRST)——hWnd 为 NULL 时
            # 该调用行为未定义（实测返回 0）；须用 GetTopWindow(NULL)
            # 取 Z 序最顶顶层窗口作起点。
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            WS_EX_TOPMOST = 0x00000008
            h = user32.GetTopWindow(None)
            while h:
                if (self._hwnd_pid(h) != my_pid
                        and not self._is_resident_class(h)):
                    root = user32.GetAncestor(h, 2)
                    if (user32.IsWindowVisible(root)
                            and not user32.IsIconic(root)):
                        # 跳过系统常驻的极小辅助窗口（IME、GDI Hook、
                        # ThumbnailDeviceHelper 等 1x1 可见窗口）。
                        rr = wintypes.RECT()
                        if user32.GetWindowRect(root, ctypes.byref(rr)):
                            w = rr.right - rr.left
                            hh = rr.bottom - rr.top
                            if w >= 100 and hh >= 60:
                                # 覆盖整屏 → 用户正处在全屏应用中
                                if self._hwnd_is_fullscreen(h):
                                    return True
                                # 非置顶 → 用户实际在用的窗口，
                                # 它不是全屏即答案是否
                                ex = user32.GetWindowLongPtrW(
                                    root, -20)  # GWL_EXSTYLE
                                if not (ex & WS_EX_TOPMOST):
                                    return False
                                # 置顶但不全屏 → 叠加层，继续往下找
                h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
            return False
        except Exception:
            return False

    @staticmethod
    def _hwnd_pid(hwnd):
        """窗口所属进程 ID；句柄无效或调用失败返回 0。"""
        try:
            import ctypes
            from ctypes import wintypes
            fn = ctypes.windll.user32.GetWindowThreadProcessId
            fn.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            pid = wintypes.DWORD()
            if not fn(hwnd, ctypes.byref(pid)):
                return 0
            return pid.value
        except Exception:
            return 0

    @staticmethod
    def _is_resident_class(hwnd):
        """判断窗口是否属于驻留/叠加类（遍历时需跳过）。"""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            return cls.value in (
                "CEF-OSC-WIDGET",                 # Chromium 屏幕控件层
                "Windows.UI.Core.CoreWindow",     # UWP 容器（非全屏也常见）
                "Progman", "WorkerW", "Shell_TrayWnd",
            )
        except Exception:
            return False

    # ---------- 语言 ----------
    def tr(self, key, **kw):
        s = TR[self.lang].get(key, key)
        if kw:
            try:
                s = s.format(**kw)
            except (KeyError, IndexError):
                pass
        return s

    def _toggle_lang(self):
        self.lang = "en" if self.lang == "zh" else "zh"
        if self.bubble is not None:
            try:
                self.bubble.hide()
            except Exception:
                pass
            self.bubble = None
        self._build_menu()
        self.say(self.tr("lang_switched"), auto_hide_ms=3500)
        self._save_settings()

    # ---------- 资源加载 ----------
    def _fix_edges(self, im):
        """平滑边缘（抗锯齿，配合色键透明）：
        1) 用 RGBa 中间模式缩放，避免半透明边缘颜色被稀释产生色偏；
        2) 对 alpha 轻高斯模糊以柔化硬边台阶、减少单像素锯齿/断点；
        3) 用较低阈值二值化 alpha（色键窗口只支持 1-bit 透明）。
        """
        if _is_green_screen(im):
            im = _remove_green_fringe(im)
        # 目标帧尺寸 = 用户缩放档位 × 系统 DPI：zoom==1 但高 DPI 时也要放大
        if im.size != self.size:
            im = im.convert("RGBa").resize(self.size, Image.LANCZOS)
            im = im.convert("RGBA")
        alpha = im.getchannel("A")
        # 平滑 alpha：消除放大后硬边/单像素毛刺，使轮廓更连续
        alpha = alpha.filter(ImageFilter.GaussianBlur(1.0))
        alpha = alpha.point(lambda v: 255 if v >= 70 else 0)
        im.putalpha(alpha)
        return im

    def _load_assets(self):
        """按当前皮肤加载动画定义并解析语义映射（皮肤自适应）。"""
        sdir = _resolve_skin_dir(self.skin)
        with open(os.path.join(sdir, "animations.json"),
                  encoding="utf-8") as fp:
            data = json.load(fp)
        self.animations = data["animations"]
        fw, fh = data["framesize"]
        self.fw, self.fh = fw, fh
        self.size = _pet_pixel_size(fw, fh, self.zoom)
        self.frames_dir = os.path.join(sdir, "frames")
        # 待机动画：优先官方 Idle1_1，其次任意 Idle*，最后任意动画
        self._idle_anims = [n for n in self.animations
                            if n.startswith("Idle")]
        if ANIM_IDLE in self.animations:
            self._idle_anim = ANIM_IDLE
        elif self._idle_anims:
            self._idle_anim = self._idle_anims[0]
        else:
            self._idle_anim = next(iter(self.animations))
        # 语义 -> 动画：按候选优先级解析，全缺失则回退待机
        self.act = {}
        for sem, base in ACT.items():
            for cand in SEM_ALT.get(sem, []) + [base]:
                if cand in self.animations:
                    self.act[sem] = cand
                    break
            else:
                self.act[sem] = None
        self._rebuild_cache()

    def _rebuild_cache(self):
        """惰性帧缓存：仅清空缓存并重建空帧占位。
        帧图按需加载（_photo 懒加载），不再启动时一次性加载
        全部数百帧 → 大幅降低内存占用与启动 IO。
        缩放/换肤后调用（self.size / self.frames_dir 已更新）。"""
        self._cache = collections.OrderedDict()
        frame_bytes = max(1, self.size[0] * self.size[1] * 4)
        self._cache_limit = max(1, min(MAX_FRAME_CACHE, FRAME_CACHE_BUDGET // frame_bytes))
        self._last_drawn = None   # 缓存已重建（缩放/换肤），强制下一帧重绘
        # 空帧占位（官方 images=[] 时显示空白）
        blank = Image.new("RGBA", self.size, (0, 0, 0, 0))
        self._blank_img = ImageTk.PhotoImage(blank)

    def _photo(self, key, cache=True):
        """惰性获取帧图：未缓存则从磁盘加载并缩放后缓存。
        LRU 同时受 64 MiB 像素预算和 MAX_FRAME_CACHE 限制；
        放大图片时自动降低帧数，Tk 元数据和临时图片不计入预算。
        cache=False 用于一次性动画（Greeting/GoodBye），避免污染缓存。"""
        im = self._cache.get(key)
        if im is not None:
            self._cache.move_to_end(key)   # 标记最近使用
            self._cache_hits = getattr(self, "_cache_hits", 0) + 1
            return im
        self._cache_misses = getattr(self, "_cache_misses", 0) + 1
        try:
            p = os.path.join(self.frames_dir, key + ".png")
            with Image.open(p) as source:
                img = source.convert("RGBA")
            im = ImageTk.PhotoImage(self._fix_edges(img))
        except (OSError, ValueError):
            logger.exception("Cannot load animation frame: %s", p)
            im = self._blank_img
        if cache:
            self._cache[key] = im
            if len(self._cache) > self._cache_limit:
                self._cache.popitem(last=False)   # 淘汰最久未用
        return im

    # ---------- 动画引擎（官方 Animator branching 逻辑） ----------
    def _pause_animation(self):
        if self._after_anim is not None:
            self.root.after_cancel(self._after_anim)
            self._after_anim = None

    def play(self, action, loop=False, on_done=None, speed=1.0, full=False, priority=0):
        """action 为官方动画名；loop=True 无回调时循环；on_done 播完后回调。
        完整支持官方 branching（随机分支跳转）与 exitBranch。
        speed>1 放慢帧时长；full=True 表示完整动画（进入/退出/换肤），
        豁免超时保险截断（ATCH 极长兜底仍保留）。"""
        if (priority < self._anim_priority or
                (self._quitting and priority < 20)):
            return False
        if action not in self.animations:
            return False
        self._anim_priority = priority
        if self._after_anim:
            try:
                self.root.after_cancel(self._after_anim)
            except Exception:
                pass
            self._after_anim = None
        self._anim_name = action
        self._seq = self.animations[action]["frames"]
        self._use_exit = self.animations[action]["useExitBranching"]
        self._ai = 0
        self._cur = None
        self._exiting = False
        self._steps = 0
        self._anim_ms = 0
        self._exit_steps = 0
        self._anim_speed = speed
        self._full_anim = full
        self._loop = loop
        self._on_done = on_done
        self._step()
        return True

    def play_semantic(self, name, loop=False, on_done=None, full=False, priority=0):
        """按语义名播放（见 ACT/SEM_ALT 皮肤自适应映射）。
        full=True 表示完整动画（进入/退出/换肤），豁免超时保险截断。"""
        if name in self.animations:
            return self.play(name, loop=loop, on_done=on_done, full=full, priority=priority)
        else:
            return self.play(self._a(name), loop=loop, on_done=on_done, full=full, priority=priority)

    def _a(self, sem):
        """语义 -> 皮肤解析后的动画名；缺失回退到待机动画。"""
        return self.act.get(sem) or self._idle_anim

    def _is_idle(self):
        """官方 _isIdleAnimation：当前动画名以 Idle 开头。"""
        return bool(self._anim_name) and self._anim_name.startswith("Idle")

    def _next_idx(self):
        """官方 Animator._getNextAnimationFrame：
        退出分支 → 随机分支（按权重） → 顺序推进。"""
        if self._cur is None:
            return 0
        if self._exiting and "exitBranch" in self._cur:
            return self._cur["exitBranch"]
        br = self._cur.get("branching")
        if br:
            rnd = random.random() * 100
            for b in br["branches"]:
                if rnd <= b["weight"]:
                    return b["frameIndex"]
                rnd -= b["weight"]
        return self._ai + 1

    def _finish_anim(self):
        """收尾当前动画：取消定时器，触发 on_done 或回待机。"""
        if self._after_anim:
            try:
                self.root.after_cancel(self._after_anim)
            except Exception:
                pass
            self._after_anim = None
        self._anim_priority = 0
        if self._on_done:
            cb = self._on_done
            self._on_done = None
            cb()
        else:
            self._idle_next()

    def _maybe_exit(self):
        """动画超时/超帧时触发优雅退出：置 _exiting 后继续正常播放，
        播到带 exitBranch 的帧时由 _next_idx 跳转退出序列自然收尾；
        仅当动画根本没有退出分支（或退出序列超长）时才强制收尾。
        full=True 的动画（进入/退出/换肤）豁免超时，仅保留极长兜底。
        返回 True 表示动画已在此处结束。"""
        if self._loop:
            return False
        limit = FULL_ANIM_LIMIT if self._full_anim else MAX_ANIM_MS
        over_frame = (not self._full_anim
                      and self._steps > len(self._seq) * 2 + 10)
        if not self._exiting and (over_frame or self._anim_ms > limit):
            self._exiting = True
        if self._exiting:
            self._exit_steps += 1
            # 上限优先：退出序列超长（连环 exitBranch/循环）时强制收尾
            if self._exit_steps > MAX_EXIT_STEPS:
                self._finish_anim()
                return True
            # 有退出分支：_next_idx 会跳转退出序列，继续播放等待自然收尾
            if "exitBranch" in (self._cur or {}):
                return False
        return False

    def _step(self):
        # 真正取消上一个帧定时器（而非仅置 None）：
        # 真实 mainloop 运行时该 after 已执行，cancel 为无害 no-op；
        # 手动步进/测试时则能消除残留回调，避免陈旧 _step 累积快进动画。
        if self._after_anim:
            try:
                self.root.after_cancel(self._after_anim)
            except Exception:
                pass
            self._after_anim = None
        if self._dnd_active and not self._quitting:
            return  # keep sequence state, but perform no disk IO or rendering
        if getattr(self, "_tray_hidden", False) and not self._quitting:
            return  # 托盘隐藏：保留动画状态，停止不可见重绘以省电
        if getattr(self, "_session_locked", False) and not self._quitting:
            return  # 锁屏/挂起：暂停重绘，恢复后继续
        self._steps += 1
        if self._maybe_exit():
            return
        new_idx = min(self._next_idx(), len(self._seq) - 1)
        changed = self._cur is None or self._ai != new_idx
        self._ai = new_idx
        at_last = self._ai >= len(self._seq) - 1
        # useExitBranching 动画的末帧是空哨兵帧（file=None/d=0）：到达时不把 _cur
        # 切过去，避免画空帧（宠物消失）且 d=0 造成 after(0) 急转，保持前一帧即可。
        # 但 _cur 仍为 None 时（如单帧动画 GetAttentionReturn）必须赋值，
        # 否则下方 f["d"] 抛 TypeError: 'NoneType' object is not subscriptable。
        if not (at_last and self._use_exit and self._cur is not None):
            self._cur = self._seq[self._ai]
        f = self._cur
        delay = int(f["d"] * self._anim_speed)   # 待机放慢：帧时长 × 系数
        self._anim_ms += delay
        # 同帧跳过重绘：帧 key 未变（含空帧）时跳过 itemconfig，
        # 减少 Canvas 无谓重绘（loop 重播首帧等场景）
        key = f["f"]
        if key != self._last_drawn:
            if key:
                # cache=False 的一次性动画帧不在 LRU 里，必须自己保活，
                # 否则 PhotoImage 被 GC 后 Tk 图像被删除，画布显示空白
                img = self._photo(key, cache=not self._full_anim)
                self._cur_img = img
                self.canvas.itemconfig(self._img_item, image=img)
            else:
                self._cur_img = self._blank_img
                self.canvas.itemconfig(self._img_item,
                                       image=self._blank_img)
            self._last_drawn = key
        self._after_anim = self.root.after(delay, self._step)
        if changed and at_last:
            if self._loop and self._on_done is None:
                self._ai = 0
                self._cur = None
            else:
                self._finish_anim()

    def _idle_next(self):
        """官方 _getIdleAnimation 1:1：从该皮肤全部 Idle 动画纯随机选一个播放，
        按官方帧时长自然播完，播完再纯随机选下一个（无去重、无 skip，
        与 clippy.js 官方 Agent 行为一致）。交互动作播完也回到这里。"""
        if self._quitting:
            return
        if not self._idle_anims:
            self.play(self._idle_anim, loop=True, speed=IDLE_ANIM_SPEED)
            return
        anim = random.choice(self._idle_anims)
        self.play(anim, on_done=self._idle_next, speed=IDLE_ANIM_SPEED)

    def _resume_after_unhide(self):
        """托盘/唤醒重新显示后恢复被隐藏暂停的动画链（幂等）。"""
        if (self._quitting or getattr(self, "_dnd_active", False)
                or getattr(self, "_tray_hidden", False)
                or getattr(self, "_session_locked", False)):
            return
        if self._seq is not None:
            self._step()
        else:
            self._idle_next()

    def _start_loops(self):
        self._idle_next()

    # ---------- 主循环调度（单一 after 链，替代多条独立轮询） ----------
    def _start_main_tick(self):
        if getattr(self, "_tick_job", None) is None and not self._quitting:
            self._tick_job = self.root.after(120, self._main_tick)

    def _tick_due(self, name, interval):
        times = getattr(self, "_tick_times", None)
        if times is None:
            times = self._tick_times = {}
        now = time.monotonic()
        if now - times.get(name, 0.0) >= interval:
            times[name] = now
            return True
        return False

    def _main_tick(self):
        self._tick_job = None
        if self._quitting:
            return
        try:
            sq = getattr(self, "_session_q", None)
            if sq is not None and not sq.empty():
                self._session_pump()
            if getattr(self, "_hk_event_mode", False):
                self._hk_event_pump()
            if self._tick_due("tray", 0.6):
                self._tray_pump()
            if self._tick_due("wake", 0.8) and getattr(self, "_wake_h", 0):
                self._wake_pump()
            if self._tick_due("env", 1.0):
                self._recheck_display()
                self._refresh_dpi()
                self._update_tray_status()
            if self.dnd_on and self._tick_due("dnd", 3.0):
                self._check_fullscreen()
        except Exception:
            logger.exception("main tick failed")
        finally:
            if not self._quitting:
                self._tick_job = self.root.after(120, self._main_tick)

    # ---------- 窗口 ----------
    def _place_window(self):
        """恢复上次窗口位置并夹紧到虚拟桌面内；无/无效则回到底部右侧。"""
        w, h = self.size
        vx, vy, sw, sh = _virtual_screen()
        self._vscreen = (vx, vy, sw, sh)
        px, py = getattr(self, "pos_x", None), getattr(self, "pos_y", None)
        if isinstance(px, int) and isinstance(py, int):
            if (px + w > vx and px < vx + sw
                    and py + h > vy and py < vy + sh):
                px = max(vx, min(px, vx + sw - w))
                py = max(vy, min(py, vy + sh - h))
                self.pos_x, self.pos_y = px, py
                self.root.geometry(f"+{px}+{py}")
                return
        self._place_bottom_right()

    def _recheck_display(self):
        """显示器热插拔/分辨率变化后把宠物夹紧回可见区域（由 DND 轮询调用）。"""
        try:
            vx, vy, sw, sh = _virtual_screen()
            old = getattr(self, "_vscreen", None)
            if old == (vx, vy, sw, sh):
                return
            self._vscreen = (vx, vy, sw, sh)
            w = self.root.winfo_width() or self.size[0]
            h = self.root.winfo_height() or self.size[1]
            px = getattr(self, "pos_x", None)
            py = getattr(self, "pos_y", None)
            if isinstance(px, int) and isinstance(py, int):
                px = max(vx, min(px, vx + sw - w))
                py = max(vy, min(py, vy + sh - h))
                self.pos_x, self.pos_y = px, py
                self.root.geometry(f"+{px}+{py}")
            _diag("DISPLAY-CHANGE %s" % ((vx, vy, sw, sh),))
        except Exception:
            logger.exception("display recheck failed")

    def _current_dpi_scale(self):
        """当前窗口所在显示器的 DPI 缩放（优先 Win32 GetDpiForWindow）。"""
        dpi = 0
        try:
            hwnd = int(self.root.wm_frame(), 0)
            dpi = _get_window_dpi(hwnd)
        except Exception:
            dpi = 0
        if not dpi:
            try:
                dpi = float(self.root.winfo_fpixels("1i"))
            except Exception:
                dpi = 96.0
        return max(1.0, min(2.5, float(dpi) / 96.0))

    def _refresh_dpi(self):
        """跨显示器/系统缩放变化后重算 UI_SCALE，重建宠物帧与菜单。"""
        try:
            new = self._current_dpi_scale()
        except Exception:
            return
        if abs(new - UI_SCALE) < 1e-6:
            return
        old = UI_SCALE
        _set_ui_scale_value(new)
        _diag("DPI-CHANGE %.2f -> %.2f" % (old, new))
        try:
            self.size = _pet_pixel_size(self.fw, self.fh, self.zoom)
            self._rebuild_cache()
            w, h = self.size
            cx = self.root.winfo_rootx() + self.root.winfo_width() // 2
            cy = self.root.winfo_rooty() + self.root.winfo_height() // 2
            x = max(0, cx - w // 2)
            y = max(0, cy - h // 2)
            self.canvas.config(width=w, height=h)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            self.pos_x, self.pos_y = x, y
            key = self._cur["f"] if self._cur and self._cur["f"] else None
            self._cur_img = self._photo(key) if key else self._blank_img
            self.canvas.itemconfig(self._img_item, image=self._cur_img)
            # 旧气泡按旧 DPI 排版：收起，后续按新 DPI 重建
            if self.bubble is not None:
                self._say_swapping = True
                try:
                    self.bubble.hide()
                except Exception:
                    pass
                finally:
                    self._say_swapping = False
                self.bubble = None
            self._thumb_cache.clear()
            self._build_menu()
        except Exception:
            logger.exception("DPI refresh failed")

    def _place_bottom_right(self):
        self.root.update_idletasks()
        vx, vy, sw, sh = _virtual_screen()
        x = vx + sw - (self.root.winfo_width() or self.size[0]) - 40
        y = vy + sh - (self.root.winfo_height() or self.size[1]) - 80
        self.root.geometry(f"+{x}+{y}")
        self.pos_x, self.pos_y = x, y

    def _bind_events(self):
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.canvas.bind("<Double-Button-1>", self._double_click)
        self.canvas.bind("<Button-3>", self._popup_menu)
        self.canvas.bind("<Enter>", self._hover)

    def _hover(self, _e):
        if self._is_idle():
            self.play(self._a("wave"), on_done=self._idle_next)

    def _double_click(self, _e):
        self.play(self._a("surprise"),
                  on_done=self._idle_next)

    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(),
                      event.y_root - self.root.winfo_y())
        self._drag_moved = False

    def _drag_move(self, event):
        if self._drag:
            nx = event.x_root - self._drag[0]
            ny = event.y_root - self._drag[1]
            # 先记录本体旧位置，移动后让气泡同步平移（修复：拖动时气泡留在原地）
            ox, oy = self.root.winfo_rootx(), self.root.winfo_rooty()
            self.root.geometry(f"+{nx}+{ny}")
            self.pos_x, self.pos_y = nx, ny
            self._drag_moved = True
            b = self.bubble
            if b is not None:
                try:
                    if b.winfo_exists():
                        b.geometry(f"+{b.winfo_rootx() + nx - ox}"
                                   f"+{b.winfo_rooty() + ny - oy}")
                except tk.TclError:      # 气泡恰好在拖动中销毁
                    self.bubble = None

    def _drag_end(self, _event):
        """拖动结束才落盘，避免每个 Motion 事件都写 settings.json。"""
        if getattr(self, "_drag_moved", False):
            self._drag_moved = False
            self._save_settings()

    # ---------- 气泡 ----------
    def say(self, text, buttons=None, auto_hide_ms=15000, title=None,
            accent=None, priority=10):
        """显示气泡。priority 高者优先：低优先级不会顶掉正在显示的高优先级气泡，
        而是排队（_bubble_queue），等高优先级气泡关闭后再显示。"""
        if (self._dnd_active or self._quitting
                or getattr(self, "_tray_hidden", False)):
            return
        cur_prio = getattr(self, "_bubble_prio", 0)
        if self.bubble is not None and priority < cur_prio:
            q = getattr(self, "_bubble_queue", None)
            if q is None:
                q = self._bubble_queue = []
            # 普通 toast 5 分钟后过期；OTA/带按钮提醒（priority>=20）不过期
            expires_at = 0.0 if priority >= 20 else time.time() + 300.0
            q.append((priority, time.time(), text, buttons, auto_hide_ms,
                      title, accent, expires_at))
            q.sort(key=lambda t: (-t[0], t[1]))
            del q[5:]                  # 队列最多留 5 条，避免越积越多
            return
        self._show_bubble(text, buttons, auto_hide_ms, title, accent, priority)

    def _show_bubble(self, text, buttons=None, auto_hide_ms=15000, title=None,
                     accent=None, priority=10):
        if priority >= 20 and text:
            self._add_history(title, text)
        if self.bubble is not None:
            self._say_swapping = True
            try:
                self.bubble.hide()
            except Exception:
                pass
            finally:
                self._say_swapping = False
            self.bubble = None
        # 用 winfo_rootx/y（屏幕绝对坐标）：winfo_x/y 在窗口未映射时返回 0，
        # 会导致气泡飘到屏幕左上角，远离 clippy
        anchor = (self.root.winfo_rootx(), self.root.winfo_rooty())
        self._bubble_prio = priority
        self.bubble = SpeechBubble(
            self.root, text, buttons or [],
            on_action=self._on_action, hide_cb=self._clear_bubble,
            auto_hide_ms=auto_hide_ms, anchor=anchor,
            title=title or self.tr("bubble_title"), accent=accent)

    def _clear_bubble(self):
        self.bubble = None
        self._bubble_prio = 0
        if (not getattr(self, "_say_swapping", False)
                and not self._quitting and not self._dnd_active
                and getattr(self, "_bubble_queue", None)):
            try:
                self.root.after(10, self._drain_bubbles)
            except Exception:
                pass

    def _drain_bubbles(self):
        """气泡关闭后弹出队列里优先级最高的待显示消息。"""
        if (self._quitting or self._dnd_active or self.bubble is not None
                or getattr(self, "_tray_hidden", False)):
            return
        q = getattr(self, "_bubble_queue", None)
        if not q:
            return
        now = time.time()
        while q:
            item = q.pop(0)
            expires_at = item[7] if len(item) > 7 else 0.0
            if expires_at and now > expires_at:
                continue                  # 过期消息直接丢弃
            priority, _ts, text, buttons, auto_hide_ms, title, accent = item[:7]
            self._show_bubble(text, buttons, auto_hide_ms, title, accent, priority)
            return

    def _on_action(self, key):
        if key == "skin_dl":
            self._download_skin()
            return
        if key == "water_done":
            self.play(self._a("happy"),
                      on_done=self._idle_next)
            self.say(self.tr("water_done_msg"), auto_hide_ms=4000)
            self._schedule_water(self.water_interval)
        elif key == "water_snooze":
            self.say(self.tr("snooze_msg", n=self.snooze_min), auto_hide_ms=4000)
            self._schedule_water(self.snooze_min * 60 * 1000)
        elif key == "water_off":
            self._set_reminder_enabled("water", False)
            self.play(self._a("sleep"),
                      on_done=self._idle_next)
            self.say(self.tr("water_off_msg"), auto_hide_ms=5000)
        elif key == "ex_done":
            self.play(self._a("wave"),
                      on_done=self._idle_next)
            self.say(self.tr("ex_done_msg"), auto_hide_ms=4000)
            self._schedule_exercise(self.exercise_interval)
        elif key == "ex_snooze":
            self.say(self.tr("ex_snooze_msg", n=self.snooze_min), auto_hide_ms=4000)
            self._schedule_exercise(self.snooze_min * 60 * 1000)
        elif key == "ex_off":
            self._set_reminder_enabled("exercise", False)
            self.play(self._a("sleep"),
                      on_done=self._idle_next)
            self.say(self.tr("ex_off_msg"), auto_hide_ms=5000)
        elif key == "eye_ok":
            return
        elif key == "eye_snooze":
            self.say(self.tr("eye_snooze_msg", n=5), auto_hide_ms=4000)
            self._schedule_eye(5 * 60 * 1000)
        elif key == "schedule_ok":
            return
        elif key == "pomo_next":
            self._start_work_phase()
        elif key == "pomo_stop":
            self.stop_pomodoro()
        elif key == "ota_update":
            self._on_ota_update()
        elif key == "ota_page":
            self._on_ota_page()
        elif key == "ota_later":
            self._on_ota_later()
        elif key == "ota_cancel":
            self._on_ota_cancel()

    # ---------- 菜单 ----------

    def _perform_items_for_skin(self):
        """按当前皮肤过滤表演动作：只保留该皮肤有真实动画的语义项。
        皮肤动画集不同（如 Rover 缺大量动作），缺动画的动作不显示。"""
        return [(tkey, sem) for tkey, sem in PERFORM_ITEMS
                if self.act.get(sem)]

    def _build_menu(self):
        _menu.build_menu(self)
        refresh = getattr(self, "_refresh_tray_menu", None)
        if callable(refresh):
            refresh()

    def _do_act(self, sem):
        self.play_semantic(sem, on_done=self._idle_next)

    def _set_zoom(self, z):
        """调整 clippy 大小：重建帧缓存，窗口保持中心缩放。"""
        if abs(z - self.zoom) < 1e-9:
            return
        self.root.update_idletasks()
        cx = self.root.winfo_rootx() + self.root.winfo_width() // 2
        cy = self.root.winfo_rooty() + self.root.winfo_height() // 2
        self.zoom = z
        self.size = _pet_pixel_size(self.fw, self.fh, z)
        self._rebuild_cache()
        w, h = self.size
        self.canvas.config(width=w, height=h)
        x, y = cx - w // 2, cy - h // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.pos_x, self.pos_y = x, y
        key = self._cur["f"] if self._cur and self._cur["f"] else None
        self.canvas.itemconfig(
            self._img_item,
            image=self._photo(key) if key else self._blank_img)
        self._save_settings()

    def _skin_thumb(self, sid, size=None):
        """生成皮肤缩略图（PIL 图像转 PhotoImage）；未下载皮肤显示占位图。
        缓存复用：同一皮肤只生成一次（切换语言/换肤重建菜单时直接复用）。
        size 省略时按 DPI 放大的缩略图（换肤菜单里的“大图预览”）。"""
        if size is None:
            size = (max(44, int(round(58 * UI_SCALE))),
                    max(33, int(round(44 * UI_SCALE))))
        cached = self._thumb_cache.get(sid)
        if cached is not None:
            return cached
        canvas = _skin_thumb_image(sid, size)
        thumb = ImageTk.PhotoImage(canvas)
        self._thumb_cache[sid] = thumb
        return thumb

    def _set_skin(self, sid):
        """切换皮肤（带过渡动画）：旧皮肤播再见 → 新皮肤播打招呼。
        动画期间防重复触发。"""
        if (sid not in dict(SKINS) or sid == self.skin or
                self._skin_switching or self._quitting):
            return
        if not self._skin_available(sid):
            self._offer_skin_download(sid)
            return
        self._skin_switching = True
        self._pending_skin = sid
        # 旧皮肤播放「再见」动作，播完再切换
        self.play_semantic("goodbye", on_done=self._do_switch_skin,
                          full=True, priority=10)

    def _do_switch_skin(self):
        """再见动画播完：加载新皮肤、重建窗口与菜单，播放「打招呼」。"""
        sid = self._pending_skin
        self._pending_skin = None
        self.root.update_idletasks()
        cx = self.root.winfo_rootx() + self.root.winfo_width() // 2
        cy = self.root.winfo_rooty() + self.root.winfo_height() // 2
        asset_fields = ("skin", "animations", "fw", "fh", "size", "frames_dir",
                        "_idle_anims", "_idle_anim", "act", "_cache",
                        "_cache_limit", "_last_drawn", "_blank_img")
        previous = {name: getattr(self, name) for name in asset_fields}
        self.skin = sid
        try:
            self._load_assets()
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            logger.exception("Cannot switch skin: %s", sid)
            for name, value in previous.items():
                setattr(self, name, value)
            self._skin_switching = False
            self._anim_priority = 0
            self._idle_next()
            self.say("无法加载皮肤，请检查素材文件。" if self.lang == "zh"
                     else "Cannot load skin. Please check its asset files.")
            return
        self._build_menu()          # 重建菜单：表演动作按新皮肤过滤、换肤缩略图刷新
        w, h = self.size
        self.canvas.config(width=w, height=h)
        x, y = cx - w // 2, cy - h // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.pos_x, self.pos_y = x, y
        # 新皮肤播放「打招呼」动作后自然回待机
        self.play_semantic("greet", on_done=self._finish_skin_switch, full=True, priority=10)
        self._save_settings()
        name = dict(SKINS).get(sid, sid)
        self.say(self.tr("skin_switched", skin=name), auto_hide_ms=3000)

    def _finish_skin_switch(self):
        self._skin_switching = False
        self._idle_next()

    def _sync_menu_vars(self):
        """把菜单用 Tk 变量同步到当前状态（右键菜单/托盘菜单展开前调用）。"""
        pairs = (
            ("water_var", "water_enabled"),
            ("ex_var", "exercise_enabled"),
            ("eye_var", "eye_enabled"),
            ("quiet_var", "quiet_enabled"),
            ("quiet2_var", "quiet2_enabled"),
            ("pin_var", "pin_on"),
            ("clickthrough_var", "_clickthrough_on"),
            ("dnd_var", "dnd_on"),
            ("auto_var", "autostart_on"),
            ("hotkey_var", "hotkey_on"),
            ("action_hotkey_var", "action_hotkey_on"),
            ("sound_var", "sound_on"),
            ("sound_choice_var", "sound_choice"),
            ("sound_volume_var", "sound_volume"),
            ("auto_update_var", "auto_check_update"),
            ("interval_var", "update_check_hours"),
            ("zoom_var", "zoom"),
            ("skin_var", "skin"),
            ("theme_var", "bubble_theme"),
        )
        for var_name, attr in pairs:
            var = getattr(self, var_name, None)
            if var is None or not hasattr(self, attr):
                continue
            try:
                var.set(getattr(self, attr))
            except (tk.TclError, ValueError, TypeError):
                pass
        eye_var = getattr(self, "eye_interval_var", None)
        if eye_var is not None:
            try:
                eye_var.set(max(
                    1, int(getattr(self, "eye_interval", 20 * 60000)
                           // 60000)))
            except (tk.TclError, ValueError, TypeError):
                pass

    def _popup_menu(self, event):
        self._sync_menu_vars()
        self.menu.tk_popup(event.x_root, event.y_root)

    def _set_reminder_enabled(self, kind, enabled):
        enabled = bool(enabled)
        if kind == "water":
            self.water_enabled = enabled
            if self.water_job:
                self.root.after_cancel(self.water_job)
                self.water_job = None
            if enabled:
                self._schedule_water(self.water_interval)
        else:
            self.exercise_enabled = enabled
            if self.exercise_job:
                self.root.after_cancel(self.exercise_job)
                self.exercise_job = None
            if enabled:
                self._schedule_exercise(self.exercise_interval)
        self._save_settings()

    def _toggle_water(self):
        self._set_reminder_enabled("water", self.water_var.get())
        if self.water_enabled:
            self.say(self.tr("water_on_msg"), auto_hide_ms=3000)

    def _toggle_exercise(self):
        self._set_reminder_enabled("exercise", self.ex_var.get())
        if self.exercise_enabled:
            self.say(self.tr("ex_on_msg"), auto_hide_ms=3000)

    def _greet(self):
        self.play(self._a("greet"),
                  on_done=self._idle_next, full=True)
        self.say(random.choice(self.tr("greet_msgs")))

    def _add_history(self, title, text):
        """记录高优先级提醒/通知（最多 30 条）并持久化。"""
        try:
            hist = getattr(self, "_history", None)
            if hist is None:
                hist = self._history = []
            hist.append({"time": time.strftime("%Y-%m-%d %H:%M"),
                         "title": str(title or "")[:80],
                         "text": str(text or "")[:300]})
            del hist[:-30]
            self._save_settings()
        except Exception:
            logger.exception("record history failed")

    def _show_history(self):
        """显示最近的提醒/通知历史。"""
        hist = list(getattr(self, "_history", []) or [])
        if not hist:
            self.say(self.tr("history_empty"), auto_hide_ms=4000)
            return
        lines = []
        for item in hist[-6:]:
            t = item.get("time", "")
            title = item.get("title", "")
            text = str(item.get("text", "")).replace("\n", " ")
            if len(text) > 60:
                text = text[:57] + "..."
            lines.append("%s%s %s" % (
                t, (" [" + title + "]") if title else "", text))
        self.say("\n".join(lines), title=self.tr("history_title"),
                 auto_hide_ms=20000)

    def _about(self):
        self.say(self.tr("about"), auto_hide_ms=8000)

    def _export_diagnostics(self):
        """导出诊断包（日志 + 脱敏设置 + 环境信息）方便反馈问题。"""
        from tkinter import filedialog
        default = "ClippyPet-diagnostics-%s.zip" % time.strftime(
            "%Y%m%d-%H%M%S")
        try:
            target = filedialog.asksaveasfilename(
                title=self.tr("menu_export_diag"), defaultextension=".zip",
                initialfile=default, filetypes=[("ZIP", "*.zip")])
        except Exception:
            target = ""
        if not target:
            return
        try:
            export_diagnostics_zip(target)
            _diag("DIAG-EXPORT %s" % target)
            self.say(self.tr("diag_exported", path=target),
                     auto_hide_ms=8000)
        except Exception as e:
            logger.exception("diagnostics export failed")
            self.say(self.tr("diag_export_fail", err=_short_err(e)),
                     auto_hide_ms=8000)

    # ---------- OTA 更新（GitHub Releases） ----------
    # ---------- v0.3.0 设置扩容 / 单实例唤起 ----------
    def _entry_dialog(self, title, initial, on_cancel=None):
        """气泡式单行输入对话框（镜像前缀设置）。"""
        return BubbleInput(
            self.root, title, label=self.tr("mirror_label"), value=initial,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._set_mirror,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            accent=OTA_ACCENT, on_cancel=on_cancel)

    def _mirror_settings(self, from_menu=False):
        dlg = self._entry_dialog(
            self.tr("menu_mirror"), self.update_mirror,
            on_cancel=self._return_to_settings if from_menu else None)
        self._track_bubble(dlg, from_menu)

    def _set_mirror(self, v):
        if v and not re.match(r"^https?://[^\s]+$", v):
            self._ota_say(self.tr("ota_mirror_bad"), auto_hide_ms=5000)
            return
        self.update_mirror = v
        self._save_settings()
        self._ota_say(self.tr("ota_mirror_set", v=v or "-"), auto_hide_ms=4000)

    def _set_interval(self, hours):
        self.update_check_hours = int(hours)
        self._save_settings()
        if self.auto_check_update and not self._quitting:
            self._schedule_auto_update(self.update_check_hours * 3600 * 1000)

    def _pause_reminders(self, minutes):
        """临时暂停喝水/锻炼提醒（仅本次会话有效）；0 = 立即恢复。"""
        if minutes and minutes > 0:
            self._reminders_paused_until = time.time() + minutes * 60
            self.say(self.tr("pause_msg", n=minutes), auto_hide_ms=3500)
        else:
            self._reminders_paused_until = 0.0
            self.say(self.tr("pause_resume_msg"), auto_hide_ms=3000)

    def _quiet_settings(self, from_menu=False):
        dlg = SettingsDialog(
            self.root,
            title=self.tr("quiet_title"),
            work_label=self.tr("quiet_start_label"),
            break_label=self.tr("quiet_end_label"),
            work=self.quiet_start, brk=self.quiet_end,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_quiet_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            vmin=0, vmax=23,
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_quiet_settings(self, start, end):
        self.quiet_start, self.quiet_end = int(start), int(end)
        self._save_settings()
        self.say(self.tr("quiet_saved", s=start, e=end), auto_hide_ms=4500)

    def _toggle_quiet(self):
        self.quiet_enabled = self.quiet_var.get()
        self._save_settings()
        self.say(self.tr("quiet_on_msg" if self.quiet_enabled else "quiet_off_msg"),
                 auto_hide_ms=3000)

    def _quiet2_settings(self, from_menu=False):
        dlg = SettingsDialog(
            self.root,
            title=self.tr("quiet2_title"),
            work_label=self.tr("quiet_start_label"),
            break_label=self.tr("quiet_end_label"),
            work=self.quiet2_start, brk=self.quiet2_end,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_quiet2_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            vmin=0, vmax=23,
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_quiet2_settings(self, start, end):
        self.quiet2_start, self.quiet2_end = int(start), int(end)
        self._save_settings()
        self.say(self.tr("quiet2_saved", s=start, e=end), auto_hide_ms=4500)

    def _toggle_quiet2(self):
        self.quiet2_enabled = self.quiet2_var.get()
        self._save_settings()
        self.say(self.tr("quiet2_on_msg" if self.quiet2_enabled
                         else "quiet2_off_msg"), auto_hide_ms=3000)

    def _reset_position(self):
        """把宠物放回主屏右下角并持久化位置。"""
        self.pos_x = None
        self.pos_y = None
        self._place_bottom_right()
        self._save_settings()
        self.say(self.tr("pos_reset_msg"), auto_hide_ms=3000)

    def _snooze_settings(self, from_menu=False):
        dlg = SettingsDialog(
            self.root,
            title=self.tr("snooze_title"),
            work_label=self.tr("snooze_label"),
            break_label="", work=self.snooze_min, brk=0,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_snooze_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            single=True,
            on_cancel=self._return_to_settings if from_menu else None,
        )
        self._track_bubble(dlg, from_menu)

    def _apply_snooze_settings(self, minutes):
        self.snooze_min = int(minutes)
        self._save_settings()
        self.say(self.tr("snooze_saved", n=minutes), auto_hide_ms=3500)

    def _listen_wake(self):
        """二次启动通过命名事件唤起本实例（弹气泡 + 挥手 + 置顶）。"""
        self._wake_h = _create_wake_event()
        self._wake_q = queue.Queue()
        if not self._wake_h:
            return
        import threading

        def loop():
            try:
                import ctypes
                k32 = ctypes.windll.kernel32
                k32.WaitForSingleObject.restype = ctypes.c_uint
                k32.WaitForSingleObject.argtypes = [ctypes.c_void_p,
                                                    ctypes.c_uint]
                while not self._quitting:
                    if k32.WaitForSingleObject(self._wake_h, 500) == 0:
                        self._wake_q.put(1)
            except Exception:
                pass
        threading.Thread(target=loop, daemon=True).start()

    def _wake_pump(self):
        if self._quitting:
            return
        try:
            while True:
                self._wake_q.get_nowait()
                self._on_wake()
        except queue.Empty:
            pass
        except Exception:
            logger.exception("wake pump failed")

    def _on_wake(self):
        _diag("WAKE signal received")
        self._tray_hidden = False
        if self._dnd_active:
            return                    # 全屏免打扰中不抢焦点，退出全屏后再显示
        try:
            self.root.deiconify()
            self.root.lift()
            if self.pin_on:
                self.root.wm_attributes("-topmost", True)
        except Exception:
            pass
        self.say(self.tr("wake_msg"), auto_hide_ms=4000)
        self.play(self._a("wave"), on_done=self._idle_next)
        self.root.after(60, self._resume_after_unhide)

    def _listen_session(self):
        """启动锁屏/休眠/恢复监听（失败静默降级，不影响主功能）。"""
        if sys.platform != "win32":
            return
        try:
            lsn = _session.SessionListener(self._session_q)
            if lsn.start():
                self._session_listener = lsn
                _diag("SESSION-LISTENER started")
        except Exception:
            logger.exception("session listener failed")

    def _stop_session_listener(self):
        lsn = getattr(self, "_session_listener", None)
        if lsn is not None:
            try:
                lsn.stop()
            except Exception:
                pass
            self._session_listener = None

    def _session_pump(self):
        try:
            while True:
                self._on_session_event(self._session_q.get_nowait())
        except queue.Empty:
            pass
        except Exception:
            logger.exception("session pump failed")

    def _on_session_event(self, ev):
        _diag("SESSION-EVENT %s" % ev)
        now = time.time()
        if ev in ("lock", "suspend"):
            self._session_locked = True
            if not getattr(self, "_session_suspend_ts", 0.0):
                self._session_suspend_ts = now
        elif ev in ("unlock", "resume"):
            self._session_locked = False
            self._after_system_resume()

    def _after_system_resume(self):
        """锁屏解除/休眠恢复：重算 DPI/位置、重排提醒、顺延番茄钟并恢复动画。"""
        now = time.time()
        ts = getattr(self, "_session_suspend_ts", 0.0) or 0.0
        delta = max(0.0, now - ts) if ts else 0.0
        self._session_suspend_ts = 0.0
        _diag("SYSTEM-RESUME delta=%.1fs" % delta)
        if delta >= 5.0 and getattr(self, "pomo_running", False):
            try:
                self.pomo_end_ts = getattr(self, "pomo_end_ts", now) + delta
            except Exception:
                pass
            if getattr(self, "pomo_job", None) is None:
                self._tick_pomodoro()
        for fn in (self._recheck_display, self._refresh_dpi,
                   self._reschedule_all):
            try:
                fn()
            except Exception:
                logger.exception("resume refresh failed")
        if not getattr(self, "_dnd_active", False) and getattr(
                self, "dnd_on", False):
            try:
                self._check_fullscreen()
            except Exception:
                pass
        self._resume_after_unhide()

    # ---------- 托盘图标（pystray，可选） / 设置中心 ----------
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
            _diag("TRAY started")
            self._update_tray_status()
        except Exception:
            logger.exception("tray start failed")
            self._tray = None

    def _refresh_tray_menu(self):
        """刷新托盘菜单：结构与勾选状态跟随当前 Tk 右键菜单。"""
        tray = getattr(self, "_tray", None)
        if tray is None or getattr(self, "_quitting", False):
            return
        if not hasattr(tray, "update_menu"):
            return
        try:
            sync = getattr(self, "_sync_menu_vars", None)
            if callable(sync):
                sync()
            # 重建纯数据菜单快照（不在托盘线程访问 Tk）；setter 内部会 update_menu
            tray.menu = _menu.build_tray_menu(self, self._tray_q.put)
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
        except Exception:
            pass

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
                elif (isinstance(action, tuple) and len(action) == 3
                      and action[0] == "menu"):
                    if getattr(self, "_tray_hidden", False):
                        # 完整菜单沿用右键语义：先显示宠物再执行（退出除外）
                        try:
                            label = str(action[1].entrycget(
                                action[2], "label"))
                        except Exception:
                            label = ""
                        if label != self.tr("menu_exit"):
                            self._tray_toggle_pet()
                    try:
                        action[1].invoke(action[2])
                    except tk.TclError:
                        logger.exception("tray menu action failed")
                elif callable(action):
                    action()
        except queue.Empty:
            pass
        except Exception:
            logger.exception("tray pump failed")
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

    def _track_bubble(self, dlg, from_menu=False):
        """把设置对话框纳入气泡体系：统一优先级、跟随拖动、DND 隐藏与关闭回菜单。"""
        if dlg is None:
            return
        # 若已有气泡/设置窗口，先收起，避免旧窗口残留成孤儿
        if self.bubble is not None and self.bubble is not dlg:
            self._say_swapping = True
            try:
                self.bubble.hide()
            except Exception:
                pass
            finally:
                self._say_swapping = False
        self._bubble_prio = 30
        self.bubble = dlg
        try:
            dlg._hide_cb = self._clear_bubble
        except Exception:
            pass

    def _settings_hub(self):
        """设置选单：Cliproxy 风格气泡菜单，贴在宠物旁；点击选项后菜单收起，
        并在同一宠物旁弹出对应的设置气泡对话框。"""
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
        sections = [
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
                accent=OTA_ACCENT)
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

    def _on_settings_menu(self, key):
        actions = {
            "water": lambda: self._water_settings(from_menu=True),
            "exercise": lambda: self._exercise_settings(from_menu=True),
            "snooze": lambda: self._snooze_settings(from_menu=True),
            "quiet": lambda: self._quiet_settings(from_menu=True),
            "quiet2": lambda: self._quiet2_settings(from_menu=True),
            "pomo": lambda: self._pomo_settings(from_menu=True),
            "hotkeys": lambda: self._hotkey_settings(from_menu=True),
            "mirror": lambda: self._mirror_settings(from_menu=True),
            "update": lambda: self._check_updates(manual=True),
            "resetpos": self._reset_position,
            "diag": self._export_diagnostics,
        }
        fn = actions.get(key)
        if fn is not None:
            fn()

    # ---------- v0.3.0 皮肤按需下载 ----------
    def _skin_dir(self, sid):
        return _resolve_skin_dir(sid)

    def _skin_available(self, sid):
        return os.path.isfile(os.path.join(self._skin_dir(sid),
                                           "animations.json"))

    def _offer_skin_download(self, sid):
        self._pending_skin_dl = sid
        self._ota_say(self.tr("skin_need_dl", n=dict(SKINS)[sid]),
                      buttons=[(self.tr("skin_btn_dl"), "skin_dl"),
                               (self.tr("ota_btn_later"), "ota_later")],
                      auto_hide_ms=None,
                      title=self.tr("skin_title"))

    def _download_skin(self):
        sid = getattr(self, "_pending_skin_dl", "")
        if not sid or self._update_busy:
            return
        self._pending_skin_dl = ""
        self._update_busy = True
        self._skin_downloading = True
        _diag("SKIN-DL start %s" % sid)
        state = {"pct": 0, "shown": -10}

        def work():
            release = self._ota or _fetch_release_latest(self.update_mirror)
            assets = release.get("assets") or []
            want = "ClippyPet-skin-%s.zip" % sid
            zipa = next((a for a in assets
                         if str(a.get("name") or "") == want), None)
            if zipa is None:
                raise RuntimeError("skin zip asset missing: %s" % want)
            sums = next((a for a in assets
                         if str(a.get("name") or "").lower()
                         in ("sha256sums.txt", "sha256.txt")), None)
            dest = os.path.join(UPDATE_STAGE_DIR, want)
            os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
            url = str(zipa.get("browser_download_url") or "")

            def fetch():
                _download_asset(
                    url, dest, self.update_mirror,
                    progress_cb=lambda p: state.__setitem__("pct", p),
                    keep_part_on_error=True)

            fetch()
            expected = _expected_digest(zipa)
            if not expected and sums and sums.get("browser_download_url"):
                try:
                    sp = os.path.join(UPDATE_STAGE_DIR, "SHA256SUMS.txt")
                    _download_asset(str(sums["browser_download_url"]), sp,
                                    self.update_mirror,
                                    keep_part_on_error=True)
                    with open(sp, encoding="utf-8", errors="replace") as f:
                        expected = _expected_sha256(f.read(), want)
                except Exception:
                    logger.exception("skin sums download failed")
            if not expected:
                # fail-closed：缺哈希不允许安装未校验的皮肤包
                raise RuntimeError("checksum unavailable (sha256): %s" % want)
            if _sha256_of(dest) != expected:
                _diag("SKIN-SHA-MISMATCH retry %s" % sid)
                for pth in (dest, dest + ".part"):
                    try:
                        os.unlink(pth)
                    except OSError:
                        pass
                state["pct"] = 0
                state["shown"] = -10
                fetch()
            return _install_skin_zip(dest, sid, expected,
                                     require_expected=True)

        def poll():
            if not self._skin_downloading:
                return
            if state["pct"] - state["shown"] >= 10:
                state["shown"] = state["pct"]
                self._ota_say(
                    self.tr("skin_downloading", n=sid, pct=state["pct"]),
                    auto_hide_ms=None)
            self.root.after(600, poll)

        def on_done(real, err):
            self._skin_downloading = False
            self._update_busy = False
            if err is not None:
                _diag("SKIN-DL-FAIL %s" % _short_err(err))
                self._ota_say(self.tr("ota_dl_fail", err=_short_err(err)),
                              auto_hide_ms=8000)
                return
            _diag("SKIN-DL ok %s" % sid)
            self._thumb_cache.pop(sid, None)   # 占位缩略图 → 真实缩略图
            # 先以同一优先级(30)显示 100% 并自动隐藏：否则 skin_switched 的普通
            # toast(priority 10) 会被下载气泡(priority 30) 挡住，界面永远停在 0%。
            self._ota_say(self.tr("skin_downloading", n=sid, pct=100),
                          auto_hide_ms=1500)
            self._set_skin(sid)

        self._ota_say(self.tr("skin_downloading", n=sid, pct=0),
                      auto_hide_ms=None)
        self._bg_call(work, on_done)
        self.root.after(600, poll)

    def _ota_say(self, text, buttons=None, auto_hide_ms=5000, title=None):
        """OTA 专用气泡：蓝色标题+主题色下划线，区别于普通提醒。"""
        self.say(text, buttons=buttons, auto_hide_ms=auto_hide_ms,
                 title=title or self.tr("ota_title"), accent=OTA_ACCENT,
                 priority=30)

    def _notify_ota_available(self):
        """显示「发现新版本」气泡（含更新说明与三个按钮）。"""
        info = self._ota or {}
        tag = str(info.get("tag") or "")
        self._ota_pending = False
        if not tag:
            return
        text = self.tr("ota_found", cur=APP_VERSION)
        if info.get("notes"):
            text += "\n" + info["notes"]
        self._set_tray_badge(True)
        self._ota_say(
            text,
            buttons=[(self.tr("ota_btn_now"), "ota_update"),
                     (self.tr("ota_btn_page"), "ota_page"),
                     (self.tr("ota_btn_later"), "ota_later")],
            auto_hide_ms=None,
            title=self.tr("ota_found_title", n=tag.lstrip("vV")))

    def _flush_pending_ota(self):
        """免打扰/托盘隐藏结束后补发被推迟的更新提示。"""
        if (self._quitting or self._dnd_active
                or getattr(self, "_tray_hidden", False)):
            return
        if getattr(self, "_ota_pending", False) and self._ota:
            self._notify_ota_available()

    def _toggle_auto_update(self):
        self.auto_check_update = self.auto_update_var.get()
        self._ota_say(self.tr("ota_auto_on" if self.auto_check_update
                              else "ota_auto_off"), auto_hide_ms=3000)
        self._save_settings()
        if self.auto_check_update:
            self._schedule_auto_update(5000)   # 开启后稍候即查一次

    def _schedule_auto_update(self, delay_ms):
        if self._ota_job is not None:
            try:
                self.root.after_cancel(self._ota_job)
            except Exception:
                pass
        self._ota_job = self.root.after(delay_ms, self._maybe_auto_update)

    def _maybe_auto_update(self):
        self._ota_job = None
        if self._quitting or not self.auto_check_update:
            return
        if self.last_update_check != time.strftime("%Y-%m-%d"):
            self._check_updates(manual=False)
        self._schedule_auto_update(
            self.update_check_hours * 3600 * 1000)  # 按配置间隔复查

    def _bg_call(self, fn, done):
        """后台线程跑 fn()，经 queue + after 轮询把结果搬回主线程。
        Tkinter 非线程安全：worker 线程绝不触碰控件，只由主线程 pump 消费。
        done(result, error)——成功时 error 为 None。"""
        q = queue.Queue()

        def worker():
            try:
                q.put((True, fn(), None))
            except Exception as e:
                logger.exception("background task failed")
                _diag("BG-TASK-FAIL %s" % _short_err(e))
                q.put((False, None, e))

        def pump():
            try:
                ok, res, err = q.get_nowait()
            except queue.Empty:
                if not self._quitting:
                    self.root.after(120, pump)
                return
            if ok:
                done(res, None)
            else:
                done(None, err)

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(120, pump)

    def _check_updates(self, manual=False):
        """检查 GitHub 最新 release。手动必有结果气泡；自动仅新版本才弹。"""
        if self._update_busy:
            if manual:
                self._ota_say(self.tr(
                    "ota_busy_download" if getattr(self, "_ota_downloading", False)
                    else "ota_checking"), auto_hide_ms=2500)
            return
        self._update_busy = True
        if manual:
            self._ota_say(self.tr("ota_checking"), auto_hide_ms=None)

        def on_done(release, err):
            self._update_busy = False
            if err is not None or not isinstance(release, dict):
                logger.warning("Update check failed: %s", err)
                _diag("OTA-CHECK-FAIL %s" % _short_err(err))
                if manual:
                    kind = _classify_update_error(err)
                    if kind == "net":
                        text = self.tr("ota_net_fail", err=_short_err(err))
                    elif kind == "ratelimit":
                        text = self.tr("ota_ratelimit")
                    else:
                        text = self.tr("ota_check_fail", err=_short_err(err))
                    self._ota_say(text, auto_hide_ms=6000)
                return
            tag = str(release.get("tag_name") or "")
            _diag("OTA-CHECK latest=%s cur=%s" % (tag, APP_VERSION))
            # 无论结果如何都记录本次检查：避免"发现新版但未处理"时每次启动都重查重弹
            self.last_update_check = time.strftime("%Y-%m-%d")
            self._save_settings()
            if not _is_newer(tag, APP_VERSION):
                if manual:
                    self._ota_say(self.tr("ota_latest", n=APP_VERSION),
                                  auto_hide_ms=5000)
                return
            if not manual and self.ota_dismissed == tag:
                return                       # 用户已对该版本选过「以后再说」
            self._ota = {
                "tag": tag,
                "html_url": str(release.get("html_url")
                                or GITHUB_RELEASES_PAGE),
                "assets": release.get("assets") or [],
                "notes": _release_notes_text(release.get("body")),
            }
            if self._dnd_active:
                # 免打扰期间不弹窗，但保留待提示状态与托盘角标；恢复后补发
                self._ota_pending = True
                self._set_tray_badge(True)
                return
            self._notify_ota_available()

        self._bg_call(lambda: _fetch_release_latest(self.update_mirror),
                      on_done)

    def _on_ota_page(self):
        self._ota_pending = False
        self._set_tray_badge(False)
        url = (self._ota or {}).get("html_url") or GITHUB_RELEASES_PAGE
        try:
            webbrowser.open(url)
        except Exception:
            logger.exception("Cannot open release page: %s", url)

    def _on_ota_later(self):
        self._ota_pending = False
        self._set_tray_badge(False)
        tag = (self._ota or {}).get("tag") or ""
        if tag:
            self.ota_dismissed = tag
            self._save_settings()
            _diag("OTA-DISMISS %s" % tag)
        self._ota_say(self.tr("ota_later_msg", n=tag.lstrip("vV") or tag),
                      auto_hide_ms=4000)

    def _on_ota_update(self):
        """点「立即更新」：校验目录可写 → 后台下载 → 校验哈希 → 覆盖重启。"""
        self._ota_pending = False
        self._set_tray_badge(False)
        info = self._ota
        if not info or self._update_busy:
            return
        if not getattr(sys, "frozen", False):
            self._ota_say(self.tr("ota_manual_only"), auto_hide_ms=6000)
            self._on_ota_page()
            return
        exe, sums = _pick_update_assets(info)
        if _is_onedir_install():
            # onedir：下载目录包 → 解压 → 辅助脚本就地替换 exe/_internal（失败回滚）
            zipa = _pick_onedir_asset(info)
            app_dir = os.path.dirname(os.path.abspath(sys.executable))
            parent = os.path.dirname(app_dir)
            if zipa is None or not zipa.get("browser_download_url") \
                    or not os.access(parent, os.W_OK):
                _diag("OTA-ONEDIR page (no dir zip or parent readonly)")
                self._ota_say(self.tr("ota_onedir_page"), auto_hide_ms=8000)
                self._on_ota_page()
                return
            self._update_busy = True
            self._ota_download_dir(info["tag"], zipa, sums)
            return
        target_dir = os.path.dirname(os.path.abspath(sys.executable))
        if exe is None or not exe.get("browser_download_url") \
                or not os.access(target_dir, os.W_OK):
            self._ota_say(self.tr("ota_need_page"), auto_hide_ms=6000)
            self._on_ota_page()
            return
        self._update_busy = True
        self._ota_download(info["tag"], exe, sums)

    def _ota_download(self, tag, exe, sums):
        url = str(exe["browser_download_url"])
        name = str(exe.get("name") or "ClippyPet-update.exe")
        _diag("OTA-DL start tag=%s url=%s" % (tag, url))
        cancel = threading.Event()
        self._ota_cancel_event = cancel
        dl_buttons = [(self.tr("ota_btn_cancel"), "ota_cancel")]
        self._ota_say(self.tr("ota_downloading", n=tag.lstrip("vV"), pct=0),
                      buttons=dl_buttons, auto_hide_ms=None)
        state = {"pct": 0, "shown": -10, "tries": 0}
        urls = [url] if _is_allowed_update_url(url) else []
        mirrored = _apply_mirror(url, self.update_mirror)
        if mirrored != url:
            urls.append(mirrored)
        if not urls:
            self._update_busy = False
            self._ota_say(self.tr("ota_dl_fail", err="untrusted url"),
                          auto_hide_ms=8000)
            return

        def work():
            os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
            dest = os.path.join(UPDATE_STAGE_DIR, name)

            def fetch():
                last = None
                for u in urls:
                    state["tries"] += 1
                    try:
                        _download_to(u, dest,
                                     progress_cb=lambda p:
                                     state.__setitem__("pct", p),
                                     cancel=cancel,
                                     keep_part_on_error=True)
                        return
                    except Exception as e:
                        last = e
                        logger.warning("Download failed (%s): %s", u, e)
                raise last

            fetch()
            expected = _expected_digest(exe)     # GitHub API 的 asset digest 优先
            if not expected and sums and sums.get("browser_download_url"):
                sums_url = str(sums["browser_download_url"])
                if not _is_allowed_update_url(sums_url):
                    sums_url = ""
                try:
                    if not sums_url:
                        raise RuntimeError("unsafe checksum url")
                    sums_path = os.path.join(UPDATE_STAGE_DIR,
                                             "SHA256SUMS.txt")
                    _download_to(sums_url, sums_path, cancel=cancel)
                    with open(sums_path, encoding="utf-8",
                              errors="replace") as f:
                        expected = _expected_sha256(f.read(), name)
                except Exception:
                    logger.exception("SHA256SUMS download failed")
            if not expected:
                raise RuntimeError("checksum unavailable (sha256): %s" % name)
            if _sha256_of(dest) != expected:
                # 下载内容与哈希不符：清掉坏文件从头重下一次（仅一次）
                _diag("OTA-SHA-MISMATCH retry %s" % name)
                for path in (dest, dest + ".part"):
                    try:
                        os.unlink(path)
                    except OSError:
                        pass
                state["pct"] = 0
                state["shown"] = -10
                fetch()
                if _sha256_of(dest) != expected:
                    raise RuntimeError("sha256 mismatch: %s" % name)
            _diag("OTA-SHA verified=%s size=%s" % (expected,
                                                   os.path.getsize(dest)))
            return dest

        def poll():
            if not self._ota_downloading:
                return
            if state["pct"] - state["shown"] >= 10:
                state["shown"] = state["pct"]
                txt = self.tr("ota_downloading", n=tag.lstrip("vV"),
                              pct=state["pct"])
                if state["tries"] > 1:
                    txt += "\n（第 %d/%d 次尝试）" % (state["tries"],
                                                  len(urls))
                self._ota_say(txt, buttons=dl_buttons, auto_hide_ms=None)
            self.root.after(600, poll)

        def on_done(dest, err):
            self._ota_downloading = False
            self._update_busy = False
            self._ota_cancel_event = None
            if err is not None:
                logger.warning("Update download failed: %s", err)
                _diag("OTA-DL-FAIL %s" % _short_err(err))
                if "cancelled" in str(err).lower():
                    self._ota_say(self.tr("ota_cancelled"), auto_hide_ms=4000)
                elif "sha256" in str(err).lower() or "checksum" in str(err).lower():
                    self._ota_say(self.tr("ota_verify_fail"),
                                  auto_hide_ms=8000)
                else:
                    self._ota_say(self.tr("ota_dl_fail",
                                          err=_short_err(err)),
                                  auto_hide_ms=8000)
                    self._on_ota_page()
                return
            _diag("OTA-INSTALL tag=%s staged=%s" % (tag, dest))
            self._ota_install(tag, dest)

        self._ota_downloading = True
        self._bg_call(work, on_done)
        self.root.after(600, poll)

    def _on_ota_cancel(self):
        ev = getattr(self, "_ota_cancel_event", None)
        if ev is not None and getattr(self, "_ota_downloading", False):
            ev.set()
            _diag("OTA-DL cancel requested")

    def _ota_install(self, tag, staged):
        """写辅助脚本：等本进程退出 → 放新 exe → 重启（onefile 包）。
        版本命名 exe 升级时安装为新版本文件名，并清掉旧版本 exe；
        自启开启时 helper 会把 Run 项改指新路径。"""
        if self._dnd_active or self._quitting:
            return                       # 免打扰/退出中不自动安装
        target = os.path.abspath(sys.executable)
        new_target = target
        cleanup = []
        base = os.path.basename(target)
        if re.match(r"(?i)^clippypet-v[\d.]+.*\.exe$", base):
            new_base = os.path.basename(staged)
            if new_base.lower() != base.lower():
                new_target = os.path.join(os.path.dirname(target), new_base)
            try:
                for fn in os.listdir(os.path.dirname(target)):
                    m = re.match(r"(?i)^clippypet-v([\d.]+).*\.exe$", fn)
                    if not m:
                        continue
                    p = os.path.join(os.path.dirname(target), fn)
                    if os.path.normcase(p) != os.path.normcase(new_target) \
                            and _is_newer(tag, m.group(1)):
                        cleanup.append(p)
            except Exception:
                pass
        try:
            lock = os.path.join(UPDATE_STAGE_DIR, "install.lock")
            if os.path.exists(lock) and \
                    time.time() - os.path.getmtime(lock) > 600:
                os.unlink(lock)          # 上次 helper 崩溃残留的锁（>10min）才清
            pend = os.path.join(UPDATE_STAGE_DIR, "pending_update.txt")
            with open(pend, "w", encoding="utf-8") as f:
                f.write("%s\n%s\n" % (APP_VERSION, tag))
            helper = _write_update_helper(staged, target,
                                          old_pid=os.getpid(),
                                          new_target=new_target,
                                          autostart=self.autostart_on,
                                          cleanup=cleanup)
            proc = subprocess.Popen(["cmd", "/c", helper],
                                    creationflags=subprocess.CREATE_NO_WINDOW,
                                    close_fds=True,
                                    env=_clean_child_env())
            _diag("OTA-HELPER launched cmdpid=%s new=%s cleanup=%s"
                  % (proc.pid, os.path.basename(new_target), len(cleanup)))
        except Exception as e:
            logger.exception("Update helper launch failed: %s", e)
            self._ota_say(self.tr("ota_dl_fail", err=_short_err(e)),
                          auto_hide_ms=8000)
            self._on_ota_page()
            return
        self._ota_say(self.tr("ota_restarting"), auto_hide_ms=4000)
        self.root.after(1200, self._quit_for_update)

    def _ota_download_dir(self, tag, zipa, sums):
        """onedir 更新：下载目录包 zip → 校验哈希 → 解压到暂存目录。"""
        name = str(zipa.get("name") or "ClippyPet-update-windows-dir.zip")
        url = str(zipa.get("browser_download_url") or "")
        _diag("OTA-DIR-DL start tag=%s url=%s" % (tag, url))
        cancel = threading.Event()
        self._ota_cancel_event = cancel
        dl_buttons = [(self.tr("ota_btn_cancel"), "ota_cancel")]
        self._ota_say(self.tr("ota_downloading", n=tag.lstrip("vV"), pct=0),
                      buttons=dl_buttons, auto_hide_ms=None)
        state = {"pct": 0, "shown": -10, "tries": 0}
        urls = [url] if _is_allowed_update_url(url) else []
        mirrored = _apply_mirror(url, self.update_mirror)
        if mirrored != url and mirrored not in urls:
            urls.append(mirrored)
        if not urls:
            self._update_busy = False
            self._ota_say(self.tr("ota_dl_fail", err="untrusted url"),
                          auto_hide_ms=8000)
            return

        def work():
            os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
            dest = os.path.join(UPDATE_STAGE_DIR, name)

            def fetch():
                last = None
                for u in urls:
                    state["tries"] += 1
                    try:
                        _download_to(
                            u, dest,
                            progress_cb=lambda p:
                            state.__setitem__("pct", p),
                            cancel=cancel, keep_part_on_error=True)
                        return
                    except Exception as e:
                        last = e
                        logger.warning("dir download failed (%s): %s", u, e)
                raise last

            fetch()
            expected = _expected_digest(zipa)
            if not expected and sums and sums.get("browser_download_url"):
                sums_url = str(sums["browser_download_url"])
                try:
                    if not _is_allowed_update_url(sums_url):
                        raise RuntimeError("unsafe checksum url")
                    sp = os.path.join(UPDATE_STAGE_DIR, "SHA256SUMS.txt")
                    _download_to(sums_url, sp, cancel=cancel)
                    with open(sp, encoding="utf-8", errors="replace") as f:
                        expected = _expected_sha256(f.read(), name)
                except Exception:
                    logger.exception("SHA256SUMS download failed")
            if not expected:
                raise RuntimeError("checksum unavailable (sha256): %s" % name)
            if _sha256_of(dest) != expected:
                _diag("OTA-DIR-SHA-MISMATCH retry %s" % name)
                for pth in (dest, dest + ".part"):
                    try:
                        os.unlink(pth)
                    except OSError:
                        pass
                state["pct"] = 0
                state["shown"] = -10
                fetch()
                if _sha256_of(dest) != expected:
                    raise RuntimeError("sha256 mismatch: %s" % name)
            stage = os.path.join(UPDATE_STAGE_DIR, "dir_stage")
            shutil.rmtree(stage, ignore_errors=True)
            _safe_extract_zip(dest, stage)
            inner_root = inner_exe = None
            for root, dirs, files in os.walk(stage):
                if "_internal" in dirs:
                    exes = [fn for fn in files
                            if fn.lower().endswith(".exe")
                            and "clippypet" in fn.lower()]
                    if exes:
                        inner_root, inner_exe = root, exes[0]
                        break
            if not inner_root:
                raise RuntimeError("update zip missing app dir")
            app_dir = os.path.dirname(os.path.abspath(sys.executable))
            _diag("OTA-DIR staged=%s new=%s" % (inner_root, inner_exe))
            return {"staged_dir": inner_root, "app_dir": app_dir,
                    "new_exe": os.path.join(app_dir, inner_exe),
                    "zip_path": dest}

        def poll():
            if not self._ota_downloading:
                return
            if state["pct"] - state["shown"] >= 10:
                state["shown"] = state["pct"]
                txt = self.tr("ota_downloading", n=tag.lstrip("vV"),
                              pct=state["pct"])
                if state["tries"] > 1:
                    txt += "\n（第 %d/%d 次尝试）" % (state["tries"],
                                                  len(urls))
                self._ota_say(txt, buttons=dl_buttons, auto_hide_ms=None)
            self.root.after(600, poll)

        def on_done(result, err):
            self._ota_downloading = False
            self._update_busy = False
            self._ota_cancel_event = None
            if err is not None:
                logger.warning("Update dir download failed: %s", err)
                _diag("OTA-DIR-DL-FAIL %s" % _short_err(err))
                low = str(err).lower()
                if "cancelled" in low:
                    self._ota_say(self.tr("ota_cancelled"),
                                  auto_hide_ms=4000)
                elif ("sha256" in low or "checksum" in low
                      or "unsafe zip" in low):
                    self._ota_say(self.tr("ota_verify_fail"),
                                  auto_hide_ms=8000)
                else:
                    self._ota_say(self.tr("ota_dl_fail",
                                          err=_short_err(err)),
                                  auto_hide_ms=8000)
                    self._on_ota_page()
                return
            self._ota_install_dir(tag, result)

        self._ota_downloading = True
        self._bg_call(work, on_done)
        self.root.after(600, poll)

    def _ota_install_dir(self, tag, result):
        """启动 onedir 目录更新辅助脚本并退出本进程。"""
        if self._dnd_active or self._quitting:
            return
        try:
            lock = os.path.join(UPDATE_STAGE_DIR, "install.lock")
            if os.path.exists(lock) and \
                    time.time() - os.path.getmtime(lock) > 600:
                os.unlink(lock)
            pend = os.path.join(UPDATE_STAGE_DIR, "pending_update.txt")
            with open(pend, "w", encoding="utf-8") as f:
                f.write("%s\n%s\n" % (APP_VERSION, tag))
            helper = _update_helper.write_dir_update_helper(
                result["staged_dir"], result["app_dir"],
                os.path.abspath(sys.executable), result["new_exe"],
                stage_dir=UPDATE_STAGE_DIR, app_version=APP_VERSION,
                autostart_key=AUTOSTART_KEY,
                autostart_name_default=AUTOSTART_NAME,
                old_pid=os.getpid(), autostart=self.autostart_on)
            proc = subprocess.Popen(
                ["cmd", "/c", helper],
                creationflags=subprocess.CREATE_NO_WINDOW,
                close_fds=True, env=_clean_child_env())
            _diag("OTA-DIR-HELPER launched cmdpid=%s new=%s"
                  % (proc.pid, os.path.basename(result["new_exe"])))
        except Exception as e:
            logger.exception("dir update helper launch failed: %s", e)
            self._ota_say(self.tr("ota_dl_fail", err=_short_err(e)),
                          auto_hide_ms=8000)
            self._on_ota_page()
            return
        self._ota_say(self.tr("ota_restarting"), auto_hide_ms=4000)
        self.root.after(1200, self._quit_for_update)

    def _quit_for_update(self):
        """不播再见动画：尽快退出，让辅助脚本能覆盖 exe。"""
        _diag("OTA-QUIT-FOR-UPDATE")
        self._quitting = True
        self._ota_downloading = False
        self._stop_session_listener()
        self._stop_hotkey_poll()
        for job in (self.water_job, self.exercise_job, self.pomo_job,
                    self._dnd_job, self._ota_job,
                    getattr(self, "_tick_job", None)):
            if job:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        if self.bubble is not None:
            try:
                self.bubble.hide()
            except Exception:
                pass
            self.bubble = None
        try:
            self.root.destroy()
        except Exception:
            pass

    # ---------- 运行 ----------
    def quit(self):
        """播放当前皮肤的「再见」动作后退出；播放期间防重复触发。"""
        if self._quitting:
            return
        hits = getattr(self, "_cache_hits", 0)
        misses = getattr(self, "_cache_misses", 0)
        if hits + misses:
            _diag("CACHE hit=%d miss=%d rate=%.0f%% size=%d/%d"
                  % (hits, misses, 100.0 * hits / (hits + misses),
                     len(self._cache), self._cache_limit))
        self._quitting = True
        self._stop_session_listener()
        self._stop_hotkey_poll()
        if getattr(self, "_tray", None) is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        self._skin_switching = False
        self._pending_skin = None
        if self.bubble is not None:
            try:
                self.bubble.hide()
            except Exception:
                pass
            self.bubble = None
        # 取消全部定时器，避免退出动画期间触发提醒/番茄钟回调
        for job in (self.water_job, self.exercise_job, self.pomo_job,
                    self._dnd_job, self._ota_job,
                    getattr(self, "_tick_job", None)):
            if job:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        if self._dnd_active:
            self._pause_animation()
            self._do_exit()
        else:
            self.play_semantic("goodbye", on_done=self._do_exit, full=True, priority=20)

    def _do_exit(self):
        self._stop_session_listener()
        self._stop_hotkey_poll()
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        # 等窗口映射、位置生效后再弹欢迎气泡（否则 anchor 是 (0,0)，
        # 气泡会出现在屏幕左上角，与 clippy 相距甚远）
        self.root.after(600, self._greet)
        self._schedule_auto_update(9000)   # OTA: 启动后稍候检查一次
        pending = _consume_update_failed_marker()
        if pending:
            _diag("OTA-MARKER ver=%s" % pending)
            self.root.after(1500, lambda v=pending: self._ota_say(
                self.tr("ota_install_uncertain", n=v), auto_hide_ms=12000))
        ok = _consume_update_success_marker()
        if ok and not pending:
            from_ver, _tag = ok
            if from_ver and from_ver != APP_VERSION:
                _diag("OTA-UPDATED from=%s to=%s" % (from_ver, APP_VERSION))
                self.root.after(1800, lambda v=from_ver: self._ota_say(
                    self.tr("ota_updated_ok", n=APP_VERSION, old=v),
                    auto_hide_ms=8000))
        try:
            _diag("MAINLOOP-START")
        except Exception:
            pass
        self.root.mainloop()


_bubble._h['key_vk'] = ClippyPet._key_vk


if __name__ == "__main__":
    import atexit
    _set_dpi_awareness()
    _install_excepthook()
    _sweep_stale_mei()
    if _acquire_single_instance() != 0:
        if _signal_existing_instance():
            sys.exit(0)          # 已在运行：唤起它，而不是弹框
        _already_running_notice()
        sys.exit(0)
    _diag("START")
    atexit.register(lambda: _diag("EXIT-atexit"))
    app = ClippyPet()
    _diag("WINDOW-CREATED")
    app.run()
    _diag("AFTER-MAINLOOP")

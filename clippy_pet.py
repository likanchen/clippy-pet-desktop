# -*- coding: utf-8 -*-
"""
Clippy 桌面宠物 v0.2.6 —— 官方 Clippy 素材逐帧动画 + 换肤/提醒/番茄钟/快捷键
素材: smore-inc/clippy.js 官方 Clippy agent (map.png 精灵表 + agent.js 动画定义)
功能: 喝水提醒 / 锻炼提醒 / 番茄钟 / 交互动作 / 拖动 / 右键菜单 / 中英文切换。
运行: python clippy_pet.py    （依赖 Pillow：pip install Pillow）
"""
import base64
import collections
import io
import json
import os
import hashlib
import random
import queue
import re
import shutil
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

from PIL import (Image, ImageDraw, ImageFilter, ImageFont,
                 ImageOps, ImageTk)
import clippy_ota
from clippy_ota import (_parse_version, _is_newer, _short_err, _fetch_release_latest,
                        _pick_update_assets, _expected_sha256, _expected_digest,
                        _is_allowed_update_url, _sha256_of, _download_to,
                        _apply_mirror, _notes_excerpt, _release_notes_text,
                        _classify_update_error)

from clippy_win import (_set_dpi_awareness, _virtual_screen,
                        _clean_child_env, _mei_pid_candidates)

__all__ = ["_parse_version", "_notes_excerpt", "urllib"]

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
APP_VERSION = "0.2.13"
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


def _validate_settings(data):
    """Normalize external JSON before any values reach Tk or timers."""
    if not isinstance(data, dict):
        return {}
    out = {}
    for key in ("pin_on", "dnd_on", "water_enabled", "exercise_enabled",
                "hotkey_on", "sound_on", "auto_check_update", "quiet_enabled",
                "quiet2_enabled"):
        if type(data.get(key)) is bool:
            out[key] = data[key]
    for key, choices in (("lang", ("zh", "en")),
                         ("skin", tuple(s[0] for s in SKINS)),
                         ("sound_choice", SOUND_KEYS)):
        if isinstance(data.get(key), str) and data[key] in choices:
            out[key] = data[key]
    for key in ("last_update_check", "ota_dismissed"):
        v = data.get(key)
        if isinstance(v, str) and 0 < len(v) <= 32:
            out[key] = v
    mirror = data.get("update_mirror")
    if isinstance(mirror, str) and 0 < len(mirror) <= 200:
        out["update_mirror"] = mirror
    hours = data.get("update_check_hours")
    if type(hours) is int and 1 <= hours <= 168:
        out["update_check_hours"] = hours
    for key, lo, hi in (("pos_x", -100000, 100000),
                        ("pos_y", -100000, 100000),
                        ("quiet_start", 0, 23),
                        ("quiet_end", 0, 23),
                        ("quiet2_start", 0, 23),
                        ("quiet2_end", 0, 23),
                        ("snooze_min", 1, 180)):
        v = data.get(key)
        if type(v) is int and lo <= v <= hi:
            out[key] = v
    zoom = data.get("zoom")
    if type(zoom) in (int, float) and zoom in ZOOM_STEPS:
        out["zoom"] = zoom
    for key in ("water_interval_min", "exercise_interval_min",
                "pomo_work_min", "pomo_break_min"):
        if type(data.get(key)) is int and 1 <= data[key] <= 180:
            out[key] = data[key]
    hotkeys = data.get("hotkey_map")
    if isinstance(hotkeys, dict):
        valid = {}
        for action, combo in hotkeys.items():
            if action not in DEFAULT_HOTKEYS or not isinstance(combo, dict):
                continue
            mods, key = combo.get("mods"), combo.get("key")
            if (isinstance(mods, list) and all(isinstance(m, str) and
                    m in HK_MOD_KEYS for m in mods) and isinstance(key, str)
                    and ClippyPet._key_vk(key)):
                valid[action] = {"mods": list(dict.fromkeys(mods)), "key": key}
        out["hotkey_map"] = valid
    return out


def _load_settings():
    path = SETTINGS_FILE
    if not os.path.exists(path) and os.path.exists(LEGACY_SETTINGS_FILE):
        path = LEGACY_SETTINGS_FILE   # 首次运行：迁移旧用户数据目录的设置
    try:
        with open(path, encoding="utf-8") as f:
            return _validate_settings(json.load(f))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.exception("Cannot load settings: %s", path)
        backup = path + ".bak"
        if os.path.exists(backup):
            try:
                with open(backup, encoding="utf-8") as f:
                    out = _validate_settings(json.load(f))
                logger.warning("Restored settings from backup: %s", backup)
                return out
            except (OSError, ValueError):
                logger.exception("Cannot load settings backup: %s", backup)
        return {}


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
    except Exception:
        logger.exception("single-instance check failed; continuing anyway")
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
                        alive = True
                        break                    # 进程存活，跳过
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


def _install_skin_zip(zip_path, sid, expected=None):
    """校验（可选 sha256）并解压皮肤 zip 到 <skin_root>/<sid>。
    原子性：先解到 <sid>.tmp 再整体 move；成功返回真实目录。"""
    import shutil
    if expected and _sha256_of(zip_path) != expected:
        raise RuntimeError("sha256 mismatch: %s" % os.path.basename(zip_path))
    root = _skin_root()
    os.makedirs(root, exist_ok=True)
    tmp = os.path.join(root, sid + ".tmp")
    real = os.path.join(root, sid)
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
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
    （rover 是黄褐色的狗，不含绿色本体；洋红/青色幕皮肤不受影响）。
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
def _in_quiet_range(hour, start, end):
    """hour/start/end 为 0-23 整数；支持跨午夜时段（如 22→8）。start==end 不生效。"""
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _quiet_seconds_left(ts, start, end):
    """ts 时刻处于安静时段内时，距结束还有多少秒（至少 1）；否则 0。"""
    lt = time.localtime(ts)
    if not _in_quiet_range(lt.tm_hour, start, end):
        return 0
    end_today = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday,
                             end, 0, 0, -1, -1, -1))
    if end_today <= ts:
        end_today += 86400
    return max(1, int(end_today - ts))


def _write_update_helper(staged, target, old_pid=None, new_target=None,
                         autostart=False, cleanup=(),
                         autostart_name=None):
    """写「等旧进程退出→放新 exe→重启（带兜底）」辅助脚本，返回其路径。
    target=正在运行的旧 exe；new_target=新 exe 路径（默认原地覆盖 target）。
    版本命名 exe 升级时 new_target 为新版本文件名：验证新进程存活后删除旧
    exe/cleanup 中的历史版本文件，并在 autostart 开启时把 Run 注册表项改指
    新路径。失败路径写 marker、清锁，绝不启动旧内容。mbcs 编码兼容中文路径。"""
    os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
    helper = os.path.join(UPDATE_STAGE_DIR, "install_update.cmd")
    fail_marker = os.path.join(UPDATE_STAGE_DIR, "update_failed.txt")
    log_path = os.path.join(UPDATE_STAGE_DIR, "install.log")
    old_base = os.path.basename(target)
    new_target = new_target or target
    new_base = os.path.basename(new_target)
    lock = os.path.join(UPDATE_STAGE_DIR, "install.lock")
    wait_block = []
    if old_pid:
        wait_block = [
            "set /a n=0",
            ":wait",
            "set cnt=0",
            # 等「所有同名 exe 进程」退出：onefile 的 bootloader 父进程与子
            # 进程同名，只等 old_pid 会漏父进程（真机曾因此弹 Python DLL 错）
            'for /f %%a in (\'tasklist /NH /FI "IMAGENAME eq '
            + old_base
            + '" 2^>nul ^| find /c /v ""\') do set cnt=%%a',
            'if "%cnt%"=="0" goto wait_done',
            "ping -n 2 127.0.0.1 >nul",
            "set /a n+=1",
            "if %n% lss 15 goto wait",
            ":wait_done",
        ]
    new_abs = os.path.abspath(new_target)
    in_place = os.path.normcase(new_abs) == os.path.normcase(
        os.path.abspath(target))
    bak_path = new_target + ".bak"
    backup_lines = []
    restore_on_fail = []
    if in_place:
        # 原地覆盖升级：先把旧 exe 备份为 .bak，新版本启动失败时回滚它
        backup_lines = ['if exist "%s" copy /y "%s" "%s" >nul'
                        % (new_target, new_target, bak_path)]
        restore_on_fail = [
            'if exist "%s" copy /y "%s" "%s" >nul' % (bak_path, bak_path, new_target),
            'if exist "%s" start "" "%s"' % (bak_path, new_target),
        ]
    else:
        # 版本命名升级：旧 exe 仍在，启动失败时回退启动旧版本
        restore_on_fail = ['if exist "%s" start "" "%s"' % (target, target)]
    copy_block = [
        "set /a c=0",
        ":copy",
        'copy /y "%s" "%s" >nul' % (staged, new_target),
        "if not errorlevel 1 goto copied",
        "set /a c+=1",
        "if %c% lss 4 goto copy_wait",
        # 覆盖失败（exe 仍被锁等）：写 marker、清锁、退出，绝不启动旧内容
        '>> "%s" echo copy FAILED' % log_path,
        *restore_on_fail,
        'echo %s > "%s"' % (APP_VERSION, fail_marker),
        'del /q "%s"' % lock,
        "exit /b",
        ":copy_wait",
        "ping -n 3 127.0.0.1 >nul",
        "goto copy",
        ":copied",
        'del /q "%s"' % staged,
        '>> "%s" echo copied OK' % log_path,
    ]
    ok_block = []
    if autostart and not in_place:
        ok_block.append(
            'reg add "HKCU\\%s" /v %s /t REG_SZ /d "\\"%s\\"" /f >nul 2>nul'
            % (AUTOSTART_KEY, autostart_name or AUTOSTART_NAME, new_target))
    stale = []
    seen = set()
    for p in [target] + list(cleanup):
        ap = os.path.abspath(p)
        key = os.path.normcase(ap)
        if key == os.path.normcase(new_abs) or key in seen:
            continue
        seen.add(key)
        stale.append(ap)
    for p in stale:
        ok_block.append('del /q "%s" >nul 2>nul' % p)
    if in_place:
        ok_block.append('del /q "%s" >nul 2>nul' % bak_path)
    ok_block.append('>> "%s" echo new process started OK' % log_path)
    with open(helper, "w", encoding="mbcs", errors="replace") as f:
        f.write("\r\n".join([
            "@echo off",
            # PyInstaller onefile 父进程给子进程注入这些环境变量；helper/新 exe
            # 若继承它们，会被新 bootloader 当作「旧 _MEI 的子进程」而不解包，
            # 直接加载已被清理的旧 _MEI 目录 → Failed to load Python DLL。
            'set "_PYI_APPLICATION_HOME_DIR="',
            'set "_PYI_PARENT_PROCESS_LEVEL="',
            'set "_PYI_ARCHIVE_FILE="',
            'set "_PYI_SPLASH_IPC="',
            'set "_MEIPASS="',
            'set "_MEIPASS2="',
            'if exist "%s" exit /b' % lock,
            'echo %%RANDOM%% > "%s"' % lock,
            '> "%s" echo helper start ver=%s' % (log_path, APP_VERSION),
            *wait_block,
            *backup_lines,
            *copy_block,
            'start "" "%s"' % new_target,
            "ping -n 8 127.0.0.1 >nul",
            'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
            % (new_base, new_base),
            "if not errorlevel 1 goto ok",
            'explorer.exe "%s"' % new_target,
            "ping -n 8 127.0.0.1 >nul",
            'tasklist /FI "IMAGENAME eq %s" 2>nul | find "%s" >nul'
            % (new_base, new_base),
            "if not errorlevel 1 goto ok",
            '>> "%s" echo start failed, restoring old version' % log_path,
            *restore_on_fail,
            'echo %s > "%s"' % (APP_VERSION, fail_marker),
            'del /q "%s"' % lock,
            "exit /b",
            ":ok",
            *ok_block,
            'del /q "%s"' % lock,
            "exit /b",
        ]) + "\r\n")
    return helper


# 按需合成提示音 WAV（USER_DATA_DIR/sounds/ 下只生成一次并缓存）；失败返回 None
def _ensure_sound_wav(key):
    if key not in SOUND_TONES:
        return None
    try:
        path = os.path.join(USER_DATA_DIR, "sounds", key + ".wav")
        if os.path.exists(path):
            return path
        import math
        import struct
        import wave
        rate = 22050
        frames = bytearray()
        for freq, dur in SOUND_TONES[key]:
            for i in range(int(round(rate * dur))):
                t = i / rate
                if freq <= 0.0:
                    s = 0.0                     # 静音间隔
                else:
                    # 指数衰减包络 × 正弦（起点为 0，无爆音）
                    s = 0.6 * math.exp(-4.0 * t / dur) \
                        * math.sin(2 * math.pi * freq * t)
                frames += struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return path
    except Exception:
        logger.exception("Cannot synthesize sound: %s", key)
        return None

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
        "ota_onedir_page": "检测到目录版安装（onedir）。\n单文件覆盖更新仅适用于单文件版；\n请从下载页取目录包解压覆盖。",
        "menu_mirror": "更新镜像前缀…",
        "menu_update_interval": "自动检查间隔",
        "ota_mirror_bad": "镜像前缀须以 http:// 或 https:// 开头。",
        "ota_mirror_set": "镜像设置已保存：{v}\n（下次下载生效）",
        "btn_ok": "确定",
        "btn_cancel": "取消",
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
        "settings_hotkeys": "快捷键设置...",
        "hotkey_title": "快捷键设置",
        "hotkey_press": "请按下新的组合键（需含 Ctrl/Shift/Alt）",
        "hotkey_btn_edit": "修改",
        "hotkey_btn_reset": "恢复默认",
        "hotkey_btn_close": "关闭",
        "hotkey_need_mod": "快捷键至少需要 Ctrl / Shift / Alt 之一",
        "hotkey_conflict": "该组合键已被「{n}」使用",
        "tray_toggle": "显示/隐藏 Clippy",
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
        "ota_onedir_page": "Directory (onedir) install detected.\nSingle-file overwrite updates only apply to the single-file build;\nplease download the dir zip from the release page and replace the folder.",
        "menu_mirror": "Update mirror prefix...",
        "menu_update_interval": "Auto-check interval",
        "ota_mirror_bad": "Mirror prefix must start with http:// or https://.",
        "ota_mirror_set": "Mirror saved: {v}\n(applies to the next download)",
        "btn_ok": "OK",
        "btn_cancel": "Cancel",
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
        "settings_hotkeys": "Hotkeys...",
        "hotkey_title": "Hotkey settings",
        "hotkey_press": "Press the new combination (needs Ctrl/Shift/Alt)",
        "hotkey_btn_edit": "Edit",
        "hotkey_btn_reset": "Reset defaults",
        "hotkey_btn_close": "Close",
        "hotkey_need_mod": "A hotkey needs at least one of Ctrl / Shift / Alt",
        "hotkey_conflict": "Already used by {n}",
        "tray_toggle": "Show/hide Clippy",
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


class SpeechBubble(tk.Toplevel):
    """Clippy 风格白色气泡（与设置对话框同一渲染技术）：
    白底圆角矩形 + 黑边 + 三角尾巴正对 Clippy，标题/文本/按钮整张
    Pillow 渲染成不透明 PNG，按钮/关闭用 Canvas 点击热区。
    所有通知/对话框统一此气泡样式。"""
    BG = "#FF00FF"           # 窗口底色 = 色键（图片圆角外也为此色 → 透明）

    def __init__(self, master, text, buttons, on_action, hide_cb,
                 auto_hide_ms=None, anchor=None, title="回形针助手",
                 accent=None):
        super().__init__(master)
        self.on_action = on_action
        self.hide_cb = hide_cb
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        # Windows 色键透明：图片中 MAGENTA 像素显示为透明
        self.attributes("-transparentcolor", "magenta")
        self.configure(bg=self.BG)
        self._auto_job = None

        f_text = _load_font(11)
        f_title = _load_font(11)

        # ---- 测量排版 ----
        wrap_px = 220
        lines = _wrap_text(text, f_text, wrap_px)
        line_h = max(16, f_text.getbbox("中")[3] + 5)
        text_h = len(lines) * line_h + 4
        text_w = max((f_text.getlength(l) for l in lines), default=0)
        btns_total = (len(buttons) * 92 + (len(buttons) - 1) * 10) if buttons else 0
        body_w = max(200, min(int(text_w) + 36, wrap_px + 36),
                     btns_total + 24, int(f_title.getlength(title)) + 60)
        body_h = 40 + text_h + (40 if buttons else 10)

        # ---- 摆放（统一四方位 + 尾巴正对 Clippy）----
        vx, vy, sw, sh = _virtual_screen()
        # 用 Clippy 实际窗口尺寸（默认 150% 缩放≠硬编码 248×186），
        # 使尾巴正对 Clippy 中心
        cw = master.winfo_width() or 248
        ch = master.winfo_height() or 186
        if anchor:
            cx, cy = anchor
        else:
            cx, cy = vx + sw - cw - 40, vy + sh - ch - 40
        bx, by, w2, h2, edge, tp, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, body_w, body_h, vx, vy, sw, sh)
        self._ox, self._oy = ox, oy
        self._body_w, self._body_h = body_w, body_h
        self._tail_edge, self._tail_pos = edge, tp

        # ---- 整张渲染气泡 PNG ----
        self._photo = tk.PhotoImage(
            master=self,
            data=render_speech_png(w2, h2, body_w, body_h, title, lines,
                                   buttons, edge, tp, accent=accent))
        cv = tk.Canvas(self, width=int(round(w2 * UI_SCALE)),
                       height=int(round(h2 * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(int(round(w2 * UI_SCALE)) // 2,
                        int(round(h2 * UI_SCALE)) // 2, image=self._photo)

        # ---- 点击热区 ----
        self._buttons = []
        if buttons:
            x0 = body_w // 2 - btns_total // 2 + ox
            by0 = body_h - 34 + oy
            for _label, key in buttons:
                self._buttons.append(((int(x0 * UI_SCALE), int(by0 * UI_SCALE),
                                   int((x0 + 92) * UI_SCALE),
                                   int((by0 + 24) * UI_SCALE)), key))
                x0 += 102
        self._close_rect = (int((body_w - 36 + ox) * UI_SCALE),
                              int((8 + oy) * UI_SCALE),
                              int((body_w - 8 + ox) * UI_SCALE),
                              int((30 + oy) * UI_SCALE))
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)

        self.geometry(f"+{bx}+{by}")
        if auto_hide_ms:
            self._auto_job = self.after(auto_hide_ms, self.hide)

    def _in_rect(self, px, py, r):
        x1, y1, x2, y2 = r
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        for rect, key in self._buttons:
            if self._in_rect(e.x, e.y, rect):
                self.hide()
                # 先隐藏气泡再触发回调：若先 on_action，其内部 say() 会创建新气泡
                # 并赋给 self.bubble，随后旧气泡 hide() -> hide_cb() 无条件把
                # self.bubble 置 None，抹掉新气泡引用（孤儿气泡/叠屏）。
                if callable(self.on_action):
                    self.on_action(key)
                return
        if self._in_rect(e.x, e.y, self._close_rect):
            self.hide()

    def _on_motion(self, e):
        over = any(self._in_rect(e.x, e.y, r) for r, _ in self._buttons) \
            or self._in_rect(e.x, e.y, self._close_rect)
        self._cv.config(cursor="hand2" if over else "")

    def hide(self):
        if self._auto_job is not None:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        try:
            if callable(self.hide_cb):
                self.hide_cb()
            self.destroy()
        except Exception:
            pass


TAIL_LEN = 22              # 三角尾巴伸出长度（px）
BODY_X0, BODY_Y0, BODY_X1, BODY_Y1 = 4, 4, 296, 148
MAGENTA = (255, 0, 255)     # 窗口透明键控色（-transparentcolor）

# 开机自启动（注册表 HKCU Run 键，用户级免管理员）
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


class _ScaledDraw:
    """ImageDraw 代理：把所有绘图坐标/线宽按 UI_SCALE 放大，
    字体本身已由 _load_font 放大，这里只处理坐标。渲染函数仍用原始
    逻辑坐标书写，无需逐处修改。"""
    def __init__(self, img, scale=None):
        self._d = ImageDraw.Draw(img)
        self.s = UI_SCALE if scale is None else scale

    def _box(self, xy):
        return [int(round(v * self.s)) for v in xy]

    def _pts(self, xy):
        return [(int(round(x * self.s)), int(round(y * self.s)))
                for x, y in xy]

    def text(self, xy, *a, **kw):
        return self._d.text((int(round(xy[0] * self.s)),
                             int(round(xy[1] * self.s))), *a, **kw)

    def textbbox(self, xy, *a, **kw):
        return self._d.textbbox((int(round(xy[0] * self.s)),
                                 int(round(xy[1] * self.s))), *a, **kw)

    def textlength(self, text, font=None):
        return self._d.textlength(text, font=font)

    def rounded_rectangle(self, xy, radius=0, width=1, **kw):
        return self._d.rounded_rectangle(
            self._box(xy), radius=max(1, int(round(radius * self.s))),
            width=max(1, int(round(width * self.s))), **kw)

    def rectangle(self, xy, width=1, **kw):
        return self._d.rectangle(
            self._box(xy), width=max(1, int(round(width * self.s))), **kw)

    def line(self, xy, width=1, **kw):
        pts = xy if (xy and isinstance(xy[0], (list, tuple))) else [xy]
        return self._d.line(self._pts(pts),
                            width=max(1, int(round(width * self.s))), **kw)

    def polygon(self, xy, **kw):
        return self._d.polygon(self._pts(xy), **kw)

    def ellipse(self, xy, width=1, **kw):
        return self._d.ellipse(
            self._box(xy), width=max(1, int(round(width * self.s))), **kw)


def _tl():
    """按 UI 缩放的尾巴长度。"""
    return max(1, int(round(TAIL_LEN * UI_SCALE)))


def _punch_transparent(img, body_box, tri, radius=16, scale=1.0):
    """把气泡形状（圆角矩形 + 三角尾巴）之外的所有像素强制填充为
    纯 MAGENTA 色键（抗锯齿边缘二值化）——窗口用
    `-transparentcolor magenta` 时形状外区域系统级透明。
    气泡形状直接画进图像内部：视觉对齐完全由图像决定，
    不再依赖 SetWindowRgn 裁剪，彻底消除"气泡与边框偏移"。"""
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([int(v * scale) for v in body_box],
                         radius=max(1, int(round(radius * scale))), fill=255)
    md.polygon([(int(x * scale), int(y * scale)) for x, y in tri], fill=255)
    mask = mask.point(lambda v: 255 if v > 127 else 0)  # 二值化防混色
    bg = Image.new("RGB", img.size, MAGENTA)
    img.paste(bg, (0, 0), ImageOps.invert(mask))
    return img


def _wrap_text(text, font, max_px):
    """按词/字符贪心换行，返回行列表（Pillow 文本自动换行替代）。"""
    lines = []
    for para in str(text).split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            trial = (cur + " " + w).strip()
            if font.getlength(trial) <= max_px or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


_FONT_CACHE = {}     # 字体缓存：同字号只加载一次（弹气泡复用）
# 高 DPI 感知：气泡字体/坐标统一按系统 DPI 缩放（96 DPI = 1x）
UI_SCALE = 1.0


def _set_ui_scale(root):
    """根据主窗口实际 DPI 计算 UI 缩放系数（96 DPI 为 1x，上限 2.5）。"""
    global UI_SCALE
    try:
        dpi = root.winfo_fpixels("1i")
        UI_SCALE = max(1.0, min(2.5, float(dpi) / 96.0))
    except Exception:
        UI_SCALE = 1.0
    return UI_SCALE





def _menu_font(size=10, bold=False):
    """右键菜单字体：按 UI 缩放放大，保证高分屏可读。"""
    px = max(9, int(round(size * UI_SCALE)))
    return ("Microsoft YaHei UI", px, "bold") if bold else (
        "Microsoft YaHei UI", px)

def _load_font(size):
    """加载系统中文/英文字体，失败回退默认字体。结果按字号缓存。"""
    size = max(8, int(round(size * UI_SCALE)))
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
                 "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc"):
        if os.path.exists(path):
            try:
                font = ImageFont.truetype(path, size)
                _FONT_CACHE[size] = font
                return font
            except OSError:
                continue
    _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def _draw_button(d, x1, y1, x2, y2, text, font):
    """Pillow 绘制 Windows 风格按钮（浅灰底 + 顶部高光 + 黑字）。"""
    d.rounded_rectangle([x1, y1, x2, y2], radius=5,
                        fill=(235, 235, 235), outline=(90, 90, 90), width=1)
    d.line([(x1 + 3, y1 + 1), (x2 - 3, y1 + 1)], fill=(255, 255, 255))
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((x1 + x2) / 2 - tw / 2 - bbox[0],
            (y1 + y2) / 2 - th / 2 - bbox[1]),
           text, font=font, fill=(16, 16, 16))


def render_bubble_png(w, h, title, work_label, break_label,
                      ok_text, cancel_text, tail_edge="bottom",
                      tail_pos=158, single=False):
    """整张渲染原版 Clippy 风格气泡：淡黄底圆角矩形 + 黑边 + 三角尾巴。
    尾巴可朝下/上/左/右（tail_edge），tail_pos 为尾巴在对边上正对
    Clippy 中心的坐标。圆角外填充 MAGENTA 色键（窗口透明），
    单图层不透明 PNG——无 alpha 混色、无图层错位、无控件溢出。"""
    CREAM = (247, 247, 200)   # 原版 Clippy 气泡经典淡黄底
    BLACK = (16, 16, 16)
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(13)
    f_body = _load_font(11)
    f_btn = _load_font(11)

    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos

    # 气泡主体：淡黄底圆角矩形 + 黑边框（随尾巴方向平移）
    d.rounded_rectangle([BODY_X0 + ox, BODY_Y0 + oy,
                         BODY_X1 + ox, BODY_Y1 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    # 三角尾巴（淡黄填充 + 两条斜边黑线，正对 Clippy 中心）
    if tail_edge == "bottom":
        tri = [(tp - 13, 148), (tp + 13, 148), (tp, 170)]
    elif tail_edge == "top":
        tri = [(tp - 13, 26), (tp + 13, 26), (tp, 4)]
    elif tail_edge == "left":
        tri = [(26, tp - 13), (26, tp + 13), (4, tp)]
    else:  # right
        tri = [(296, tp - 13), (296, tp + 13), (318, tp)]
    d.polygon(tri, fill=CREAM)
    # 盖掉圆角矩形底边黑线在三角根部的残留（原版无此横线）
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)

    # 标题 / 标签（随 body 平移）
    d.text((150 + ox, 26 + oy), title, font=f_title, fill=BLACK, anchor="mm")
    d.text((28 + ox, 59 + oy), work_label, font=f_body, fill=BLACK, anchor="lm")
    if not single:
        d.text((28 + ox, 93 + oy), break_label, font=f_body,
               fill=BLACK, anchor="lm")
    # 输入框白底（无边框 Entry 将叠放其上）
    d.rectangle([168 + ox, 46 + oy, 242 + ox, 72 + oy],
                fill=(255, 255, 255), outline=(128, 128, 128))
    if not single:
        d.rectangle([168 + ox, 80 + oy, 242 + ox, 106 + oy],
                    fill=(255, 255, 255), outline=(128, 128, 128))
    # 按钮
    _draw_button(d, 72 + ox, 112 + oy, 138 + ox, 140 + oy, ok_text, f_btn)
    _draw_button(d, 162 + ox, 112 + oy, 228 + ox, 140 + oy, cancel_text, f_btn)

    # 形状外强制填充色键（与绘制用同一圆角矩形/三角形几何）
    _punch_transparent(img, [BODY_X0 + ox, BODY_Y0 + oy,
                             BODY_X1 + ox, BODY_Y1 + oy], tri, scale=UI_SCALE)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def render_speech_png(w, h, body_w, body_h, title, lines, buttons,
                      tail_edge, tail_pos, accent=None):
    """整张渲染 Clippy 风格消息气泡：淡黄底圆角矩形 + 黑边 + 三角尾巴
    + 标题/关闭 ✕/多行正文/按钮。圆角外填充 MAGENTA 色键（窗口透明），
    单图层不透明 PNG。w/h 为窗口尺寸（含尾巴）。"""
    CREAM = (247, 247, 200)   # 原版 Clippy 气泡经典淡黄底
    BLACK = (16, 16, 16)
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(11)
    f_text = _load_font(11)
    f_btn = _load_font(11)

    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos

    # 气泡主体
    d.rounded_rectangle([4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    # 三角尾巴
    if tail_edge == "bottom":
        tri = [(tp - 13, body_h - 4 + oy), (tp + 13, body_h - 4 + oy),
               (tp, body_h - 4 + oy + TAIL_LEN)]
    elif tail_edge == "top":
        tri = [(tp - 13, 4 + oy), (tp + 13, 4 + oy), (tp, 4 + oy - TAIL_LEN)]
    elif tail_edge == "left":
        tri = [(4 + ox, tp - 13), (4 + ox, tp + 13), (4 + ox - TAIL_LEN, tp)]
    else:  # right
        tri = [(body_w - 4 + ox, tp - 13), (body_w - 4 + ox, tp + 13),
               (body_w - 4 + ox + TAIL_LEN, tp)]
    d.polygon(tri, fill=CREAM)
    # 盖掉圆角矩形底边黑线在三角根部的残留（原版无此横线）
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)

    # 标题 + 关闭 X（用线条绘制，避免字体缺字符显示方框）
    d.text((18 + ox, 14 + oy), title, font=f_title,
           fill=accent if accent else (64, 64, 64))
    if accent:
        _tw = f_title.getlength(title)
        d.line([(18 + ox, 31 + oy), (18 + ox + _tw, 31 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 22 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=(128, 128, 128), width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=(128, 128, 128), width=1)
    # 正文（多行）
    y = 34 + oy
    line_h = max(16, f_text.getbbox("中")[3] + 5)
    for ln in lines:
        d.text((18 + ox, y), ln, font=f_text, fill=(26, 26, 26))
        y += line_h
    # 按钮（底部居中）
    if buttons:
        bw, bh, gap = 92, 24, 10
        total = len(buttons) * bw + (len(buttons) - 1) * gap
        x0 = body_w // 2 - total // 2 + ox
        by0 = body_h - 34 + oy
        for label, _k in buttons:
            _draw_button(d, x0, by0, x0 + bw, by0 + bh, label, f_btn)
            x0 += bw + gap

    # 形状外强制填充色键（与绘制用同一圆角矩形/三角形几何）
    _punch_transparent(img, [4 + ox, 4 + oy, body_w - 4 + ox,
                             body_h - 4 + oy], tri, scale=UI_SCALE)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")




def _pick_side(cx, cy, cw, ch, sw, sh, w, h, vx=0, vy=0):
    """所有弹出对话框共用的四方位摆放策略（vx/vy 为虚拟桌面原点，多屏非 0）：
    优先 Clippy 上方 → 下方 → 左侧 → 右侧，紧贴对应边（6px 间隙），
    贴屏边自动翻转方位，虚拟桌面内夹紧。返回 (side, bx, by)。"""
    if cy - h - 6 >= vy + 4:
        side, bx, by = "top", cx + cw // 2 - w // 2, cy - h - 6
    elif cy + ch + 6 + h <= vy + sh - 4:
        side, bx, by = "bottom", cx + cw // 2 - w // 2, cy + ch + 6
    elif cx - w - 6 >= vx + 4:
        side, bx, by = "left", cx - w - 6, cy + ch // 2 - h // 2
    elif cx + cw + 6 + w <= vx + sw - 4:
        side, bx, by = "right", cx + cw + 6, cy + ch // 2 - h // 2
    else:
        side, bx, by = "top", cx + cw // 2 - w // 2, max(vy + 4, cy - h - 6)
    bx = max(vx + 4, min(bx, vx + sw - w - 4))
    by = max(vy + 4, min(by, vy + sh - h - 4))
    return side, bx, by


def plan_tail_bubble(cx, cy, cw, ch, body_w, body_h, vx=None, vy=None,
                     sw=None, sh=None):
    """通用「带尾巴气泡」摆放：气泡紧贴宠物对应边，尾巴尖正对宠物中心。
    返回 (bx, by, w2, h2, edge, tail_pos, ox, oy)；edge 是尾巴所在边
    （bottom 表示气泡在宠物上方），ox/oy 为尾巴占位偏移。"""
    if vx is None:
        vx, vy, sw, sh = _virtual_screen()
    side, bx, by = _pick_side(
        cx, cy, cw, ch, sw, sh,
        body_w + TAIL_LEN, body_h + TAIL_LEN, vx, vy)
    if side == "top":
        edge, ox, oy, w2, h2 = "bottom", 0, 0, body_w, body_h + TAIL_LEN
    elif side == "bottom":
        edge, ox, oy, w2, h2 = "top", 0, TAIL_LEN, body_w, body_h + TAIL_LEN
    elif side == "left":
        edge, ox, oy, w2, h2 = "right", 0, 0, body_w + TAIL_LEN, body_h
    else:
        edge, ox, oy, w2, h2 = "left", TAIL_LEN, 0, body_w + TAIL_LEN, body_h
    bx = max(vx + 4, min(bx, vx + sw - w2 - 4))
    by = max(vy + 4, min(by, vy + sh - h2 - 4))
    if edge in ("bottom", "top"):
        tp = cx + cw // 2 - bx
        tp = max(30, min(tp, w2 - 30))
    else:
        tp = cy + ch // 2 - by
        tp = max(30, min(tp, h2 - 30))
    return bx, by, w2, h2, edge, tp, ox, oy


def plan_bubble_placement(cx, cy, cw, ch, sw, sh):
    """带尾巴设置气泡的摆放：方位由 _pick_side 统一决策，
    再细化尾巴几何——尾巴尖紧贴 Clippy 对应边，正对 Clippy 中心。
    返回 (x, y, w, h, tail_edge, tail_pos)。"""
    # 设置气泡固定 300×196（与渲染几何一致）
    W, H = 300, 196
    TL = TAIL_LEN
    # 左右摆放时窗口更宽（含尾巴），判定用实际窗口宽
    side, _, _ = _pick_side(cx, cy, cw, ch, sw, sh, W + TL, H)
    if side == "top":
        edge, w2, h2 = "bottom", W, H
        bx, by = cx + cw // 2 - 160, cy - 172
    elif side == "bottom":
        edge, w2, h2 = "top", W, H
        bx, by = cx + cw // 2 - 160, cy + ch - 4
    elif side == "left":
        edge, w2, h2 = "right", W + TL, H
        bx, by = cx - W - TL, cy + ch // 2 - H // 2
    else:  # right
        edge, w2, h2 = "left", W + TL, H
        bx, by = cx + cw - 4, cy + ch // 2 - H // 2
    bx = max(4, min(bx, sw - w2 - 4))
    by = max(4, min(by, sh - h2 - 4))
    # 尾巴正对 Clippy 中心（窗口内坐标，夹紧在安全范围）
    if edge in ("bottom", "top"):
        tp = cx + cw // 2 - bx
        tp = max(40, min(tp, w2 - 40))
    else:
        tp = cy + ch // 2 - by
        tp = max(40, min(tp, h2 - 40))
    return bx, by, w2, h2, edge, tp


def _menu_layout(sections, body_w=0):
    """计算设置气泡菜单行位置。rows: (kind, text, key, y)，kind=header/item/close。"""
    rows = []
    y = 40
    for header, items in sections:
        if header:
            rows.append(("header", header, "", y))
            y += 22
        for label, key in items:
            rows.append(("item", label, key, y))
            y += 30
        y += 4
    close_y = y + 2
    rows.append(("close", "", "", close_y))
    return rows, close_y + 24 + 12


def render_menu_png(w, h, body_w, body_h, title, sections, close_label,
                    tail_edge, tail_pos, accent=None):
    """渲染设置气泡菜单（竖直列表）：与 SpeechBubble 同一套淡黄气泡+尾巴风格。"""
    CREAM = (247, 247, 200)
    BLACK = (16, 16, 16)
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(12)
    f_head = _load_font(10)
    f_item = _load_font(11)
    f_btn = _load_font(11)
    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos
    d.rounded_rectangle([4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    if tail_edge == "bottom":
        tri = [(tp - 13, body_h - 4 + oy), (tp + 13, body_h - 4 + oy),
               (tp, body_h - 4 + oy + TAIL_LEN)]
    elif tail_edge == "top":
        tri = [(tp - 13, 4 + oy), (tp + 13, 4 + oy), (tp, 4 + oy - TAIL_LEN)]
    elif tail_edge == "left":
        tri = [(4 + ox, tp - 13), (4 + ox, tp + 13), (4 + ox - TAIL_LEN, tp)]
    else:
        tri = [(body_w - 4 + ox, tp - 13), (body_w - 4 + ox, tp + 13),
               (body_w - 4 + ox + TAIL_LEN, tp)]
    d.polygon(tri, fill=CREAM)
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)
    title_color = accent if accent else (64, 64, 64)
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=title_color)
    if accent:
        tw = f_title.getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 22 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=(128, 128, 128), width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=(128, 128, 128), width=1)
    rows, _ = _menu_layout(sections, body_w)
    for kind, text, _key, y in rows:
        if kind == "header":
            d.text((18 + ox, y + oy), text, font=f_head, fill=(96, 96, 96))
        elif kind == "item":
            x1, x2 = 14 + ox, body_w - 14 + ox
            y1, y2 = y + oy, y + oy + 24
            d.rounded_rectangle([x1, y1, x2, y2], radius=6,
                                fill=(235, 235, 235), outline=(90, 90, 90),
                                width=1)
            d.line([(x1 + 3, y1 + 1), (x2 - 3, y1 + 1)], fill=(255, 255, 255))
            bb = d.textbbox((0, 0), text, font=f_item)
            th = bb[3] - bb[1]
            d.text((x1 + 10, (y1 + y2) / 2 - th / 2 - bb[1]), text,
                   font=f_item, fill=BLACK)
        elif kind == "close":
            y1 = y + oy
            _draw_button(d, body_w // 2 - 40 + ox, y1,
                         body_w // 2 + 40 + ox, y1 + 24, close_label, f_btn)
    _punch_transparent(img, [4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy], tri, scale=UI_SCALE)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class BubbleMenu(tk.Toplevel):
    """Cliproxy 风格气泡菜单：气泡贴在宠物旁，竖排设置项；点选项后关闭菜单，
    对应的设置气泡/对话框仍以同一宠物为锚点弹出，二者不再脱节。"""
    BG = "#FF00FF"

    def __init__(self, master, title, sections, on_action, hide_cb,
                 anchor=None, close_label="Close", accent=None):
        super().__init__(master)
        self.on_action = on_action
        self.hide_cb = hide_cb
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-transparentcolor", "magenta")
        except tk.TclError:
            pass
        self.configure(bg=self.BG)
        f_text = _load_font(11)
        texts = [title, close_label or "Close"]
        for header, items in sections:
            if header:
                texts.append(header)
            texts.extend(lbl for lbl, _k in items)
        max_w = max((f_text.getlength(t) for t in texts), default=160)
        body_w = max(220, min(int(max_w) + 48, 320))
        rows, body_h = _menu_layout(sections, body_w)
        vx, vy, sw, sh = _virtual_screen()
        cw = master.winfo_width() or 248
        ch = master.winfo_height() or 186
        if anchor:
            cx, cy = anchor
        else:
            cx, cy = vx + sw - cw - 40, vy + sh - ch - 40
        bx, by, w2, h2, edge, tp, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, body_w, body_h, vx, vy, sw, sh)
        self._ox, self._oy = ox, oy
        self._photo = tk.PhotoImage(
            master=self,
            data=render_menu_png(w2, h2, body_w, body_h, title, sections,
                                 close_label, edge, tp, accent=accent))
        cv = tk.Canvas(self, width=int(round(w2 * UI_SCALE)),
                       height=int(round(h2 * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(int(round(w2 * UI_SCALE)) // 2,
                        int(round(h2 * UI_SCALE)) // 2, image=self._photo)
        self._hits = []
        for kind, _text, key, y in rows:
            if kind == "item":
                self._hits.append(((int((14 + ox) * UI_SCALE), int((y + oy) * UI_SCALE),
                                    int((body_w - 14 + ox) * UI_SCALE),
                                    int((y + oy + 24) * UI_SCALE)), key))
            elif kind == "close":
                self._hits.append(((int((body_w // 2 - 40 + ox) * UI_SCALE),
                                    int((y + oy) * UI_SCALE),
                                    int((body_w // 2 + 40 + ox) * UI_SCALE),
                                    int((y + oy + 24) * UI_SCALE)), None))
        self._close_rect = (int((body_w - 36 + ox) * UI_SCALE),
                              int((8 + oy) * UI_SCALE),
                              int((body_w - 8 + ox) * UI_SCALE),
                              int((30 + oy) * UI_SCALE))
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)
        self.geometry(f"+{bx}+{by}")

    @staticmethod
    def _in(px, py, rect):
        x1, y1, x2, y2 = rect
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        for rect, key in self._hits:
            if self._in(e.x, e.y, rect):
                self.hide()
                if key is not None and callable(self.on_action):
                    self.on_action(key)
                return
        if self._in(e.x, e.y, self._close_rect):
            self.hide()

    def _on_motion(self, e):
        over = any(self._in(e.x, e.y, r) for r, _k in self._hits) or \
            self._in(e.x, e.y, self._close_rect)
        self._cv.config(cursor="hand2" if over else "")

    def hide(self):
        try:
            if callable(self.hide_cb):
                self.hide_cb()
            self.destroy()
        except Exception:
            pass


def render_input_png(w, h, body_w, body_h, title, label, ok_text, cancel_text,
                     tail_edge, tail_pos, accent=None):
    """渲染气泡式单行文本输入对话框（镜像前缀等）。"""
    CREAM = (247, 247, 200)
    BLACK = (16, 16, 16)
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(12)
    f_body = _load_font(11)
    f_btn = _load_font(11)
    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos
    d.rounded_rectangle([4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    if tail_edge == "bottom":
        tri = [(tp - 13, body_h - 4 + oy), (tp + 13, body_h - 4 + oy),
               (tp, body_h - 4 + oy + TAIL_LEN)]
    elif tail_edge == "top":
        tri = [(tp - 13, 4 + oy), (tp + 13, 4 + oy), (tp, 4 + oy - TAIL_LEN)]
    elif tail_edge == "left":
        tri = [(4 + ox, tp - 13), (4 + ox, tp + 13), (4 + ox - TAIL_LEN, tp)]
    else:
        tri = [(body_w - 4 + ox, tp - 13), (body_w - 4 + ox, tp + 13),
               (body_w - 4 + ox + TAIL_LEN, tp)]
    d.polygon(tri, fill=CREAM)
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)
    title_color = accent if accent else (64, 64, 64)
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=title_color)
    if accent:
        tw = f_title.getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 28 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=(128, 128, 128), width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=(128, 128, 128), width=1)
    d.text((20 + ox, 45 + oy), label, font=f_body, fill=(26, 26, 26))
    d.rectangle([20 + ox, 64 + oy, body_w - 20 + ox, 92 + oy],
                fill=(255, 255, 255), outline=(128, 128, 128))
    x0 = body_w // 2 - 76 + ox
    by0 = body_h - 36 + oy
    _draw_button(d, x0, by0, x0 + 68, by0 + 24, ok_text, f_btn)
    _draw_button(d, x0 + 84, by0, x0 + 152, by0 + 24, cancel_text, f_btn)
    _punch_transparent(img, [4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy], tri, scale=UI_SCALE)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class BubbleInput(tk.Toplevel):
    """气泡式单行文本输入对话框（镜像设置等），锚定在宠物旁。"""
    BG = "#FF00FF"

    def __init__(self, master, title, label, value, ok_text, cancel_text,
                 on_ok, clippy_pos, accent=None, on_cancel=None, hide_cb=None):
        super().__init__(master)
        self.on_ok = on_ok
        self.on_cancel = on_cancel
        self._hide_cb = hide_cb
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-transparentcolor", "magenta")
        except tk.TclError:
            pass
        self.configure(bg=self.BG)
        body_w, body_h = 360, 150
        cx, cy = clippy_pos
        vx, vy, sw, sh = _virtual_screen()
        cw = self.master.winfo_width() or 248
        ch = self.master.winfo_height() or 186
        bx, by, W, H, edge, tp, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, body_w, body_h, vx, vy, sw, sh)
        self._ox, self._oy = ox, oy
        self._photo = tk.PhotoImage(
            master=self,
            data=render_input_png(W, H, body_w, body_h, title, label,
                                  ok_text, cancel_text, edge, tp, accent=accent))
        cv = tk.Canvas(self, width=int(round(W * UI_SCALE)),
                       height=int(round(H * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        cv.create_image(int(round(W * UI_SCALE)) // 2,
                        int(round(H * UI_SCALE)) // 2, image=self._photo)
        self.var = tk.StringVar(value=value or "")
        ent = tk.Entry(self, textvariable=self.var, bd=0, relief="flat",
                       bg="#FFFFFF", highlightthickness=0, fg="#111111",
                       font=("Microsoft YaHei UI", 10))
        cv.create_window(int((22 + ox) * UI_SCALE),
                         int((66 + oy) * UI_SCALE), anchor="nw",
                         width=int((body_w - 44) * UI_SCALE),
                         height=24, window=ent)
        self._ent = ent
        x0 = body_w // 2 - 76 + ox
        by0 = body_h - 36 + oy
        self._hit_ok = (int(x0 * UI_SCALE), int(by0 * UI_SCALE),
                        int((x0 + 68) * UI_SCALE), int((by0 + 24) * UI_SCALE))
        self._hit_cancel = (int((x0 + 84) * UI_SCALE), int(by0 * UI_SCALE),
                            int((x0 + 152) * UI_SCALE),
                            int((by0 + 24) * UI_SCALE))
        self._hit_close = (int((body_w - 36 + ox) * UI_SCALE),
                           int((8 + oy) * UI_SCALE),
                           int((body_w - 8 + ox) * UI_SCALE),
                           int((30 + oy) * UI_SCALE))
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)
        self.geometry(f"+{bx}+{by}")
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()
        self.focus_force()
        ent.focus_set()

    @staticmethod
    def _in_rect(px, py, rect):
        x1, y1, x2, y2 = rect
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        if self._in_rect(e.x, e.y, self._hit_ok):
            self._ok()
        elif (self._in_rect(e.x, e.y, self._hit_cancel)
              or self._in_rect(e.x, e.y, self._hit_close)):
            self._cancel()

    def _on_motion(self, e):
        over = (self._in_rect(e.x, e.y, self._hit_ok)
                or self._in_rect(e.x, e.y, self._hit_cancel)
                or self._in_rect(e.x, e.y, self._hit_close))
        self._cv.config(cursor="hand2" if over else "")

    def _ok(self):
        val = self.var.get().strip()
        cb = self.on_ok
        self.destroy()
        if callable(getattr(self, "_hide_cb", None)):
            self._hide_cb()
        if cb:
            cb(val)

    def _cancel(self):
        cb = getattr(self, "on_cancel", None)
        self.destroy()
        if callable(getattr(self, "_hide_cb", None)):
            self._hide_cb()
        if cb:
            cb()


HOTKEY_ROW_H = 28
HOTKEY_ROWS_Y = 44
HOTKEY_STATUS_Y = 218
HOTKEY_BTN_Y = 242


def _hotkey_layout(actions, labels):
    """返回 (body_w, body_h, rows, edit_rects, reset_rect, close_rect)。"""
    body_w = 420
    body_h = HOTKEY_BTN_Y + 24 + 12
    rows = []
    edit_rects = []
    for i, action in enumerate(actions):
        y = HOTKEY_ROWS_Y + i * HOTKEY_ROW_H
        rows.append((action, y))
        edit_rects.append((300, y - 3, 360, y + 21))
    reset_rect = (110, HOTKEY_BTN_Y, 210, HOTKEY_BTN_Y + 24)
    close_rect = (230, HOTKEY_BTN_Y, 310, HOTKEY_BTN_Y + 24)
    return body_w, body_h, rows, edit_rects, reset_rect, close_rect


def render_hotkeys_png(w, h, body_w, body_h, title, actions, labels,
                       combos, status, reset_text, close_text, edit_text,
                       tail_edge, tail_pos, accent=None):
    """渲染快捷键设置气泡：与消息/设置气泡同一套淡黄风格 + 尾巴。"""
    CREAM = (247, 247, 200)
    BLACK = (16, 16, 16)
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(12)
    f_body = _load_font(11)
    f_btn = _load_font(10)
    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos
    d.rounded_rectangle([4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    if tail_edge == "bottom":
        tri = [(tp - 13, body_h - 4 + oy), (tp + 13, body_h - 4 + oy),
               (tp, body_h - 4 + oy + TAIL_LEN)]
    elif tail_edge == "top":
        tri = [(tp - 13, 4 + oy), (tp + 13, 4 + oy), (tp, 4 + oy - TAIL_LEN)]
    elif tail_edge == "left":
        tri = [(4 + ox, tp - 13), (4 + ox, tp + 13), (4 + ox - TAIL_LEN, tp)]
    else:
        tri = [(body_w - 4 + ox, tp - 13), (body_w - 4 + ox, tp + 13),
               (body_w - 4 + ox + TAIL_LEN, tp)]
    d.polygon(tri, fill=CREAM)
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)
    color = accent if accent else (64, 64, 64)
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=color)
    if accent:
        tw = f_title.getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 28 + ox
    cy0 = 14 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=(128, 128, 128), width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=(128, 128, 128), width=1)
    _bw, _bh, rows, edits, reset, close = _hotkey_layout(actions, labels)
    for (action, y), rect in zip(rows, edits):
        d.text((18 + ox, y + oy), labels.get(action, action),
               font=f_body, fill=BLACK)
        _draw_button(d, rect[0] + ox, rect[1] + oy,
                     rect[2] + ox, rect[3] + oy, edit_text, f_btn)
    if status:
        d.text((18 + ox, HOTKEY_STATUS_Y + oy), status,
               font=f_body, fill=(176, 0, 32))
    _draw_button(d, reset[0] + ox, reset[1] + oy,
                 reset[2] + ox, reset[3] + oy, reset_text, f_btn)
    _draw_button(d, close[0] + ox, close[1] + oy,
                 close[2] + ox, close[3] + oy, close_text, f_btn)
    _punch_transparent(img, [4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy], tri, scale=UI_SCALE)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class BubbleHotkeys(tk.Toplevel):
    """快捷键设置气泡：与消息气泡/设置气泡统一风格，尾巴指向宠物。"""
    BG = "#FF00FF"

    def __init__(self, master, title, actions, labels, combos,
                 clippy_pos, texts, on_change, on_close,
                 on_reset=None, hide_cb=None):
        super().__init__(master)
        self._actions = actions
        self._labels = labels
        self._combos = combos
        self._texts = texts
        self._on_change = on_change
        self._on_close = on_close
        self._on_reset = on_reset
        self._hide_cb = hide_cb
        self._capturing = None
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-transparentcolor", "magenta")
        except tk.TclError:
            pass
        self.configure(bg=self.BG)
        body_w, body_h, rows, edits, reset, close = _hotkey_layout(
            actions, labels)
        cx, cy = clippy_pos
        vx, vy, sw, sh = _virtual_screen()
        cw = master.winfo_width() or 248
        ch = master.winfo_height() or 186
        bx, by, W, H, edge, tp, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, body_w, body_h, vx, vy, sw, sh)
        self._ox, self._oy = ox, oy
        self._frame = (body_w, body_h, W, H, edge, tp, ox, oy)
        self._photo = tk.PhotoImage(
            master=self,
            data=self._render(""))
        cv = tk.Canvas(self, width=int(round(W * UI_SCALE)),
                       height=int(round(H * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(int(round(W * UI_SCALE)) // 2,
                        int(round(H * UI_SCALE)) // 2, image=self._photo)
        # 动态文字：快捷键组合 + 状态，用 Tk Label 叠在渲染气泡上
        self._combo_labels = {}
        for action, y in rows:
            lbl = tk.Label(self, text="", bg="#F7F7C8", fg="#111111",
                           bd=0, width=18, anchor="w",
                           font=("Consolas", 10))
            cv.create_window(int((150 + ox) * UI_SCALE),
                             int((y + oy) * UI_SCALE), anchor="nw", window=lbl)
            self._combo_labels[action] = lbl
        self._status = tk.StringVar(value="")
        st = tk.Label(self, textvariable=self._status, bg="#F7F7C8",
                      fg="#B00020", bd=0, anchor="w", width=44)
        cv.create_window(int((18 + ox) * UI_SCALE),
                         int((HOTKEY_STATUS_Y + oy) * UI_SCALE),
                         anchor="nw", window=st)
        shift = lambda r: (r[0] + ox, r[1] + oy, r[2] + ox, r[3] + oy)
        self._hits = [(tuple(int(v * UI_SCALE) for v in shift(r)),
                       "edit:" + a)
                      for (a, _y), r in zip(rows, edits)]
        self._hits += [(tuple(int(v * UI_SCALE) for v in shift(reset)), "reset"),
                       (tuple(int(v * UI_SCALE) for v in shift(close)), "close")]
        self._close_rect = (int((body_w - 36 + ox) * UI_SCALE),
                              int((8 + oy) * UI_SCALE),
                              int((body_w - 8 + ox) * UI_SCALE),
                              int((30 + oy) * UI_SCALE))
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)
        self.geometry(f"+{bx}+{by}")
        self._refresh()
        self.bind("<Escape>", lambda _e: self._close())
        self.bind("<KeyPress>", self._on_key)
        self.focus_force()

    def _render(self, status):
        bw, bh, W, H, edge, tp, ox, oy = self._frame
        return render_hotkeys_png(
            W, H, bw, bh, self._texts.get("title", "Hotkeys"),
            self._actions, self._labels, self._combos, status,
            self._texts.get("reset", "Reset"), self._texts.get("close", "Close"),
            self._texts.get("edit", "Edit"), edge, tp, accent=OTA_ACCENT)

    def _refresh(self):
        def fmt(combo):
            return "+".join(list(combo.get("mods", [])) + [combo.get("key", "")])
        for a, lbl in self._combo_labels.items():
            lbl.configure(text=fmt(self._combos.get(a, {})))
        self._status.set("")
        self._photo.configure(data=self._render(""))

    def _set_status(self, text):
        self._status.set(text)

    def _on_key(self, e):
        if not self._capturing:
            return "break"
        keysym = str(e.keysym)
        if keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R",
                      "Alt_L", "Alt_R", "Win_L", "Win_R",
                      "Super_L", "Super_R"):
            return "break"
        mods = []
        if e.state & 0x4:
            mods.append("Ctrl")
        if e.state & 0x1:
            mods.append("Shift")
        if e.state & 0x8:
            mods.append("Alt")
        if not mods:
            self._set_status(self._texts.get("need_mod", ""))
            return "break"
        key = keysym.lower() if len(keysym) == 1 else keysym
        if not ClippyPet._key_vk(key):
            return "break"
        action = self._capturing
        self._capturing = None
        self._on_change(action, mods, key)
        self._refresh()
        self.focus_force()
        return "break"

    @staticmethod
    def _in(px, py, rect):
        x1, y1, x2, y2 = rect
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        for rect, key in self._hits:
            if self._in(e.x, e.y, rect):
                if key.startswith("edit:"):
                    self._capturing = key[5:]
                    self._set_status(self._texts.get("press", ""))
                    self.focus_force()
                elif key == "reset":
                    self._on_reset()
                    self._refresh()
                elif key == "close":
                    self._close()
                return
        if self._in(e.x, e.y, self._close_rect):
            self._close()

    def _on_motion(self, e):
        over = any(self._in(e.x, e.y, r) for r, _k in self._hits) or \
            self._in(e.x, e.y, self._close_rect)
        self._cv.config(cursor="hand2" if over else "")

    def _close(self):
        try:
            self.destroy()
        finally:
            if callable(getattr(self, "_hide_cb", None)):
                self._hide_cb()
            self._on_close()


class SettingsDialog(tk.Toplevel):
    """原版 Clippy 风格气泡设置对话框：
    整张气泡（白底圆角矩形 + 黑边 + 三角尾巴 + 文字/按钮）由 Pillow
    渲染成单张不透明 PNG；输入框用无边框 Entry 叠放，按钮用点击热区。"""
    BG = "#FF00FF"           # 窗口底色 = 色键（图片圆角外也为此色 → 透明）

    def __init__(self, master, title, work_label, break_label, work, brk,
                 ok_text, cancel_text, on_ok, clippy_pos, single=False,
                 vmin=1, vmax=180, on_cancel=None, hide_cb=None):
        super().__init__(master)
        self.on_ok = on_ok
        self.on_cancel = on_cancel
        self._hide_cb = hide_cb
        self._single = single
        self._vmin, self._vmax = vmin, vmax
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        # Windows 色键透明：图片中 MAGENTA 像素显示为透明
        self.attributes("-transparentcolor", "magenta")
        self.configure(bg=self.BG)

        # 摆放规划：位置 + 窗口尺寸 + 尾巴方向/位置（正对 Clippy 中心）
        cx, cy = clippy_pos
        vx, vy, sw, sh = _virtual_screen()
        # 用 Clippy 实际窗口尺寸（默认 150% 缩放≠248×186）对中尾巴
        cw = self.master.winfo_width() or 248
        ch = self.master.winfo_height() or 186
        bx, by, W, H, edge, tail_pos, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, 300, 196, vx, vy, sw, sh)
        self._tail_edge = edge
        self._tail_pos = tail_pos
        self._ox = ox
        self._oy = oy

        self.work_var = tk.StringVar(value=str(work))
        self.brk_var = tk.StringVar(value=str(brk))

        # 整张气泡渲染成一张不透明 PNG（无 alpha、无图层错位）
        self._photo = tk.PhotoImage(
            master=self,
            data=render_bubble_png(W, H, title, work_label, break_label,
                                   ok_text, cancel_text, edge, tail_pos,
                                   single=single),
        )
        cv = tk.Canvas(self, width=int(round(W * UI_SCALE)),
                       height=int(round(H * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(int(round(W * UI_SCALE)) // 2,
                        int(round(H * UI_SCALE)) // 2, image=self._photo)

        ox, oy = self._ox, self._oy
        # 输入框：无边框 Entry 叠放在渲染好的白底输入框上（Entry 保持白底）
        self._widgets = []
        entries = [(self.work_var, 59 + oy)]
        if not single:
            entries.append((self.brk_var, 93 + oy))
        for var, y in entries:
            e = tk.Entry(self, textvariable=var, width=4, justify="center",
                         bd=0, relief="flat", bg="#FFFFFF",
                         highlightthickness=0,
                         font=("Microsoft YaHei UI", 10))
            self._widgets.append(e)
            cv.create_window(int((205 + ox) * UI_SCALE),
                             int(y * UI_SCALE), window=e)

        # 按钮热区（与渲染坐标一致）
        self._btn_ok = (int((72 + ox) * UI_SCALE), int((112 + oy) * UI_SCALE),
                        int((138 + ox) * UI_SCALE), int((140 + oy) * UI_SCALE))
        self._btn_cancel = (int((162 + ox) * UI_SCALE),
                            int((112 + oy) * UI_SCALE),
                            int((228 + ox) * UI_SCALE),
                            int((140 + oy) * UI_SCALE))
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)

        self.geometry(f"+{bx}+{by}")

        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self._cancel())
        self.grab_set()
        self.focus_force()

    @staticmethod
    def _in_rect(px, py, r):
        x1, y1, x2, y2 = r
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        if self._in_rect(e.x, e.y, self._btn_ok):
            self._ok()
        elif self._in_rect(e.x, e.y, self._btn_cancel):
            self._cancel()

    def _on_motion(self, e):
        if (self._in_rect(e.x, e.y, self._btn_ok)
                or self._in_rect(e.x, e.y, self._btn_cancel)):
            self._cv.config(cursor="hand2")
        else:
            self._cv.config(cursor="")

    def _ok(self):
        try:
            work = int(self.work_var.get())
            if self._single:
                if not (self._vmin <= work <= self._vmax):
                    raise ValueError
            else:
                brk = int(self.brk_var.get())
                if not (self._vmin <= work <= self._vmax
                        and self._vmin <= brk <= self._vmax):
                    raise ValueError
        except ValueError:
            self.bell()
            return
        cb = self.on_ok
        self.destroy()
        if callable(getattr(self, "_hide_cb", None)):
            self._hide_cb()
        if cb:
            if self._single:
                cb(work)
            else:
                cb(work, brk)

    def _cancel(self):
        cb = getattr(self, "on_cancel", None)
        self.destroy()
        if callable(getattr(self, "_hide_cb", None)):
            self._hide_cb()
        if cb:
            cb()




class ClippyPet:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Clippy Pet")
        self.root.overrideredirect(True)
        _set_ui_scale(self.root)   # 高 DPI：统一放大气泡与菜单

        # 加载持久化设置（在窗口属性、资源加载之前应用）
        _configure_logging()
        self._s = _load_settings()
        self.lang = self._s.get("lang", "zh")
        _apply_tr_overrides()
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

        # 提示声音
        self.sound_on = self._s.get("sound_on", True)
        self.sound_choice = self._s.get("sound_choice", SOUND_DEFAULT)
        if self.sound_choice not in SOUND_KEYS:
            self.sound_choice = SOUND_DEFAULT

        # OTA 更新状态
        self.auto_check_update = self._s.get("auto_check_update", True)
        self.last_update_check = self._s.get("last_update_check", "")
        self.ota_dismissed = self._s.get("ota_dismissed", "")
        self._ota = None               # 最新 release 信息（发现新版本后填充）
        self._update_busy = False      # 检查/下载进行中（防重入）
        self._ota_downloading = False  # 下载进度轮询开关
        self._ota_job = None           # 自动检查 after 句柄
        self._ota_cancel_event = None  # 下载取消事件
        self._tray = None              # pystray 图标（可选）
        self._tray_q = queue.Queue()
        self._tray_hidden = False      # 托盘隐藏了宠物
        self.update_mirror = self._s.get("update_mirror", "")
        self.update_check_hours = self._s.get("update_check_hours", 24)
        self._pending_skin_dl = ""
        self._skin_downloading = False
        self._hk_event_mode = False    # 快捷键事件驱动（RegisterHotKey）模式
        self._hk_queue = None
        self._hk_tid = None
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
        self._tray_init()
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
        tmp = None
        try:
            directory = os.path.dirname(os.path.abspath(SETTINGS_FILE))
            os.makedirs(directory, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    dir=directory, prefix="settings-", suffix=".tmp", delete=False) as f:
                tmp = f.name
                json.dump(data, f, ensure_ascii=False, indent=2)
            if os.path.exists(SETTINGS_FILE):
                try:
                    with open(SETTINGS_FILE, encoding="utf-8") as _bf:
                        json.load(_bf)   # 仅备份有效 JSON，避免损坏文件覆盖好备份
                    shutil.copyfile(SETTINGS_FILE, SETTINGS_FILE + ".bak")
                except (OSError, ValueError):
                    logger.exception("Cannot back up settings")
            os.replace(tmp, SETTINGS_FILE)
            return True
        except OSError:
            logger.exception("Cannot save settings: %s", SETTINGS_FILE)
            return False
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    logger.exception("Cannot remove temporary settings: %s", tmp)

    def _play_sound(self, preview=False):
        """播放提示音；sound_on 关闭时静默（preview 除外）。异常回退系统提示音。"""
        if not preview and not self.sound_on:
            return
        try:
            if self.sound_choice == SOUND_BELL:
                self.root.bell()
                return
            import winsound
            path = _ensure_sound_wav(self.sound_choice)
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
        self.autostart_on = self.auto_var.get()
        try:
            _set_autostart(self.autostart_on)
        except Exception as e:
            self.say("%s: %s" % (self.tr("menu_auto"), e), auto_hide_ms=4000)

    # ---------- 全局快捷键动画 ----------
    def _stop_hotkey_poll(self):
        self._hk_running = False
        if self._hk_job is not None:
            self.root.after_cancel(self._hk_job)
            self._hk_job = None
        self._hk_prev.clear()
        if getattr(self, "_hk_event_mode", False):
            self._hk_event_mode = False
            try:
                import ctypes
                tid = getattr(self, "_hk_tid", None)
                if tid:
                    ctypes.windll.user32.PostThreadMessageW(tid, 0x0012, 0, 0)
            except Exception:
                pass
            self._hk_tid = None
            self._hk_ids = {}
            self._hk_queue = None

    def _start_hotkey_poll(self):
        """Short, non-blocking polling on the Tk thread; disabled means no timer."""
        self._stop_hotkey_poll()
        if self.hotkey_on and not self._quitting:
            self._hk_running = True
            self._hk_job = self.root.after(HOTKEY_POLL_MS, self._hk_loop)

    def _hk_loop(self):
        self._hk_job = None
        if not self._hk_running or self._quitting or not self.hotkey_on:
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
        if not self.hotkey_on or self._quitting:
            return
        import ctypes
        user32 = ctypes.windll.user32
        mods_now = {
            "Ctrl": bool(user32.GetAsyncKeyState(0x11) & 0x8000),
            "Shift": bool(user32.GetAsyncKeyState(0x10) & 0x8000),
            "Alt": bool(user32.GetAsyncKeyState(0x12) & 0x8000),
        }
        actions = []
        for action, combo in self.hotkey_map.items():
            vk = self._key_vk(combo.get("key", ""))
            pressed = bool(vk and user32.GetAsyncKeyState(vk) & 0x8000)
            matched = pressed and all(
                (m in combo.get("mods", [])) == mods_now[m] for m in HK_MOD_KEYS)
            previous = self._hk_prev.get(action, False)
            self._hk_prev[action] = matched  # reset even when modifiers differ
            if matched and not previous:
                actions.append(action)
        for action in actions:
            self._hk_fire(action)  # already on the main thread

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
        if sys.platform != "win32" or not self.hotkey_on or self._quitting:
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
            if not user32.RegisterClassExW(ctypes.byref(cls)):
                return False
            hwnd = user32.CreateWindowExW(0, cls.lpszClassName, None, 0,
                                          0, 0, 0, 0, ctypes.c_void_p(-3),
                                          None, cls.hInstance, None)
            if not hwnd:
                return False
            self._hk_ids = {}
            self._hk_queue = queue.Queue()
            ready = threading.Event()
            ok = {"v": False}

            def main():
                try:
                    for i, (action, combo) in enumerate(self.hotkey_map.items()):
                        vk = self._key_vk(combo.get("key", ""))
                        if not vk:
                            continue
                        hid = i + 1
                        if user32.RegisterHotKey(hwnd, hid,
                                                 _hotkey_mod_flags(
                                                     combo.get("mods")), vk):
                            self._hk_ids[hid] = action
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
        self.root.after(80, self._hk_event_pump)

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
        def apply_hotkeys():
            self._save_settings()
            if self.hotkey_on:
                self._start_hotkeys()

        def on_change(action, mods, key):
            other = _hotkey_conflict(self.hotkey_map, action, mods, key)
            if other:
                self._ota_say(self.tr("hotkey_conflict",
                                      n=self.tr("act_" + other)),
                              auto_hide_ms=4000)
                return
            self.hotkey_map[action] = {"mods": mods, "key": key}
            apply_hotkeys()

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
        self._bubble_prio = 30
        self.bubble = dlg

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
        if self.dnd_on:
            if self._is_fullscreen():
                if not self._dnd_active:
                    self._dnd_active = True
                    self._pause_animation()
                    if self.bubble is not None:
                        self.bubble.hide()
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
            self._dnd_job = self.root.after(2000, self._check_fullscreen)
        else:
            self._dnd_restore()

    def _dnd_restore(self):
        if self._dnd_active:
            self._dnd_active = False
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
        im = _remove_green_fringe(im)
        if self.zoom != 1:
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
        self.size = (int(fw * self.zoom), int(fh * self.zoom))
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

    def _photo(self, key):
        """惰性获取帧图：未缓存则从磁盘加载并缩放后缓存。
        LRU 同时受 64 MiB 像素预算和 MAX_FRAME_CACHE 限制；
        放大图片时自动降低帧数，Tk 元数据和临时图片不计入预算。"""
        im = self._cache.get(key)
        if im is not None:
            self._cache.move_to_end(key)   # 标记最近使用
            return im
        try:
            p = os.path.join(self.frames_dir, key + ".png")
            with Image.open(p) as source:
                img = source.convert("RGBA")
            im = ImageTk.PhotoImage(self._fix_edges(img))
        except (OSError, ValueError):
            logger.exception("Cannot load animation frame: %s", p)
            im = self._blank_img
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
                self.canvas.itemconfig(self._img_item,
                                       image=self._photo(key))
            else:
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

    def _start_loops(self):
        self._idle_next()

    # ---------- 窗口 ----------
    def _place_window(self):
        """恢复上次窗口位置并夹紧到虚拟桌面内；无/无效则回到底部右侧。"""
        w, h = self.size
        vx, vy, sw, sh = _virtual_screen()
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

    # ---------- 提醒 ----------
    def _reschedule_all(self, first_run=False):
        delay = FIRST_DELAY_S * 1000 if first_run else 0
        if self.water_enabled:
            self._schedule_water(self.water_interval + delay)
        if self.exercise_enabled:
            self._schedule_exercise(self.exercise_interval + delay)

    def _schedule_water(self, ms):
        if self.water_job:
            self.root.after_cancel(self.water_job)
        self.water_job = self.root.after(int(ms), self._fire_water)

    def _schedule_exercise(self, ms):
        if self.exercise_job:
            self.root.after_cancel(self.exercise_job)
        self.exercise_job = self.root.after(int(ms), self._fire_exercise)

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
        if self._dnd_active:      # 全屏免打扰：不响铃、不表演
            return
        self._play_sound()
        self.play_semantic(semantic,
                           on_done=self._idle_next)

    def _fire_water(self):
        self.water_job = None
        if not self.water_enabled or self._quitting:
            return
        if self._dnd_active:      # 全屏免打扰：跳过本轮，顺延到下一周期
            self._schedule_water(self.water_interval)
            return
        defer = self._reminder_deferred_ms()
        if defer:                 # 安静时段 / 临时暂停：静默顺延
            self._schedule_water(defer)
            return
        if self.water_enabled:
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
        if self._dnd_active:      # 全屏免打扰：跳过本轮，顺延到下一周期
            self._schedule_exercise(self.exercise_interval)
            return
        defer = self._reminder_deferred_ms()
        if defer:                 # 安静时段 / 临时暂停：静默顺延
            self._schedule_exercise(defer)
            return
        if self.exercise_enabled:
            self._alert("exercise")
            self.say(random.choice(self.tr("ex_tips")),
                     buttons=[(self.tr("btn_ex_done"), "ex_done"),
                              (self.tr("btn_snooze", n=self.snooze_min), "ex_snooze"),
                              (self.tr("btn_off"), "ex_off")],
                     priority=25)
        self._schedule_exercise(self.exercise_interval)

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
        # 播一次思考动画后自然回待机（不无限循环）
        self.play(self._a("think"), on_done=self._idle_next)
        if not self._dnd_active:
            self.say(self.tr("pomo_start", n=self.pomo_work_min),
                     auto_hide_ms=5000)
        self._tick_pomodoro()

    def _start_break_phase(self):
        self.pomo_phase = "break"
        self.pomo_end_ts = time.time() + self.pomo_break_min * 60
        # 播一次休息动画后自然回待机（不无限循环）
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
            # 最后 1 分钟播一次写字动画后回待机
            self.play(self._a("write"), on_done=self._idle_next)
        self.pomo_job = self.root.after(1000, self._tick_pomodoro)

    def stop_pomodoro(self):
        if not self.pomo_running:
            return
        self.pomo_running = False
        self.pomo_phase = None
        self._pomo_write_played = False
        if self.pomo_job:
            self.root.after_cancel(self.pomo_job)
            self.pomo_job = None
        self._idle_next()
        self.say(self.tr("pomo_stopped", n=self.pomo_count), auto_hide_ms=4000)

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
        """喝水提醒设置：单输入气泡对话框（提醒间隔分钟）。"""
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
        """锻炼提醒设置：单输入气泡对话框（提醒间隔分钟）。"""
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
            q.append((priority, time.time(), text, buttons, auto_hide_ms,
                      title, accent))
            q.sort(key=lambda t: (-t[0], t[1]))
            del q[5:]                  # 队列最多留 5 条，避免越积越多
            return
        self._show_bubble(text, buttons, auto_hide_ms, title, accent, priority)

    def _show_bubble(self, text, buttons=None, auto_hide_ms=15000, title=None,
                     accent=None, priority=10):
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
        priority, _ts, text, buttons, auto_hide_ms, title, accent = q.pop(0)
        self._show_bubble(text, buttons, auto_hide_ms, title, accent, priority)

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
        m = tk.Menu(self.root, tearoff=0, font=_menu_font(10))

        # ---- 提醒（喝水/锻炼/安静时段/暂停） ----
        rm = tk.Menu(m, tearoff=0, font=_menu_font(10))
        self.water_var = tk.BooleanVar(value=self.water_enabled)
        self.ex_var = tk.BooleanVar(value=self.exercise_enabled)
        rm.add_checkbutton(label=self.tr("menu_water"), variable=self.water_var,
                           command=self._toggle_water)
        rm.add_command(label=self.tr("menu_water_settings"),
                       command=self._water_settings)
        rm.add_checkbutton(label=self.tr("menu_ex"), variable=self.ex_var,
                           command=self._toggle_exercise)
        rm.add_command(label=self.tr("menu_ex_settings"),
                       command=self._exercise_settings)
        rm.add_separator()
        rm.add_command(label=self.tr("menu_snooze"),
                       command=self._snooze_settings)
        self.quiet_var = tk.BooleanVar(value=self.quiet_enabled)
        rm.add_checkbutton(label=self.tr("menu_quiet_on"),
                           variable=self.quiet_var, command=self._toggle_quiet)
        rm.add_command(label=self.tr("menu_quiet"),
                       command=self._quiet_settings)
        self.quiet2_var = tk.BooleanVar(value=self.quiet2_enabled)
        rm.add_checkbutton(label=self.tr("menu_quiet2_on"),
                           variable=self.quiet2_var,
                           command=self._toggle_quiet2)
        rm.add_command(label=self.tr("menu_quiet2"),
                       command=self._quiet2_settings)
        pmenu = tk.Menu(rm, tearoff=0, font=_menu_font(10))
        for mins, key in ((30, "pause_30"), (60, "pause_60"),
                          (120, "pause_120")):
            pmenu.add_command(label=self.tr(key),
                              command=lambda mm=mins: self._pause_reminders(mm))
        pmenu.add_separator()
        pmenu.add_command(label=self.tr("pause_resume"),
                          command=lambda: self._pause_reminders(0))
        rm.add_cascade(label=self.tr("menu_pause"), menu=pmenu)
        m.add_cascade(label=self.tr("menu_reminders"), menu=rm)

        # ---- 番茄钟 ----
        tom = tk.Menu(m, tearoff=0, font=_menu_font(10))
        tom.add_command(label=self.tr("menu_pomo_start"),
                        command=self.start_pomodoro)
        tom.add_command(label=self.tr("menu_pomo_stop"),
                        command=self.stop_pomodoro)
        tom.add_command(label=self.tr("menu_pomo_settings"),
                        command=self._pomo_settings)
        m.add_cascade(label=self.tr("menu_pomodoro"), menu=tom)

        # ---- 外观：表演动作 / 大小 / 换肤 ----
        am = tk.Menu(m, tearoff=0, font=_menu_font(10))
        emo = tk.Menu(am, tearoff=0, font=_menu_font(10))
        for tkey, sem in self._perform_items_for_skin():
            emo.add_command(label=self.tr(tkey),
                            command=lambda s=sem: self._do_act(s))
        am.add_cascade(label=self.tr("menu_perform"), menu=emo)
        zm = tk.Menu(am, tearoff=0, font=_menu_font(10))
        self.zoom_var = tk.DoubleVar(value=self.zoom)
        for z in ZOOM_STEPS:
            zm.add_radiobutton(
                label="%g%%" % (z * 100),
                value=z, variable=self.zoom_var,
                command=lambda zz=z: self._set_zoom(zz))
        am.add_cascade(label=self.tr("menu_size"), menu=zm)
        sk = tk.Menu(am, tearoff=0, font=_menu_font(10))
        self.skin_var = tk.StringVar(value=self.skin)
        self._skin_thumbs = {}
        for sid, label in SKINS:
            thumb = self._skin_thumb(sid)
            self._skin_thumbs[sid] = thumb
            sk.add_radiobutton(label=label, value=sid, image=thumb,
                               compound="left", variable=self.skin_var,
                               command=lambda s=sid: self._set_skin(s))
        am.add_cascade(label=self.tr("menu_skin"), menu=sk)
        am.add_separator()
        am.add_command(label=self.tr("menu_reset_pos"),
                       command=self._reset_position)
        m.add_cascade(label=self.tr("menu_appearance"), menu=am)

        # ---- 窗口与系统：置顶/免打扰/自启/快捷键/声音/更新 ----
        wm = tk.Menu(m, tearoff=0, font=_menu_font(10))
        self.pin_var = tk.BooleanVar(value=self.pin_on)
        self.dnd_var = tk.BooleanVar(value=self.dnd_on)
        self.auto_var = tk.BooleanVar(value=self.autostart_on)
        wm.add_checkbutton(label=self.tr("menu_pin"), variable=self.pin_var,
                           command=self._toggle_pin)
        wm.add_checkbutton(label=self.tr("menu_dnd"), variable=self.dnd_var,
                           command=self._toggle_dnd)
        wm.add_checkbutton(label=self.tr("menu_auto"), variable=self.auto_var,
                           command=self._toggle_autostart)
        self.hotkey_var = tk.BooleanVar(value=self.hotkey_on)
        wm.add_checkbutton(label=self.tr("menu_hotkey"),
                           variable=self.hotkey_var,
                           command=self._toggle_hotkey)
        wm.add_command(label=self.tr("settings_hotkeys"),
                       command=self._hotkey_settings)
        self.sound_var = tk.BooleanVar(value=self.sound_on)
        wm.add_checkbutton(label=self.tr("menu_sound"),
                           variable=self.sound_var,
                           command=self._toggle_sound)
        sm = tk.Menu(wm, tearoff=0, font=_menu_font(10))
        self.sound_choice_var = tk.StringVar(value=self.sound_choice)
        for key in SOUND_KEYS:
            sm.add_radiobutton(label=self.tr("sound_" + key), value=key,
                               variable=self.sound_choice_var,
                               command=lambda k=key: self._pick_sound(k))
        wm.add_cascade(label=self.tr("menu_sound_pick"), menu=sm)
        wm.add_separator()
        self.auto_update_var = tk.BooleanVar(value=self.auto_check_update)
        wm.add_checkbutton(label=self.tr("menu_auto_update"),
                           variable=self.auto_update_var,
                           command=self._toggle_auto_update)
        wm.add_command(label=self.tr("menu_check_update"),
                       command=lambda: self._check_updates(manual=True))
        wm.add_command(label=self.tr("menu_mirror"),
                       command=self._mirror_settings)
        im = tk.Menu(wm, tearoff=0, font=_menu_font(10))
        self.interval_var = tk.IntVar(value=self.update_check_hours)
        for hh in (6, 12, 24):
            im.add_radiobutton(label="%dh" % hh, value=hh,
                               variable=self.interval_var,
                               command=lambda h=hh: self._set_interval(h))
        wm.add_cascade(label=self.tr("menu_update_interval"), menu=im)
        m.add_cascade(label=self.tr("menu_window"), menu=wm)

        # ---- 其他 ----
        m.add_separator()
        m.add_command(label=self.tr("menu_settings"),
                      command=self._settings_hub)
        m.add_command(label=self.tr("menu_greet"), command=self._greet)
        m.add_command(label=self.tr("menu_about"), command=self._about)
        m.add_command(label=self.tr("menu_lang"), command=self._toggle_lang)
        m.add_separator()
        m.add_command(label=self.tr("menu_exit"), command=self.quit)
        self.menu = m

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
        self.size = (int(self.fw * z), int(self.fh * z))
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

    def _skin_thumb(self, sid, size=(44, 33)):
        """生成皮肤缩略图（PIL 图像转 PhotoImage）；未下载皮肤显示占位图。
        缓存复用：同一皮肤只生成一次（切换语言/换肤重建菜单时直接复用）。"""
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

    def _popup_menu(self, event):
        self.water_var.set(self.water_enabled)
        self.ex_var.set(self.exercise_enabled)
        self.pin_var.set(self.pin_on)
        self.dnd_var.set(self.dnd_on)
        self.auto_var.set(self.autostart_on)
        self.skin_var.set(self.skin)
        self.sound_var.set(self.sound_on)
        self.sound_choice_var.set(self.sound_choice)
        if hasattr(self, "quiet_var"):
            self.quiet_var.set(self.quiet_enabled)
        if hasattr(self, "quiet2_var"):
            self.quiet2_var.set(self.quiet2_enabled)
        if hasattr(self, "auto_update_var"):
            self.auto_update_var.set(self.auto_check_update)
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

    def _about(self):
        self.say(self.tr("about"), auto_hide_ms=8000)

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
        self.root.after(400, self._wake_pump)

    def _wake_pump(self):
        if self._quitting:
            return
        try:
            while True:
                self._wake_q.get_nowait()
                self._on_wake()
        except queue.Empty:
            pass
        self.root.after(400, self._wake_pump)

    def _on_wake(self):
        _diag("WAKE signal received")
        try:
            self.root.deiconify()
            self.root.lift()
        except Exception:
            pass
        if not self._dnd_active:
            self.say(self.tr("wake_msg"), auto_hide_ms=4000)
            self.play(self._a("wave"), on_done=self._idle_next)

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

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self.tr("tray_toggle"),
                             lambda icon, item: post("toggle")),
            pystray.MenuItem(lambda item: self.tr("menu_check_update"),
                             lambda icon, item: post("update")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: self.tr("menu_exit"),
                             lambda icon, item: post("quit")),
        )
        try:
            self._tray = pystray.Icon("ClippyPet", image, "Clippy Pet", menu)
            # 用 daemon 线程跑 pystray 的消息循环：run_detached() 内部线程不是
            # daemon，测试/异常在 quit 前中断时会令整个进程无法退出（CI 曾挂住）。
            self._tray._start_setup(None)
            threading.Thread(target=self._tray._run, daemon=True).start()
            _diag("TRAY started")
            self.root.after(400, self._tray_pump)
        except Exception:
            logger.exception("tray start failed")
            self._tray = None

    def _tray_pump(self):
        if self._quitting:
            return
        try:
            while True:
                action = self._tray_q.get_nowait()
                if action == "toggle":
                    self._tray_toggle_pet()
                elif action == "update":
                    self._check_updates(manual=True)
                elif action == "quit":
                    self.quit()
        except queue.Empty:
            pass
        self.root.after(300, self._tray_pump)

    def _tray_toggle_pet(self):
        try:
            if getattr(self, "_tray_hidden", False):
                self._tray_hidden = False
                self.root.deiconify()
                if self.pin_on:
                    self.root.wm_attributes("-topmost", True)
            else:
                self._tray_hidden = True
                if self.bubble is not None:
                    try:
                        self.bubble.hide()
                    except Exception:
                        pass
                self.root.withdraw()
        except tk.TclError:
            pass

    def _track_bubble(self, dlg, from_menu=False):
        """把设置对话框纳入气泡体系：统一优先级、跟随拖动、DND 隐藏与关闭回菜单。"""
        if dlg is None:
            return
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
            release = self._ota or _fetch_release_latest()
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
            urls = [str(zipa["browser_download_url"])]
            mir = _apply_mirror(urls[0], self.update_mirror)
            if mir != urls[0]:
                urls.append(mir)
            last = None
            for u in urls:
                try:
                    _download_to(
                        u, dest,
                        progress_cb=lambda p: state.__setitem__("pct", p))
                    break
                except Exception as e:
                    last = e
            else:
                raise last
            expected = _expected_digest(zipa)
            if not expected and sums and sums.get("browser_download_url"):
                try:
                    sp = os.path.join(UPDATE_STAGE_DIR, "SHA256SUMS.txt")
                    _download_to(str(sums["browser_download_url"]), sp)
                    with open(sp, encoding="utf-8", errors="replace") as f:
                        expected = _expected_sha256(f.read(), want)
                except Exception:
                    logger.exception("skin sums download failed")
            return _install_skin_zip(dest, sid, expected)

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
            if not manual and self._dnd_active:
                return                       # 免打扰期间不弹窗
            text = self.tr("ota_found", cur=APP_VERSION)
            if (self._ota or {}).get("notes"):
                text += "\n" + self._ota["notes"]
            self._ota_say(
                text,
                buttons=[(self.tr("ota_btn_now"), "ota_update"),
                         (self.tr("ota_btn_page"), "ota_page"),
                         (self.tr("ota_btn_later"), "ota_later")],
                auto_hide_ms=None,
                title=self.tr("ota_found_title", n=tag.lstrip("vV")))

        self._bg_call(_fetch_release_latest, on_done)

    def _on_ota_page(self):
        url = (self._ota or {}).get("html_url") or GITHUB_RELEASES_PAGE
        try:
            webbrowser.open(url)
        except Exception:
            logger.exception("Cannot open release page: %s", url)

    def _on_ota_later(self):
        tag = (self._ota or {}).get("tag") or ""
        if tag:
            self.ota_dismissed = tag
            self._save_settings()
            _diag("OTA-DISMISS %s" % tag)
        self._ota_say(self.tr("ota_later_msg", n=tag.lstrip("vV") or tag),
                      auto_hide_ms=4000)

    def _on_ota_update(self):
        """点「立即更新」：校验目录可写 → 后台下载 → 校验哈希 → 覆盖重启。"""
        info = self._ota
        if not info or self._update_busy:
            return
        if not getattr(sys, "frozen", False):
            self._ota_say(self.tr("ota_manual_only"), auto_hide_ms=6000)
            self._on_ota_page()
            return
        if os.path.isdir(os.path.join(
                os.path.dirname(os.path.abspath(sys.executable)),
                "_internal")):
            # onedir 安装：单文件覆盖会弄脏目录结构，改引导下载目录包
            _diag("OTA-ONEDIR refuse overwrite")
            self._ota_say(self.tr("ota_onedir_page"), auto_hide_ms=8000)
            self._on_ota_page()
            return
        exe, sums = _pick_update_assets(info)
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
            last = None
            for u in urls:
                state["tries"] += 1
                try:
                    _download_to(u, dest,
                                 progress_cb=lambda p:
                                 state.__setitem__("pct", p),
                                 cancel=cancel)
                    break
                except Exception as e:
                    last = e
                    logger.warning("Download failed (%s): %s", u, e)
            else:
                raise last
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

    def _quit_for_update(self):
        """不播再见动画：尽快退出，让辅助脚本能覆盖 exe。"""
        _diag("OTA-QUIT-FOR-UPDATE")
        self._quitting = True
        self._ota_downloading = False
        self._stop_hotkey_poll()
        for job in (self.water_job, self.exercise_job, self.pomo_job,
                    self._dnd_job, self._ota_job):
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
        self._quitting = True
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
                    self._dnd_job, self._ota_job):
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

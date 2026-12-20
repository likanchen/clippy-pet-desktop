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
import subprocess
import sys
import logging
from logging.handlers import RotatingFileHandler
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser

from PIL import (Image, ImageDraw, ImageFilter, ImageFont,
                 ImageOps, ImageTk)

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
APP_VERSION = "0.2.6"
GITHUB_REPO = "likanchen/clippy-pet-desktop"
GITHUB_API_LATEST = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
GITHUB_RELEASES_PAGE = "https://github.com/%s/releases/latest" % GITHUB_REPO
UPDATE_CHECK_INTERVAL_MS = 24 * 3600 * 1000  # 自动检查间隔（毫秒）：24 小时
UPDATE_HTTP_TIMEOUT = 10                     # 网络超时（秒）
UPDATE_STAGE_DIR = os.path.join(USER_DATA_DIR, "update")  # 下载暂存目录
OTA_ACCENT = (37, 116, 214)                  # OTA 气泡主题色（标题蓝）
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
                "hotkey_on", "sound_on", "auto_check_update"):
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
        return {}


# ---------------- OTA 更新：纯逻辑（GitHub Releases） ----------------
def _parse_version(tag):
    """'v0.2.7' / '0.3' / 'v1.0.0-beta.1' -> (0,2,7)/(0,3)/(1,0,0)；不可解析返回 None。"""
    s = str(tag or "").strip().lstrip("vV")
    if not s:
        return None
    s = s.split("-")[0].split("+")[0]
    parts = []
    for p in s.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        if not digits:
            return None
        parts.append(int(digits))
    return tuple(parts) or None


def _is_newer(latest_tag, current_version):
    """latest_tag 是否比 current_version 新；任一不可解析返回 False。"""
    a, b = _parse_version(latest_tag), _parse_version(current_version)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _short_err(err):
    """取异常信息首行并截断，用于气泡展示。"""
    s = str(err or "").strip().splitlines()
    return (s[0] if s else "unknown")[:80]


def _fetch_release_latest():
    """请求 GitHub 最新 release JSON；网络/解析失败抛异常。"""
    req = urllib.request.Request(GITHUB_API_LATEST, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "ClippyPet/%s" % APP_VERSION,
    })
    with urllib.request.urlopen(req, timeout=UPDATE_HTTP_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _pick_update_assets(release):
    """从 release assets 中挑 Windows 安装包(.exe)与 SHA256SUMS.txt。
    返回 (exe_asset, sums_asset)；找不到为 (None, None)。"""
    exe = sums = None
    for a in (release.get("assets") or []):
        name = str(a.get("name") or "").lower()
        if exe is None and name.endswith(".exe") and "clippypet" in name:
            exe = a
        elif sums is None and name in ("sha256sums.txt", "sha256.txt"):
            sums = a
    return exe, sums


def _expected_sha256(sums_text, asset_name):
    """从 SHA256SUMS.txt 内容找 asset_name 的哈希（兼容 git 风格 * 前缀）。"""
    for line in (sums_text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].lstrip("*") == asset_name:
            return parts[0].lower()
    return None


def _sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download_to(url, dest, progress_cb=None):
    """下载 url 到 dest（.part 临时文件 + 原子改名）。
    progress_cb(0-99) 在下载线程回调，勿直接触碰控件。"""
    tmp = dest + ".part"
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "ClippyPet/%s" % APP_VERSION})
        with urllib.request.urlopen(req, timeout=UPDATE_HTTP_TIMEOUT) as r:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            with open(tmp, "wb") as f:
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress_cb and total > 0:
                        progress_cb(min(99, done * 100 // total))
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return dest


def _write_update_helper(staged, target):
    """写「等旧进程退出→覆盖 exe→重启」辅助脚本，返回其路径。
    Windows 运行中的 exe 无法被覆盖，必须等本进程退出后再复制。
    用 mbcs（系统 ANSI 代码页）编码，保证 cmd 能读中文路径。"""
    os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
    helper = os.path.join(UPDATE_STAGE_DIR, "install_update.cmd")
    with open(helper, "w", encoding="mbcs", errors="replace") as f:
        f.write("@echo off\r\n"
                "ping -n 6 127.0.0.1 >nul\r\n"
                "copy /y \"%s\" \"%s\" >nul && del /q \"%s\"\r\n"
                "start \"\" \"%s\"\r\n" % (staged, target, staged, target))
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
        "btn_pomo_next": "继续工作", "btn_pomo_stop": "结束", "btn_ok": "好",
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
        "about": "Clippy 桌面宠物 v0.2.6\n"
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
        "ota_check_fail": "检查更新失败：\n{err}",
        "ota_auto_on": "已开启自动检查更新",
        "ota_auto_off": "已关闭自动检查更新",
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
        "btn_pomo_next": "Next round", "btn_pomo_stop": "Stop", "btn_ok": "OK",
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
        "about": "Clippy Desktop Pet v0.2.6\n"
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
        "ota_check_fail": "Update check failed:\n{err}",
        "ota_auto_on": "Auto-check for updates: ON",
        "ota_auto_off": "Auto-check for updates: OFF",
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
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        # 用 Clippy 实际窗口尺寸（默认 150% 缩放≠硬编码 248×186），
        # 使尾巴正对 Clippy 中心
        cw = master.winfo_width() or 248
        ch = master.winfo_height() or 186
        if anchor:
            cx, cy = anchor
        else:
            cx, cy = sw - cw - 40, sh - ch - 40
        side, bx, by = _pick_side(cx, cy, cw, ch, sw, sh,
                                  body_w + TAIL_LEN, body_h + TAIL_LEN)
        if side == "top":
            edge, ox, oy, w2, h2 = "bottom", 0, 0, body_w, body_h + TAIL_LEN
        elif side == "bottom":
            edge, ox, oy, w2, h2 = "top", 0, TAIL_LEN, body_w, body_h + TAIL_LEN
        elif side == "left":
            edge, ox, oy, w2, h2 = "right", 0, 0, body_w + TAIL_LEN, body_h
        else:
            edge, ox, oy, w2, h2 = "left", TAIL_LEN, 0, body_w + TAIL_LEN, body_h
        bx = max(4, min(bx, sw - w2 - 4))
        by = max(4, min(by, sh - h2 - 4))
        if edge in ("bottom", "top"):
            tp = cx + cw // 2 - bx
            tp = max(30, min(tp, w2 - 30))
        else:
            tp = cy + ch // 2 - by
            tp = max(30, min(tp, h2 - 30))
        self._ox, self._oy = ox, oy
        self._body_w, self._body_h = body_w, body_h
        self._tail_edge, self._tail_pos = edge, tp

        # ---- 整张渲染气泡 PNG ----
        self._photo = tk.PhotoImage(
            master=self,
            data=render_speech_png(w2, h2, body_w, body_h, title, lines,
                                   buttons, edge, tp, accent=accent))
        cv = tk.Canvas(self, width=w2, height=h2, bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(w2 // 2, h2 // 2, image=self._photo)

        # ---- 点击热区 ----
        self._buttons = []
        if buttons:
            x0 = body_w // 2 - btns_total // 2 + ox
            by0 = body_h - 34 + oy
            for _label, key in buttons:
                self._buttons.append(((x0, by0, x0 + 92, by0 + 24), key))
                x0 += 102
        self._close_rect = (body_w - 36 + ox, 8 + oy, body_w - 8 + ox, 30 + oy)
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


def _punch_transparent(img, body_box, tri, radius=16):
    """把气泡形状（圆角矩形 + 三角尾巴）之外的所有像素强制填充为
    纯 MAGENTA 色键（抗锯齿边缘二值化）——窗口用
    `-transparentcolor magenta` 时形状外区域系统级透明。
    气泡形状直接画进图像内部：视觉对齐完全由图像决定，
    不再依赖 SetWindowRgn 裁剪，彻底消除"气泡与边框偏移"。"""
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(body_box, radius=radius, fill=255)
    md.polygon(tri, fill=255)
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


def _load_font(size):
    """加载系统中文/英文字体，失败回退默认字体。结果按字号缓存。"""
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
    img = Image.new("RGB", (w, h), MAGENTA)
    d = ImageDraw.Draw(img)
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
                             BODY_X1 + ox, BODY_Y1 + oy], tri)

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
    img = Image.new("RGB", (w, h), MAGENTA)
    d = ImageDraw.Draw(img)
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
                             body_h - 4 + oy], tri)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")




def _pick_side(cx, cy, cw, ch, sw, sh, w, h):
    """所有弹出对话框共用的四方位摆放策略：
    优先 Clippy 上方 → 下方 → 左侧 → 右侧，紧贴对应边（6px 间隙），
    贴屏边自动翻转方位，屏幕内夹紧。返回 (side, bx, by)。"""
    if cy - h - 6 >= 4:
        side, bx, by = "top", cx + cw // 2 - w // 2, cy - h - 6
    elif cy + ch + 6 + h <= sh - 4:
        side, bx, by = "bottom", cx + cw // 2 - w // 2, cy + ch + 6
    elif cx - w - 6 >= 4:
        side, bx, by = "left", cx - w - 6, cy + ch // 2 - h // 2
    elif cx + cw + 6 + w <= sw - 4:
        side, bx, by = "right", cx + cw + 6, cy + ch // 2 - h // 2
    else:
        side, bx, by = "top", cx + cw // 2 - w // 2, max(4, cy - h - 6)
    bx = max(4, min(bx, sw - w - 4))
    by = max(4, min(by, sh - h - 4))
    return side, bx, by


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


class SettingsDialog(tk.Toplevel):
    """原版 Clippy 风格气泡设置对话框：
    整张气泡（白底圆角矩形 + 黑边 + 三角尾巴 + 文字/按钮）由 Pillow
    渲染成单张不透明 PNG；输入框用无边框 Entry 叠放，按钮用点击热区。"""
    BG = "#FF00FF"           # 窗口底色 = 色键（图片圆角外也为此色 → 透明）

    def __init__(self, master, title, work_label, break_label, work, brk,
                 ok_text, cancel_text, on_ok, clippy_pos, single=False):
        super().__init__(master)
        self.on_ok = on_ok
        self._single = single
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        # Windows 色键透明：图片中 MAGENTA 像素显示为透明
        self.attributes("-transparentcolor", "magenta")
        self.configure(bg=self.BG)

        # 摆放规划：位置 + 窗口尺寸 + 尾巴方向/位置（正对 Clippy 中心）
        cx, cy = clippy_pos
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        # 用 Clippy 实际窗口尺寸（默认 150% 缩放≠248×186）对中尾巴
        cw = self.master.winfo_width() or 248
        ch = self.master.winfo_height() or 186
        bx, by, W, H, edge, tail_pos = plan_bubble_placement(
            cx, cy, cw, ch, sw, sh)
        self._tail_edge = edge
        self._tail_pos = tail_pos
        self._ox = TAIL_LEN if edge == "left" else 0
        self._oy = TAIL_LEN if edge == "top" else 0

        self.work_var = tk.StringVar(value=str(work))
        self.brk_var = tk.StringVar(value=str(brk))

        # 整张气泡渲染成一张不透明 PNG（无 alpha、无图层错位）
        self._photo = tk.PhotoImage(
            master=self,
            data=render_bubble_png(W, H, title, work_label, break_label,
                                   ok_text, cancel_text, edge, tail_pos,
                                   single=single),
        )
        cv = tk.Canvas(self, width=W, height=H, bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(W // 2, H // 2, image=self._photo)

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
            cv.create_window(205 + ox, y, window=e)

        # 按钮热区（与渲染坐标一致）
        self._btn_ok = (72 + ox, 112 + oy, 138 + ox, 140 + oy)
        self._btn_cancel = (162 + ox, 112 + oy, 228 + ox, 140 + oy)
        cv.bind("<Button-1>", self._on_click)
        cv.bind("<Motion>", self._on_motion)

        self.geometry(f"+{bx}+{by}")

        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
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
            self.destroy()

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
                if not (1 <= work <= 180):
                    raise ValueError
            else:
                brk = int(self.brk_var.get())
                if not (1 <= work <= 180 and 1 <= brk <= 180):
                    raise ValueError
        except ValueError:
            self.bell()
            return
        cb = self.on_ok
        self.destroy()
        if cb:
            if self._single:
                cb(work)
            else:
                cb(work, brk)




class ClippyPet:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Clippy Pet")
        self.root.overrideredirect(True)

        # 加载持久化设置（在窗口属性、资源加载之前应用）
        _configure_logging()
        self._s = _load_settings()
        self.lang = self._s.get("lang", "zh")
        self.zoom = self._s.get("zoom", ZOOM)
        self.pin_on = self._s.get("pin_on", True)   # 置顶（默认开）
        self.dnd_on = self._s.get("dnd_on", False)  # 全屏免打扰
        self.root.wm_attributes("-topmost", self.pin_on)
        self.skin = self._s.get("skin", "clippy")
        if self.skin not in [s[0] for s in SKINS]:
            self.skin = "clippy"
        self._skin_switching = False   # 换肤过渡动画进行中
        self._pending_skin = None

        self._load_assets()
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

        self._place_bottom_right()
        self._bind_events()
        self._build_menu()
        self._start_loops()
        self._reschedule_all(first_run=True)
        self._start_hotkey_poll()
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
        }
        tmp = None
        try:
            directory = os.path.dirname(os.path.abspath(SETTINGS_FILE))
            os.makedirs(directory, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    dir=directory, prefix="settings-", suffix=".tmp", delete=False) as f:
                tmp = f.name
                json.dump(data, f, ensure_ascii=False, indent=2)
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

    def _toggle_hotkey(self):
        self.hotkey_on = self.hotkey_var.get()
        self._start_hotkey_poll()
        self._save_settings()
        if self.hotkey_on:
            self.say(self.tr("hotkey_on_msg"), auto_hide_ms=3000)
        else:
            self.say(self.tr("hotkey_off_msg"), auto_hide_ms=3000)

    def _hotkey_settings(self):
        """快捷键映射不可编辑（已移除自定义 UI），保留默认映射。"""
        pass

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
            return self._rect_covers_monitor(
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
        sdir = os.path.join(DATA_DIR, "assets", self.skin)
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
    def _place_bottom_right(self):
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"+{sw - self.root.winfo_width() - 40}"
                           f"+{sh - self.root.winfo_height() - 80}")

    def _bind_events(self):
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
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

    def _drag_move(self, event):
        if self._drag:
            nx = event.x_root - self._drag[0]
            ny = event.y_root - self._drag[1]
            # 先记录本体旧位置，移动后让气泡同步平移（修复：拖动时气泡留在原地）
            ox, oy = self.root.winfo_rootx(), self.root.winfo_rooty()
            self.root.geometry(f"+{nx}+{ny}")
            b = self.bubble
            if b is not None:
                try:
                    if b.winfo_exists():
                        b.geometry(f"+{b.winfo_rootx() + nx - ox}"
                                   f"+{b.winfo_rooty() + ny - oy}")
                except tk.TclError:      # 气泡恰好在拖动中销毁
                    self.bubble = None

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
        if self.water_enabled:
            self._alert("water")
            self.say(random.choice(self.tr("water_tips")),
                     buttons=[(self.tr("btn_done"), "water_done"),
                              (self.tr("btn_snooze", n=SNOOZE_MIN), "water_snooze"),
                              (self.tr("btn_off"), "water_off")])
        self._schedule_water(self.water_interval)

    def _fire_exercise(self):
        self.exercise_job = None
        if not self.exercise_enabled or self._quitting:
            return
        if self._dnd_active:      # 全屏免打扰：跳过本轮，顺延到下一周期
            self._schedule_exercise(self.exercise_interval)
            return
        if self.exercise_enabled:
            self._alert("exercise")
            self.say(random.choice(self.tr("ex_tips")),
                     buttons=[(self.tr("btn_ex_done"), "ex_done"),
                              (self.tr("btn_snooze", n=SNOOZE_MIN), "ex_snooze"),
                              (self.tr("btn_off"), "ex_off")])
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
                                      (self.tr("btn_pomo_stop"), "pomo_stop")])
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

    def _pomo_settings(self):
        if self.pomo_running:
            self.say(self.tr("pomo_stop_first"), auto_hide_ms=4000)
            return
        SettingsDialog(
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
        )

    def _apply_pomo_settings(self, work, brk):
        self.pomo_work_min = work
        self.pomo_break_min = brk
        self.say(self.tr("settings_saved", w=work, b=brk), auto_hide_ms=4000)
        self._save_settings()

    def _water_settings(self):
        """喝水提醒设置：单输入气泡对话框（提醒间隔分钟）。"""
        SettingsDialog(
            self.root,
            title=self.tr("water_settings_title"),
            work_label=self.tr("water_settings_label"),
            break_label="", work=self.water_interval // 60000, brk=0,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_water_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            single=True,
        )

    def _apply_water_settings(self, minutes):
        self.water_interval = minutes * 60 * 1000
        if self.water_enabled:
            self._schedule_water(self.water_interval)
        self._save_settings()
        self.say(self.tr("water_settings_saved", n=minutes),
                 auto_hide_ms=4000)

    def _exercise_settings(self):
        """锻炼提醒设置：单输入气泡对话框（提醒间隔分钟）。"""
        SettingsDialog(
            self.root,
            title=self.tr("ex_settings_title"),
            work_label=self.tr("ex_settings_label"),
            break_label="", work=self.exercise_interval // 60000, brk=0,
            ok_text=self.tr("btn_ok"), cancel_text=self.tr("btn_cancel"),
            on_ok=self._apply_exercise_settings,
            clippy_pos=(self.root.winfo_rootx(), self.root.winfo_rooty()),
            single=True,
        )

    def _apply_exercise_settings(self, minutes):
        self.exercise_interval = minutes * 60 * 1000
        if self.exercise_enabled:
            self._schedule_exercise(self.exercise_interval)
        self._save_settings()
        self.say(self.tr("ex_settings_saved", n=minutes),
                 auto_hide_ms=4000)

    # ---------- 气泡 ----------
    def say(self, text, buttons=None, auto_hide_ms=15000, title=None,
            accent=None):
        if self._dnd_active or self._quitting:
            return
        if self.bubble is not None:
            try:
                self.bubble.hide()
            except Exception:
                pass
            self.bubble = None
        # 用 winfo_rootx/y（屏幕绝对坐标）：winfo_x/y 在窗口未映射时返回 0，
        # 会导致气泡飘到屏幕左上角，远离 clippy
        anchor = (self.root.winfo_rootx(), self.root.winfo_rooty())
        self.bubble = SpeechBubble(
            self.root, text, buttons or [],
            on_action=self._on_action, hide_cb=self._clear_bubble,
            auto_hide_ms=auto_hide_ms, anchor=anchor,
            title=title or self.tr("bubble_title"), accent=accent)

    def _clear_bubble(self):
        self.bubble = None

    def _on_action(self, key):
        if key == "water_done":
            self.play(self._a("happy"),
                      on_done=self._idle_next)
            self.say(self.tr("water_done_msg"), auto_hide_ms=4000)
            self._schedule_water(self.water_interval)
        elif key == "water_snooze":
            self.say(self.tr("snooze_msg", n=SNOOZE_MIN), auto_hide_ms=4000)
            self._schedule_water(SNOOZE_MIN * 60 * 1000)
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
            self.say(self.tr("ex_snooze_msg", n=SNOOZE_MIN), auto_hide_ms=4000)
            self._schedule_exercise(SNOOZE_MIN * 60 * 1000)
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

    # ---------- 菜单 ----------

    def _perform_items_for_skin(self):
        """按当前皮肤过滤表演动作：只保留该皮肤有真实动画的语义项。
        皮肤动画集不同（如 Rover 缺大量动作），缺动画的动作不显示。"""
        return [(tkey, sem) for tkey, sem in PERFORM_ITEMS
                if self.act.get(sem)]

    def _build_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        self.water_var = tk.BooleanVar(value=self.water_enabled)
        self.ex_var = tk.BooleanVar(value=self.exercise_enabled)
        m.add_checkbutton(label=self.tr("menu_water"), variable=self.water_var,
                          command=self._toggle_water)
        m.add_command(label=self.tr("menu_water_settings"),
                      command=self._water_settings)
        m.add_checkbutton(label=self.tr("menu_ex"), variable=self.ex_var,
                          command=self._toggle_exercise)
        m.add_command(label=self.tr("menu_ex_settings"),
                      command=self._exercise_settings)
        m.add_separator()
        m.add_command(label=self.tr("menu_pomo_start"),
                      command=self.start_pomodoro)
        m.add_command(label=self.tr("menu_pomo_stop"),
                      command=self.stop_pomodoro)
        m.add_command(label=self.tr("menu_pomo_settings"),
                      command=self._pomo_settings)
        m.add_separator()
        emo = tk.Menu(m, tearoff=0)
        for tkey, sem in self._perform_items_for_skin():
            emo.add_command(label=self.tr(tkey),
                            command=lambda s=sem: self._do_act(s))
        m.add_cascade(label=self.tr("menu_perform"), menu=emo)
        m.add_separator()
        zm = tk.Menu(m, tearoff=0)
        self.zoom_var = tk.DoubleVar(value=self.zoom)
        for z in ZOOM_STEPS:
            zm.add_radiobutton(
                label="%g%%" % (z * 100),
                value=z, variable=self.zoom_var,
                command=lambda zz=z: self._set_zoom(zz))
        m.add_cascade(label=self.tr("menu_size"), menu=zm)
        sk = tk.Menu(m, tearoff=0)
        self.skin_var = tk.StringVar(value=self.skin)
        self._skin_thumbs = {}
        for sid, label in SKINS:
            thumb = self._skin_thumb(sid)
            self._skin_thumbs[sid] = thumb
            sk.add_radiobutton(label=label, value=sid, image=thumb,
                               compound="left", variable=self.skin_var,
                               command=lambda s=sid: self._set_skin(s))
        m.add_cascade(label=self.tr("menu_skin"), menu=sk)
        m.add_separator()
        m.add_command(label=self.tr("menu_greet"), command=self._greet)
        m.add_command(label=self.tr("menu_about"), command=self._about)
        m.add_command(label=self.tr("menu_check_update"),
                      command=lambda: self._check_updates(manual=True))
        m.add_separator()
        self.pin_var = tk.BooleanVar(value=self.pin_on)
        self.dnd_var = tk.BooleanVar(value=self.dnd_on)
        self.auto_var = tk.BooleanVar(value=self.autostart_on)
        m.add_checkbutton(label=self.tr("menu_pin"), variable=self.pin_var,
                          command=self._toggle_pin)
        m.add_checkbutton(label=self.tr("menu_dnd"), variable=self.dnd_var,
                          command=self._toggle_dnd)
        m.add_checkbutton(label=self.tr("menu_auto"), variable=self.auto_var,
                          command=self._toggle_autostart)
        self.hotkey_var = tk.BooleanVar(value=self.hotkey_on)
        m.add_checkbutton(label=self.tr("menu_hotkey"),
                          variable=self.hotkey_var,
                          command=self._toggle_hotkey)
        self.sound_var = tk.BooleanVar(value=self.sound_on)
        m.add_checkbutton(label=self.tr("menu_sound"),
                          variable=self.sound_var,
                          command=self._toggle_sound)
        sm = tk.Menu(m, tearoff=0)
        self.sound_choice_var = tk.StringVar(value=self.sound_choice)
        for key in SOUND_KEYS:
            sm.add_radiobutton(label=self.tr("sound_" + key), value=key,
                               variable=self.sound_choice_var,
                               command=lambda k=key: self._pick_sound(k))
        m.add_cascade(label=self.tr("menu_sound_pick"), menu=sm)
        self.auto_update_var = tk.BooleanVar(value=self.auto_check_update)
        m.add_checkbutton(label=self.tr("menu_auto_update"),
                          variable=self.auto_update_var,
                          command=self._toggle_auto_update)
        m.add_separator()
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
        self.root.geometry(f"{w}x{h}+{cx - w // 2}+{cy - h // 2}")
        key = self._cur["f"] if self._cur and self._cur["f"] else None
        self.canvas.itemconfig(
            self._img_item,
            image=self._photo(key) if key else self._blank_img)
        self._save_settings()

    def _skin_thumb(self, sid, size=(44, 33)):
        """生成皮肤缩略图：取该皮肤待机动画第一帧，等比缩放居中。
        缓存复用：同一皮肤只生成一次（切换语言/换肤重建菜单时直接复用）。"""
        cached = self._thumb_cache.get(sid)
        if cached is not None:
            return cached
        try:
            sdir = os.path.join(DATA_DIR, "assets", sid)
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
            im = Image.open(os.path.join(sdir, "frames", key + ".png"))
            im = im.convert("RGBA")
        except Exception:
            im = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
        iw, ih = im.size
        scale = min(size[0] / iw, size[1] / ih)
        nw = max(1, int(iw * scale))
        nh = max(1, int(ih * scale))
        im = im.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
        canvas.paste(im, ((size[0] - nw) // 2, (size[1] - nh) // 2), im)
        thumb = ImageTk.PhotoImage(canvas)
        self._thumb_cache[sid] = thumb
        return thumb

    def _set_skin(self, sid):
        """切换皮肤（带过渡动画）：旧皮肤播再见 → 新皮肤播打招呼。
        动画期间防重复触发。"""
        if (sid not in dict(SKINS) or sid == self.skin or
                self._skin_switching or self._quitting):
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
        self.root.geometry(f"{w}x{h}+{cx - w // 2}+{cy - h // 2}")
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
    def _ota_say(self, text, buttons=None, auto_hide_ms=5000, title=None):
        """OTA 专用气泡：蓝色标题+主题色下划线，区别于普通提醒。"""
        self.say(text, buttons=buttons, auto_hide_ms=auto_hide_ms,
                 title=title or self.tr("ota_title"), accent=OTA_ACCENT)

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
        self._schedule_auto_update(UPDATE_CHECK_INTERVAL_MS)  # 24h 后复查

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
                self._ota_say(self.tr("ota_checking"), auto_hide_ms=2500)
            return
        self._update_busy = True
        if manual:
            self._ota_say(self.tr("ota_checking"), auto_hide_ms=None)

        def on_done(release, err):
            self._update_busy = False
            if err is not None or not isinstance(release, dict):
                logger.warning("Update check failed: %s", err)
                if manual:
                    self._ota_say(self.tr("ota_check_fail",
                                          err=_short_err(err)),
                                  auto_hide_ms=6000)
                return
            tag = str(release.get("tag_name") or "")
            if not _is_newer(tag, APP_VERSION):
                if manual:
                    self._ota_say(self.tr("ota_latest", n=APP_VERSION),
                                  auto_hide_ms=5000)
                else:
                    self.last_update_check = time.strftime("%Y-%m-%d")
                    self._save_settings()
                return
            if not manual and self.ota_dismissed == tag:
                return                       # 用户已对该版本选过「以后再说」
            self._ota = {
                "tag": tag,
                "html_url": str(release.get("html_url")
                                or GITHUB_RELEASES_PAGE),
                "assets": release.get("assets") or [],
            }
            if not manual and self._dnd_active:
                return                       # 免打扰期间不弹窗
            self._ota_say(
                self.tr("ota_found", cur=APP_VERSION),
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
        self._ota_say(self.tr("ota_downloading", n=tag.lstrip("vV"), pct=0),
                      auto_hide_ms=None)
        state = {"pct": 0, "shown": -10}

        def work():
            os.makedirs(UPDATE_STAGE_DIR, exist_ok=True)
            dest = os.path.join(UPDATE_STAGE_DIR, name)
            _download_to(url, dest,
                         progress_cb=lambda p: state.__setitem__("pct", p))
            expected = None
            if sums and sums.get("browser_download_url"):
                try:
                    sums_path = os.path.join(UPDATE_STAGE_DIR,
                                             "SHA256SUMS.txt")
                    _download_to(str(sums["browser_download_url"]), sums_path)
                    with open(sums_path, encoding="utf-8",
                              errors="replace") as f:
                        expected = _expected_sha256(f.read(), name)
                except Exception:
                    logger.exception("SHA256SUMS download failed")
            if expected and _sha256_of(dest) != expected:
                raise RuntimeError("sha256 mismatch: %s" % name)
            return dest

        def poll():
            if not self._ota_downloading:
                return
            if state["pct"] - state["shown"] >= 10:
                state["shown"] = state["pct"]
                self._ota_say(self.tr("ota_downloading",
                                      n=tag.lstrip("vV"), pct=state["pct"]),
                              auto_hide_ms=None)
            self.root.after(600, poll)

        def on_done(dest, err):
            self._ota_downloading = False
            self._update_busy = False
            if err is not None:
                logger.warning("Update download failed: %s", err)
                if "sha256" in str(err):
                    self._ota_say(self.tr("ota_verify_fail"),
                                  auto_hide_ms=8000)
                else:
                    self._ota_say(self.tr("ota_dl_fail",
                                          err=_short_err(err)),
                                  auto_hide_ms=8000)
                    self._on_ota_page()
                return
            self._ota_install(tag, dest)

        self._ota_downloading = True
        self._bg_call(work, on_done)
        self.root.after(600, poll)

    def _ota_install(self, tag, staged):
        """写辅助脚本：等本进程退出 → 覆盖 exe → 重启（onefile 包）。"""
        if self._dnd_active or self._quitting:
            return                       # 免打扰/退出中不自动安装
        target = os.path.abspath(sys.executable)
        try:
            helper = _write_update_helper(staged, target)
            subprocess.Popen(["cmd", "/c", helper],
                             creationflags=subprocess.CREATE_NO_WINDOW,
                             close_fds=True)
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
        try:
            _diag("MAINLOOP-START")
        except Exception:
            pass
        self.root.mainloop()


if __name__ == "__main__":
    import atexit
    import time
    import os

    def _diag(msg):
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "pet_diag.log"), "a", encoding="utf-8") as f:
                f.write("[%s] %s pid=%s\n" % (time.strftime("%H:%M:%S"), msg, os.getpid()))
        except Exception:
            pass

    _diag("START")
    atexit.register(lambda: _diag("EXIT-atexit"))
    app = ClippyPet()
    _diag("WINDOW-CREATED")
    app.run()
    _diag("AFTER-MAINLOOP")

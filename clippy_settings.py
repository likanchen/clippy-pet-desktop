# -*- coding: utf-8 -*-
"""设置的校验与持久化（纯逻辑，无 Tk 依赖，可独立测试）。"""
import json
import logging
import os
import re
import shutil
import tempfile

logger = logging.getLogger("clippy_pet")


def validate_settings(data, *, skins, zoom_steps, sound_keys, default_hotkeys,
                      hk_mod_keys, key_vk, action_hotkeys=()):
    """Normalize external JSON before any values reach Tk or timers."""
    if not isinstance(data, dict):
        return {}
    out = {}
    for key in ("pin_on", "dnd_on", "water_enabled", "exercise_enabled",
                "hotkey_on", "sound_on", "auto_check_update", "quiet_enabled",
                "quiet2_enabled", "eye_enabled", "action_hotkey_on"):
        if type(data.get(key)) is bool:
            out[key] = data[key]
    for key, choices in (("lang", ("zh", "en")),
                         ("skin", tuple(s[0] for s in skins)),
                         ("sound_choice", tuple(sound_keys) + ("custom",)),
                         ("bubble_theme",
                          ("classic", "dark", "light"))):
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
    if type(zoom) in (int, float) and zoom in zoom_steps:
        out["zoom"] = zoom
    for key in ("water_interval_min", "exercise_interval_min",
                "pomo_work_min", "pomo_break_min", "eye_interval"):
        if type(data.get(key)) is int and 1 <= data[key] <= 180:
            out[key] = data[key]

    def _valid_combo(combo, require_mod=False):
        if not isinstance(combo, dict):
            return None
        mods, key = combo.get("mods"), combo.get("key")
        if (isinstance(mods, list) and all(isinstance(m, str) and
                m in hk_mod_keys for m in mods) and isinstance(key, str)
                and key_vk(key)):
            if require_mod and not mods:
                return None
            return {"mods": list(dict.fromkeys(mods)), "key": key}
        return None

    hotkeys = data.get("hotkey_map")
    if isinstance(hotkeys, dict):
        valid = {}
        for action, combo in hotkeys.items():
            if action not in default_hotkeys:
                continue
            c = _valid_combo(combo)
            if c:
                valid[action] = c
        out["hotkey_map"] = valid
    act_map = data.get("action_hotkey_map")
    if isinstance(act_map, dict):
        valid = {}
        allowed = set(action_hotkeys)
        for action, combo in act_map.items():
            if action not in allowed:
                continue
            c = _valid_combo(combo, require_mod=True)
            if c:
                valid[action] = c
        out["action_hotkey_map"] = valid
    targets = data.get("action_targets")
    if isinstance(targets, dict):
        valid_t = {}
        for action, target in targets.items():
            if (action in set(action_hotkeys) and isinstance(target, str)
                    and 0 < len(target) <= 500):
                valid_t[action] = target
        out["action_targets"] = valid_t
    schedules = data.get("schedules")
    if isinstance(schedules, list):
        valid_s: list[dict] = []
        for item in schedules[:20]:
            if not isinstance(item, dict):
                continue
            tm = item.get("time")
            text = item.get("text")
            if not (isinstance(tm, str) and re.match(
                    r"^([01]?\d|2[0-3]):[0-5]\d$", tm.strip())):
                continue
            if not (isinstance(text, str) and 0 < len(text.strip()) <= 120):
                continue
            days = item.get("days")
            if isinstance(days, list):
                days = sorted({d for d in days if isinstance(d, int)
                               and 0 <= d <= 6})
            if not days:
                days = [0, 1, 2, 3, 4, 5, 6]
            sid = item.get("id")
            if type(sid) is not int:
                sid = len(valid_s) + 1
            valid_s.append({
                "id": sid, "time": tm.strip(), "days": days,
                "text": text.strip()[:120],
                "enabled": (item.get("enabled")
                            if type(item.get("enabled", True)) is bool
                            else True),
            })
        out["schedules"] = valid_s
    todos = data.get("todos")
    if isinstance(todos, list):
        valid_td: list[dict] = []
        for item in todos[:50]:
            if not isinstance(item, dict):
                continue
            text = item.get("text")
            if not (isinstance(text, str) and 0 < len(text.strip()) <= 120):
                continue
            tid = item.get("id")
            if type(tid) is not int:
                tid = len(valid_td) + 1
            created = item.get("created")
            done = item.get("done", False)
            if type(done) is not bool:
                continue
            valid_td.append({
                "id": tid, "text": text.strip()[:120],
                "done": done,
                "created": created[:32] if isinstance(created, str) else "",
            })
        out["todos"] = valid_td
    vol = data.get("sound_volume")
    if type(vol) is int and 10 <= vol <= 100:
        out["sound_volume"] = vol
    cs = data.get("custom_sound")
    if isinstance(cs, str) and 0 < len(cs) <= 260:
        out["custom_sound"] = cs
    hist = data.get("history")
    if isinstance(hist, list):
        valid_h = []
        for item in hist[-30:]:
            if not isinstance(item, dict):
                continue
            t, title, text = item.get("time"), item.get("title"), item.get("text")
            if isinstance(t, str) and isinstance(title, str) and isinstance(text, str):
                valid_h.append({"time": t[:32], "title": title[:80],
                                "text": text[:300]})
        out["history"] = valid_h
    return out


def load_settings(path, legacy_path, validator):
    """读取设置；主文件缺失时尝试旧目录迁移，坏 JSON 尝试 .bak 备份。"""
    p = path
    if not os.path.exists(p) and os.path.exists(legacy_path):
        p = legacy_path   # 首次运行：迁移旧用户数据目录的设置
    try:
        with open(p, encoding="utf-8") as f:
            return validator(json.load(f))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.exception("Cannot load settings: %s", p)
        backup = p + ".bak"
        if os.path.exists(backup):
            try:
                with open(backup, encoding="utf-8") as f:
                    out = validator(json.load(f))
                logger.warning("Restored settings from backup: %s", backup)
                return out
            except (OSError, ValueError):
                logger.exception("Cannot load settings backup: %s", backup)
        return {}


def write_settings(target, data):
    """原子写入设置文件（临时文件 + 替换）。成功返回 True；失败抛 OSError。
    写之前若旧文件是有效 JSON，先备份为 .bak，避免损坏文件覆盖好备份。"""
    directory = os.path.dirname(os.path.abspath(target))
    os.makedirs(directory, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory,
                prefix="settings-", suffix=".tmp", delete=False) as f:
            tmp = f.name
            json.dump(data, f, ensure_ascii=False, indent=2)
        if os.path.exists(target):
            try:
                with open(target, encoding="utf-8") as _bf:
                    json.load(_bf)   # 仅备份有效 JSON
                shutil.copyfile(target, target + ".bak")
            except (OSError, ValueError):
                logger.exception("Cannot back up settings: %s", target)
        os.replace(tmp, target)
        return True
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass

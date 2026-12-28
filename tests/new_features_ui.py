# -*- coding: utf-8 -*-
"""v0.2.25 新功能真实 Tk 回归（隔离 LOCALAPPDATA）：
会话锁屏监听、健康模式/护眼、日程、待办、主题、台词包、动作热键、诊断导出。
由 tests/run_legacy_ui.py 以独立进程运行。"""
import ctypes
import json
import os
import sys
import tempfile
import time
import types
import zipfile
from ctypes import wintypes
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clippy_pet as cp
import clippy_menu as cm
import clippy_session as cs

_tmpdir = tempfile.mkdtemp()
cp.SETTINGS_FILE = os.path.join(_tmpdir, "settings.json")
cp.LEGACY_SETTINGS_FILE = os.path.join(_tmpdir, "legacy.json")
cp.DEFAULT_SETTINGS_FILE = cp.LEGACY_SETTINGS_FILE

pet = cp.ClippyPet()
pet.root.update()


def pump(sec=0.05):
    end = time.time() + sec
    while time.time() < end:
        pet.root.update()
        time.sleep(0.01)


# 0) 菜单层级：暂停提醒/定时日程/健康模式/待办清单在根菜单；导出诊断包不在根菜单
def _menu_labels(menu):
    out = []
    end = menu.index("end")
    if end is None:
        return out
    for i in range(end + 1):
        if menu.type(i) in ("separator", "tearoff"):
            continue
        out.append(menu.entrycget(i, "label"))
    return out


pet._build_menu()
root_menu = pet.menu
root_labels = _menu_labels(root_menu)
top_keys = ("menu_reminders", "menu_pause", "menu_schedules",
            "menu_health", "menu_todos")
assert root_labels[:5] == [pet.tr(k) for k in top_keys], root_labels[:8]
assert pet.tr("menu_export_diag") not in root_labels, root_labels
ridx = root_labels.index(pet.tr("menu_reminders"))
reminders_menu = pet.root.nametowidget(root_menu.entrycget(ridx, "menu"))
reminder_labels = _menu_labels(reminders_menu)
for k in ("menu_snooze", "menu_quiet", "menu_quiet2"):
    assert pet.tr(k) in reminder_labels, (k, reminder_labels)
for k in ("menu_water", "menu_water_settings", "menu_ex", "menu_ex_settings"):
    assert pet.tr(k) not in reminder_labels, (k, reminder_labels)
for k in top_keys[1:]:
    assert pet.tr(k) not in reminder_labels, (k, reminder_labels)
hidx = root_labels.index(pet.tr("menu_health"))
health_menu = pet.root.nametowidget(root_menu.entrycget(hidx, "menu"))
health_labels = _menu_labels(health_menu)
for k in ("menu_water", "menu_water_settings", "menu_ex", "menu_ex_settings",
          "menu_eye", "menu_eye_interval"):
    assert pet.tr(k) in health_labels, (k, health_labels)
assert any(pet.tr(k) in health_labels for k in ("health_enable", "health_disable")), health_labels
assert health_labels.index(pet.tr("menu_water")) < health_labels.index(pet.tr("menu_ex")) \
    < health_labels.index(pet.tr("menu_eye")), health_labels
print("MENU LAYOUT OK")

# 0b) 托盘菜单：显示/隐藏 + 点击穿透开关，后接完整右键菜单（含子菜单/勾选/单选）
import pystray


def _tk_menu_tree(menu):
    out = []
    end = menu.index("end")
    if end is None:
        return out
    for i in range(end + 1):
        typ = menu.type(i)
        if typ == "separator":
            out.append(None)
            continue
        if typ == "tearoff":
            continue
        label = str(menu.entrycget(i, "label"))
        if typ == "cascade":
            sub = pet.root.nametowidget(menu.entrycget(i, "menu"))
            out.append(("cascade", label, _tk_menu_tree(sub)))
        elif typ in ("checkbutton", "radiobutton"):
            cur = pet.root.getvar(str(menu.entrycget(i, "variable")))
            if typ == "checkbutton":
                checked = cur if isinstance(cur, bool) else \
                    str(cur).strip().lower() not in ("", "0", "false", "no", "off")
                out.append(("check", label, bool(checked)))
            else:
                val = str(menu.entrycget(i, "value"))
                try:
                    checked = float(str(cur)) == float(val)
                except (TypeError, ValueError):
                    checked = str(cur) == val
                out.append(("radio", label, bool(checked)))
        else:
            out.append(("command", label))
    return out


def _tray_menu_tree(items):
    out = []
    for it in items:
        if it is pystray.Menu.SEPARATOR:
            out.append(None)
        elif it.submenu is not None:
            out.append(("cascade", it.text, _tray_menu_tree(list(it.submenu))))
        elif it.checked is not None:
            out.append(("radio" if it.radio else "check", it.text,
                        bool(it.checked)))
        else:
            out.append(("command", it.text))
    return out


def _tray_find(items, label):
    for it in items:
        if it is pystray.Menu.SEPARATOR:
            continue
        if it.submenu is not None:
            hit = _tray_find(list(it.submenu), label)
            if hit is not None:
                return hit
        elif it.text == label:
            return it
    return None


def _find_node(nodes, key):
    for n in nodes:
        if n.key == key:
            return n
        if n.children:
            hit = _find_node(n.children, key)
            if hit is not None:
                return hit
    return None


def _find_prefix(nodes, prefix):
    for n in nodes:
        if n.key.startswith(prefix):
            return n
        if n.children:
            hit = _find_prefix(n.children, prefix)
            if hit is not None:
                return hit
    return None


posted = []
tray_items = list(cm.build_tray_menu(pet, posted.append))
assert tray_items[0].text == pet.tr("tray_hide"), tray_items[0].text
assert tray_items[0].default is True
assert tray_items[1].text == pet.tr("tray_clickthrough_quick"), tray_items[1].text
assert tray_items[1].default is False
assert tray_items[2] is pystray.Menu.SEPARATOR
assert _tray_menu_tree(tray_items[3:]) == _tk_menu_tree(pet.menu), \
    "tray menu must mirror the full right-click menu"
assert _tray_find(tray_items, pet.tr("menu_check_update")) is not None
assert _tray_find(tray_items, pet.tr("menu_clickthrough")) is not None
# 点击穿透开关的勾选状态随实际状态变化
pet._clickthrough_on = False
assert list(cm.build_tray_menu(pet, posted.append))[1].checked is False
pet._clickthrough_on = True
assert list(cm.build_tray_menu(pet, posted.append))[1].checked is True
pet._clickthrough_on = False
# 显示/隐藏快捷项文案随隐藏状态变化
pet._tray_hidden = True
assert list(cm.build_tray_menu(pet, posted.append))[0].text == pet.tr("tray_show")
pet._tray_hidden = False
assert list(cm.build_tray_menu(pet, posted.append))[0].text == pet.tr("tray_hide")
# 纯状态开关在托盘隐藏时可直接执行（不强制显示宠物），UI 动作需要显示
spec = pet._menu_spec
for key in ("menu_pin", "menu_clickthrough", "pause_30", "menu_water",
            "menu_eye", "menu_quiet_on", "menu_auto_update", "menu_exit"):
    node = _find_node(spec, key)
    assert node is not None and node.needs_visible is False, (key, node)
for key in ("menu_settings", "menu_greet", "menu_history", "menu_about",
            "menu_water_settings", "menu_check_update",
            "menu_action_hotkey_cfg", "todo_add", "schedule_add_daily"):
    node = _find_node(spec, key)
    assert node is not None and node.needs_visible is True, (key, node)
assert _find_prefix(spec, "skin:").needs_visible is True
assert _find_prefix(spec, "perform:").needs_visible is True
assert _find_prefix(spec, "sound:").needs_visible is False
assert _find_prefix(spec, "volume:").needs_visible is False
assert _find_prefix(spec, "interval:").needs_visible is False
# 普通勾选项（如置顶）的勾选来自 Tk 变量
old_pin = pet.pin_on
pet.pin_var.set(not old_pin)
pin_item = _tray_find(list(cm.build_tray_menu(pet, posted.append)),
                      pet.tr("menu_pin"))
assert pin_item is not None and pin_item.checked is (not old_pin)
pet.pin_var.set(old_pin)
# 快捷开关回调：显示/隐藏、点击穿透
posted.clear()
tray_items[0](None)
tray_items[1](None)
assert posted == ["toggle", "toggle_clickthrough"], posted
# 托盘快捷开关切换穿透（主线程泵执行，patch 掉 Win32 调用）
posted.clear()
old_click = pet._clickthrough_on
with patch.object(cp._tray_mod, "set_clickthrough", return_value=True), \
        patch.object(pet, "say"), patch.object(pet, "_tray", object()), \
        patch.object(pet, "_refresh_tray_menu"):
    pet._tray_q.put("toggle_clickthrough")
    pet._tray_pump()
    assert pet._clickthrough_on is True
    assert pet.clickthrough_var.get() is True
    pet._tray_q.put("toggle_clickthrough")
    pet._tray_pump()
    assert pet._clickthrough_on is False
assert pet._clickthrough_on == old_click
# 托盘完整菜单节点经主线程执行：与右键菜单同一动作/变量语义
pin_node = _find_node(spec, "menu_pin")
assert pin_node is not None
posted.clear()
with patch.object(pet, "_refresh_tray_menu"):
    pet._tray_q.put(("menu", pin_node))
    pet._tray_pump()
    pump(0.05)
    assert pet.pin_on is (not old_pin), (pet.pin_on, old_pin)
    pet._tray_q.put(("menu", pin_node))
    pet._tray_pump()
    pump(0.05)
    assert pet.pin_on is old_pin, (pet.pin_on, old_pin)
print("TRAY MENU OK")


# 1) 会话监听线程 + message-only 窗口
assert pet._session_listener is not None, "session listener not created"
hwnd = pet._session_listener.hwnd
assert hwnd, "session listener window missing"
user32 = ctypes.windll.user32
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW(int(hwnd), cs.WM_WTSSESSION_CHANGE, cs.WTS_SESSION_LOCK, 0)
for _ in range(100):
    pump(0.03)
    if pet._session_locked:
        break
assert pet._session_locked, "lock event not handled"
user32.PostMessageW(int(hwnd), cs.WM_WTSSESSION_CHANGE, cs.WTS_SESSION_UNLOCK, 0)
for _ in range(100):
    pump(0.03)
    if not pet._session_locked:
        break
assert not pet._session_locked, "unlock event not handled"
print("SESSION OK")

# 2) 日程 + 菜单构建 + 健康模式
pet._add_schedule("23:59", "夜间提醒", [0, 1, 2, 3, 4])
assert len(pet.schedules) == 1 and pet.schedule_job is not None
pet._build_menu()
assert pet.schedule_job is not None
pet._remove_schedule(pet.schedules[0]["id"])
assert pet.schedules == [] and pet.schedule_job is None
pet._toggle_health_mode()
assert pet.water_enabled and pet.exercise_enabled and pet.eye_enabled
assert pet.eye_job is not None and pet.exercise_job is not None
pet._build_menu()
pet._toggle_health_mode()
assert not (pet.water_enabled or pet.exercise_enabled or pet.eye_enabled)
assert pet.eye_job is None
print("SCHEDULE/HEALTH OK")

# 3) 待办
pet._add_todo("写发布说明")
assert len(pet.todos) == 1
tid = pet.todos[0]["id"]
pet._show_todos()
pump(0.08)
pet._complete_todo(tid)
assert pet.todos[0]["done"]
pet._clear_done_todos()
assert pet.todos == []
print("TODO OK")

# 4) 主题切换 + 菜单重建
pet._set_bubble_theme("dark")
assert cp._bubble.get_bubble_theme() == "dark"
pet._build_menu()
pump(0.05)
headless_ok = pet.root.winfo_exists()
assert headless_ok
pet._set_bubble_theme("classic")
assert cp._bubble.get_bubble_theme() == "classic"
print("THEME OK")

# 5) 台词包热重载（USER_DATA_DIR 隔离）
os.makedirs(cp.USER_DATA_DIR, exist_ok=True)
phrase_path = os.path.join(cp.USER_DATA_DIR, "phrases_zh.json")
orig = list(cp.TR["zh"]["water_tips"])
with open(phrase_path, "w", encoding="utf-8") as f:
    json.dump({"water_tips": ["来自台词包的水提醒"]}, f, ensure_ascii=False)
try:
    pet._reload_phrase_packs()
    assert cp.TR["zh"]["water_tips"] == ["来自台词包的水提醒"]
finally:
    try:
        os.unlink(phrase_path)
    except OSError:
        pass
    pet._reload_phrase_packs()
assert cp.TR["zh"]["water_tips"] == orig
print("PHRASES OK")

# 6) 动作热键：脚本目标执行
marker = os.path.join(_tmpdir, "act_ran.txt")
bat = os.path.join(_tmpdir, "action_test.bat")
with open(bat, "w", encoding="ascii") as f:
    f.write("@echo off\r\necho ran>\"%s\"\r\n" % marker)
pet.action_targets["run_script"] = bat
pet._run_action_hotkey("run_script")
for _ in range(100):
    if os.path.exists(marker):
        break
    pump(0.05)
assert os.path.exists(marker), "run_script action did not run"
pet.action_targets.pop("run_script", None)
pet._save_settings()
# 热键分发（不真正触发系统动作）
pet._run_action_hotkey = lambda a: setattr(pet, "_e2e_act", a)
pet.action_hotkey_on = True
pet._hk_fire("act:screenshot")
assert getattr(pet, "_e2e_act", "") == "screenshot"
print("ACTION HOTKEY OK")

# 6b) 动作热键设置气泡：中文标签可读、8 行不重叠、目标设置闭环
pet.action_hotkey_map = {"screenshot": {"mods": ["Ctrl", "Alt"],
                                        "key": "s"}}
pet.action_targets = {"open_url": "https://example.com"}
pet._action_hotkey_settings()
pump(0.15)
dlg = pet.bubble
assert isinstance(dlg, cp.BubbleActionHotkeys), type(dlg)
assert dlg.winfo_exists()
assert not any(str(v).startswith("acthot_") for v in dlg._labels.values()), \
    dlg._labels
assert dlg._lay["body_h"] >= 400, dlg._lay["body_h"]
assert dlg._combo_labels["screenshot"].cget("text") == "Ctrl+Alt+s"
hit = next(r for r, k in dlg._hits if k == "target:open_url")
dlg._on_click(types.SimpleNamespace(x=(hit[0] + hit[2]) // 2,
                                    y=(hit[1] + hit[3]) // 2))
pump(0.15)
inp = pet.bubble
assert isinstance(inp, cp.BubbleInput), type(inp)
inp.var.set("https://example.org/clippy")
inp._ok()
pump(0.5)
dlg2 = pet.bubble
assert isinstance(dlg2, cp.BubbleActionHotkeys), type(dlg2)
assert pet.action_targets.get("open_url") == "https://example.org/clippy"
assert "example.org" in dlg2._status.get(), dlg2._status.get()
clear_hit = next(r for r, k in dlg2._hits if k == "clear")
dlg2._on_click(types.SimpleNamespace(x=(clear_hit[0] + clear_hit[2]) // 2,
                                     y=(clear_hit[1] + clear_hit[3]) // 2))
pump(0.08)
assert pet.action_hotkey_map == {}
assert dlg2.winfo_exists()
assert "清空" in dlg2._status.get(), dlg2._status.get()
dlg2.hide()
pump(0.08)
assert pet.bubble is None
pet.action_hotkey_map = {}
pet.action_targets = {}
pet._save_settings()
print("ACTION HOTKEY UI OK")

# 7) 文本输入气泡（日程/待办/动作目标共用）
dlg = pet._prompt_text("测试标题", "标签", "初始值", lambda v: None)
pump(0.08)
assert dlg.winfo_exists()
dlg.destroy()
pump(0.05)
print("PROMPT BUBBLE OK")

# 7a) 气泡按钮/关闭的键盘操作（Tab/↑↓ 选择、Enter/空格执行、Esc 关闭）
speech_calls = []
speech = cp.SpeechBubble(
    pet.root, "键盘测试", [("确定", "ok")],
    lambda k: speech_calls.append(k), None, auto_hide_ms=None,
    anchor=(200, 200))
pump(0.08)
assert speech.bind("<Escape>") and speech.bind("<Return>")
speech._kb_move(1)
assert speech._kb_sel == 0, speech._kb_sel
speech._kb_activate()
pump(0.08)
assert speech_calls == ["ok"], speech_calls
assert not speech.winfo_exists()
print("SPEECH BUBBLE KEYBOARD OK")

# 7b) 设置中心键盘操作（Tab/↑↓ 选择、Enter 执行、Esc 关闭）与新增入口
pet._settings_hub()
pump(0.15)
hub = pet.bubble
assert type(hub).__name__ == "BubbleMenu", type(hub)
assert hub._kb_targets and hub._kb_targets[-1][1] is None, hub._kb_targets
assert hub.bind("<Escape>") and hub.bind("<Return>"), "keyboard bindings missing"
hub._kb_move(1)
assert hub._kb_sel == 0 and hub._kb_box is not None, (hub._kb_sel, hub._kb_box)
hub._kb_sel = len(hub._kb_targets) - 1   # 关闭项
hub._kb_activate()
pump(0.1)
assert pet.bubble is None, pet.bubble
print("SETTINGS HUB KEYBOARD OK")

# 8) 诊断导出
diag = os.path.join(cp.USER_DATA_DIR, "e2e-diag.zip")
cp.export_diagnostics_zip(diag)
assert os.path.isfile(diag)
with zipfile.ZipFile(diag) as z:
    names = set(z.namelist())
    assert "info.txt" in names and "settings.redacted.json" in names
    info = z.read("info.txt").decode("utf-8")
    assert "version=%s" % cp.APP_VERSION in info
    red = json.loads(z.read("settings.redacted.json").decode("utf-8"))
    assert "history" not in red
print("DIAGNOSTICS OK")

# 9) 退出清理监听线程
lsn = pet._session_listener
assert lsn is not None
pet.quit()
for _ in range(50):
    time.sleep(0.02)
    if not lsn.thread.is_alive():
        break
assert not lsn.thread.is_alive(), "session listener kept running"
try:
    pet.root.destroy()
except Exception:
    pass
print("NEW FEATURES UI OK")

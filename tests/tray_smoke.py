# -*- coding: utf-8 -*-
"""真实 pystray 托盘回归（需 Windows 桌面会话；隔离 LOCALAPPDATA）。

覆盖：托盘创建、完整菜单镜像、真实重建（不 patch 刷新）、勾选同步、隐藏时
状态开关不上显 / UI 动作先显示、退出不显示。运行：python -X utf8 tests/tray_smoke.py
"""
import os
import shutil
import sys
import tempfile
import time
import types
from unittest.mock import Mock, patch

_tmpdir = tempfile.mkdtemp(prefix="clippy-tray-smoke-")
os.environ["LOCALAPPDATA"] = os.path.join(_tmpdir, "localappdata")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clippy_pet as cp  # noqa: E402
import clippy_menu as cm  # noqa: E402

cp.SETTINGS_FILE = os.path.join(_tmpdir, "settings.json")
cp.LEGACY_SETTINGS_FILE = os.path.join(_tmpdir, "legacy.json")
cp.DEFAULT_SETTINGS_FILE = cp.LEGACY_SETTINGS_FILE

pet = cp.ClippyPet()
pet.root.update()


def pump(sec=0.1):
    end = time.time() + sec
    while time.time() < end:
        pet.root.update()
        time.sleep(0.01)


def find_node(nodes, key):
    for n in nodes:
        if n.key == key:
            return n
        if n.children:
            hit = find_node(n.children, key)
            if hit is not None:
                return hit
    return None


def menu_texts(items):
    out = []
    for it in items:
        if hasattr(it, "submenu") and it.submenu is not None:
            out.append((it.text, menu_texts(list(it.submenu))))
        else:
            out.append(getattr(it, "text", None))
    return out


try:
    pump(0.3)
    assert pet._tray is not None, "real pystray icon was not created"
    assert getattr(pet._tray, "_menu_handle", None), "tray menu handle missing"
    items = list(pet._tray.menu)
    assert items[0].text == pet.tr("tray_hide"), items[0].text
    assert items[0].default is True, "show/hide must be the left-click default"
    assert items[1].text == pet.tr("tray_clickthrough_quick"), items[1].text
    flat = str(menu_texts(items))
    assert pet.tr("menu_settings") in flat and pet.tr("menu_exit") in flat
    assert pet.tr("menu_check_update") in flat
    print("TRAY CREATED OK")

    # 真实重建：点击穿透切换（不 patch _refresh_tray_menu）→ 托盘勾选随之变化
    old_click = pet._clickthrough_on
    old_sig = pet._tray_menu_sig
    with patch.object(cp._tray_mod, "set_clickthrough", return_value=True), \
            patch.object(pet, "say"):
        pet._set_clickthrough(True)
        pump(0.25)
        items = list(pet._tray.menu)
        assert items[1].checked is True
        assert pet._tray_menu_sig != old_sig, "signature did not change"
        pet._set_clickthrough(False)
        pump(0.25)
        assert list(pet._tray.menu)[1].checked is False
    assert pet._clickthrough_on == old_click
    print("TRAY CLICKTHROUGH REBUILD OK")

    # 签名未变时不重建（无状态变化保存不触发托盘重建）
    with patch.object(cp._menu, "build_tray_menu",
                      wraps=cm.build_tray_menu) as build:
        pet._save_settings()
        pump(0.15)
        assert build.call_count == 0, build.call_count
    print("TRAY SIGNATURE SKIP OK")

    # 置顶保存 → 勾选状态同步到真实托盘菜单
    pin_node = find_node(pet._menu_spec, "menu_pin")
    assert pin_node is not None
    old_pin = pet.pin_on
    pet.pin_on = not old_pin
    pet._save_settings()
    pump(0.25)
    tray_items = list(pet._tray.menu)
    win = next(it for it in tray_items if getattr(it, "submenu", None) is not None
               and it.text == pet.tr("menu_window"))
    pin_item = next(it for it in list(win.submenu)
                    if getattr(it, "submenu", None) is None
                    and it.text == pet.tr("menu_pin"))
    assert pin_item.checked is (not old_pin), pin_item.checked
    pet.pin_on = old_pin
    pet._save_settings()
    pump(0.2)
    print("TRAY CHECKED SYNC OK")

    # 隐藏状态：纯状态节点保持隐藏；需要 UI 的节点先显示；退出不显示
    with patch.object(pet, "_refresh_tray_menu"):
        pet._tray_hidden = True
        pet._tray_toggle_pet = Mock(side_effect=lambda: setattr(
            pet, "_tray_hidden", False))
        state_node = types.SimpleNamespace(
            kind="command", key="menu_pin", needs_visible=False,
            action=Mock())
        pet._tray_q.put(("menu", state_node))
        pet._tray_pump()
        assert state_node.action.call_count == 1
        pet._tray_toggle_pet.assert_not_called()
        pet._tray_hidden = True
        exit_node = types.SimpleNamespace(
            kind="command", key="menu_exit", needs_visible=True,
            action=Mock())
        pet._tray_q.put(("menu", exit_node))
        pet._tray_pump()
        assert exit_node.action.call_count == 1
        pet._tray_toggle_pet.assert_not_called()
        pet._tray_hidden = True
        ui_node = types.SimpleNamespace(
            kind="command", key="menu_settings", needs_visible=True,
            action=Mock())
        pet._tray_q.put(("menu", ui_node))
        pet._tray_pump()
        pet._tray_toggle_pet.assert_called_once_with()
        assert ui_node.action.call_count == 1
        assert pet._tray_hidden is False
    print("TRAY HIDDEN ACTION RULES OK")
    print("TRAY SMOKE OK")
finally:
    try:
        pet.quit()
    except Exception:
        pass
    for _ in range(50):
        time.sleep(0.02)
        if getattr(pet, "_tray", None) is None:
            break
    try:
        pet.root.destroy()
    except Exception:
        pass
    shutil.rmtree(_tmpdir, ignore_errors=True)

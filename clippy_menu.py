# -*- coding: utf-8 -*-
"""右键菜单与托盘菜单：共享的声明式菜单模型。

`build_spec()` 按当前状态生成纯数据菜单树（MenuNode），Tk 右键菜单与 pystray
托盘菜单都由同一棵树渲染，保证条目、子菜单、勾选/单选状态一致；每个节点带
`needs_visible` 标记：纯状态开关在托盘隐藏时可直接执行，需要 UI/动画的动作会
先显示宠物。Tk 变量、皮肤缩略图只在主线程生成与读取。
"""
import os
import tkinter as tk

_ctx = {}


def configure(**kw):
    _ctx.update(kw)


class MenuNode:
    """菜单节点；kind: command/check/radio/cascade/separator。"""

    __slots__ = ("kind", "key", "label", "action", "var", "value", "image",
                 "needs_visible", "children")

    def __init__(self, kind, key="", label="", action=None, var=None,
                 value=None, image=None, needs_visible=True, children=None):
        self.kind = kind
        self.key = key
        self.label = label
        self.action = action
        self.var = var
        self.value = value
        self.image = image
        self.needs_visible = needs_visible
        self.children = children or []

    def checked(self):
        """当前勾选/单选状态（供托盘快照与键盘调用读取）。"""
        if self.kind == "check":
            return _truthy(self.var.get())
        if self.kind == "radio":
            cur = self.var.get()
            try:
                return float(cur) == float(self.value)
            except (TypeError, ValueError):
                return str(cur) == str(self.value)
        return None


def _truthy(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val).strip().lower() not in ("", "0", "false", "no", "off")


def invoke_node(node):
    """按 Tk 菜单语义执行节点（勾选先翻转变量、单选先写值，再调用命令）。"""
    if node.kind == "check":
        node.var.set(not node.checked())
        if node.action:
            node.action()
    elif node.kind == "radio":
        node.var.set(node.value)
        if node.action:
            node.action()
    elif node.action:
        node.action()


def count_items(nodes):
    """菜单树条目数（用于启动/重建耗时诊断）。"""
    return sum(1 if n.kind != "cascade" else 1 + count_items(n.children)
               for n in nodes)


def _sep():
    return MenuNode("separator", needs_visible=False)


def _cascade(key, label, children):
    return MenuNode("cascade", key, label, children=children,
                    needs_visible=False)


def _cmd(key, label, action, needs_visible=True):
    return MenuNode("command", key, label, action=action,
                    needs_visible=needs_visible)


def _chk(key, label, var, action, needs_visible=True):
    return MenuNode("check", key, label, action=action, var=var,
                    needs_visible=needs_visible)


def _rad(key, label, var, value, action, needs_visible=True, image=None):
    return MenuNode("radio", key, label, action=action, var=var, value=value,
                    image=image, needs_visible=needs_visible)


def build_spec(pet):
    """按当前状态构建完整菜单树（同时创建/同步 Tk 菜单变量）。"""
    tr = pet.tr
    SKINS = _ctx["skins"]
    ZOOM_STEPS = _ctx["zoom_steps"]
    SOUND_KEYS = _ctx["sound_keys"]

    # ---- 提醒（稍后提醒 / 安静时段） ----
    pet.quiet_var = tk.BooleanVar(value=pet.quiet_enabled)
    pet.quiet2_var = tk.BooleanVar(value=pet.quiet2_enabled)
    rm = [
        _cmd("menu_snooze", tr("menu_snooze"), pet._snooze_settings),
        _sep(),
        _chk("menu_quiet_on", tr("menu_quiet_on"), pet.quiet_var,
             pet._toggle_quiet, needs_visible=False),
        _cmd("menu_quiet", tr("menu_quiet"), pet._quiet_settings),
        _chk("menu_quiet2_on", tr("menu_quiet2_on"), pet.quiet2_var,
             pet._toggle_quiet2, needs_visible=False),
        _cmd("menu_quiet2", tr("menu_quiet2"), pet._quiet2_settings),
    ]
    nodes = [_cascade("menu_reminders", tr("menu_reminders"), rm)]

    # ---- 暂停提醒（一级菜单） ----
    pmenu = [
        _cmd("pause_%d" % mins, tr(key),
             lambda mm=mins: pet._pause_reminders(mm), needs_visible=False)
        for mins, key in ((30, "pause_30"), (60, "pause_60"),
                          (120, "pause_120"))
    ]
    pmenu += [
        _sep(),
        _cmd("pause_resume", tr("pause_resume"),
             lambda: pet._pause_reminders(0), needs_visible=False),
    ]
    nodes.append(_cascade("menu_pause", tr("menu_pause"), pmenu))

    # ---- 定时日程 ----
    scm = [
        _cmd("schedule_add_daily", tr("schedule_add_daily"),
             lambda: pet._prompt_schedule_add(list(range(7)))),
        _cmd("schedule_add_weekdays", tr("schedule_add_weekdays"),
             lambda: pet._prompt_schedule_add(list(range(5)))),
        _cmd("schedule_add_weekend", tr("schedule_add_weekend"),
             lambda: pet._prompt_schedule_add([5, 6])),
    ]
    if getattr(pet, "schedules", None):
        scm.append(_sep())
        for s in pet.schedules:
            sid = s.get("id")
            sv = tk.BooleanVar(value=bool(s.get("enabled", True)))
            scm.append(_chk(
                "schedule:%s:enable" % sid, pet._schedule_label(s), sv,
                lambda sid=sid, v=sv: pet._set_schedule_enabled(sid, v.get()),
                needs_visible=False))
        dm = []
        for s in pet.schedules:
            sid = s.get("id")
            dm.append(_cmd(
                "schedule:%s:remove" % sid,
                pet._schedule_label(s, short=True),
                lambda sid=sid: pet._remove_schedule(sid),
                needs_visible=False))
        dm += [
            _sep(),
            _cmd("schedule_clear_all", tr("schedule_clear_all"),
                 pet._clear_schedules, needs_visible=False),
        ]
        scm.append(_cascade("schedule_manage", tr("schedule_manage"), dm))
    nodes.append(_cascade("menu_schedules", tr("menu_schedules"), scm))

    # ---- 健康模式：喝水/锻炼/护眼 ----
    pet.water_var = tk.BooleanVar(value=pet.water_enabled)
    pet.ex_var = tk.BooleanVar(value=pet.exercise_enabled)
    pet.eye_var = tk.BooleanVar(value=getattr(pet, "eye_enabled", False))
    hm = [
        _cmd("health_toggle",
             tr("health_disable" if pet._health_mode_active()
                else "health_enable"),
             pet._toggle_health_mode, needs_visible=False),
        _sep(),
        _chk("menu_water", tr("menu_water"), pet.water_var,
             pet._toggle_water, needs_visible=False),
        _cmd("menu_water_settings", tr("menu_water_settings"),
             pet._water_settings),
        _chk("menu_ex", tr("menu_ex"), pet.ex_var,
             pet._toggle_exercise, needs_visible=False),
        _cmd("menu_ex_settings", tr("menu_ex_settings"),
             pet._exercise_settings),
        _sep(),
        _chk("menu_eye", tr("menu_eye"), pet.eye_var,
             pet._toggle_eye, needs_visible=False),
    ]
    pet.eye_interval_var = tk.IntVar(
        value=max(1, int(getattr(pet, "eye_interval", 20 * 60000) // 60000)))
    em = [
        _rad("eye_interval:%d" % mm, tr("eye_every", n=mm),
             pet.eye_interval_var, mm,
             lambda m=mm: pet._set_eye_interval(m), needs_visible=False)
        for mm in (20, 30, 45, 60)
    ]
    hm.append(_cascade("menu_eye_interval", tr("menu_eye_interval"), em))
    nodes.append(_cascade("menu_health", tr("menu_health"), hm))

    # ---- 待办清单 ----
    tdm = [_cmd("todo_add", tr("todo_add"), pet._prompt_todo_add)]
    open_todos = [t for t in getattr(pet, "todos", [])
                  if not t.get("done")]
    done_todos = [t for t in getattr(pet, "todos", []) if t.get("done")]
    if open_todos:
        tdm.append(_sep())
        for t in open_todos[:12]:
            txt = str(t.get("text", ""))
            if len(txt) > 18:
                txt = txt[:17] + "…"
            tid = t.get("id")
            tdm.append(_cmd("todo:%s:done" % tid,
                            tr("todo_mark_done", text=txt),
                            lambda tid=tid: pet._complete_todo(tid),
                            needs_visible=False))
    if done_todos:
        dm2 = []
        for t in done_todos[:20]:
            tid = t.get("id")
            txt = str(t.get("text", ""))
            if len(txt) > 18:
                txt = txt[:17] + "…"
            dm2.append(_cmd(
                "todo:%s:reopen" % tid,
                tr("todo_reopen_item", text=txt),
                lambda tid=tid: pet._reopen_todo(tid),
                needs_visible=False))
        dm2 += [
            _sep(),
            _cmd("todo_clear_done", tr("todo_clear_done_menu"),
                 pet._clear_done_todos, needs_visible=False),
        ]
        tdm.append(_cascade("todo_done_group",
                            tr("todo_done_group", n=len(done_todos)), dm2))
    tdm += [
        _sep(),
        _cmd("todo_view", tr("todo_view"), pet._show_todos),
        _cmd("todo_clear_all", tr("todo_clear_all"), pet._clear_todos,
             needs_visible=False),
    ]
    nodes.append(_cascade("menu_todos", tr("menu_todos"), tdm))

    # ---- 番茄钟 ----
    tom = [
        _cmd("menu_pomo_start", tr("menu_pomo_start"), pet.start_pomodoro,
             needs_visible=False),
        _cmd("menu_pomo_stop", tr("menu_pomo_stop"), pet.stop_pomodoro,
             needs_visible=False),
        _cmd("menu_pomo_settings", tr("menu_pomo_settings"), pet._pomo_settings),
    ]
    nodes.append(_cascade("menu_pomodoro", tr("menu_pomodoro"), tom))

    # ---- 外观：表演动作 / 大小 / 换肤 / 主题 ----
    emo = [
        _cmd("perform:" + str(sem), tr(tkey),
             lambda s=sem: pet._do_act(s))
        for tkey, sem in pet._perform_items_for_skin()
    ]
    pet.zoom_var = tk.DoubleVar(value=pet.zoom)
    zm = [
        _rad("zoom:%g" % z, "%g%%" % (z * 100), pet.zoom_var, z,
             lambda zz=z: pet._set_zoom(zz))
        for z in ZOOM_STEPS
    ]
    pet.skin_var = tk.StringVar(value=pet.skin)
    pet._skin_thumbs = {}
    sk = []
    for sid, label in SKINS:
        thumb = pet._skin_thumb(sid)
        pet._skin_thumbs[sid] = thumb
        sk.append(_rad("skin:" + sid, label, pet.skin_var, sid,
                       lambda s=sid: pet._set_skin(s), image=thumb))
    pet.theme_var = tk.StringVar(
        value=getattr(pet, "bubble_theme", "classic"))
    thm = [
        _rad("theme:" + tname, tr(tkey), pet.theme_var, tname,
             lambda n=tname: pet._set_bubble_theme(n))
        for tname, tkey in (("classic", "theme_classic"),
                            ("dark", "theme_dark"),
                            ("light", "theme_light"))
    ]
    am = [
        _cascade("menu_perform", tr("menu_perform"), emo),
        _cascade("menu_size", tr("menu_size"), zm),
        _cascade("menu_skin", tr("menu_skin"), sk),
        _cascade("menu_theme", tr("menu_theme"), thm),
        _sep(),
        _cmd("menu_reset_pos", tr("menu_reset_pos"), pet._reset_position),
    ]
    nodes.append(_cascade("menu_appearance", tr("menu_appearance"), am))

    # ---- 窗口与系统 ----
    pet.pin_var = tk.BooleanVar(value=pet.pin_on)
    pet.dnd_var = tk.BooleanVar(value=pet.dnd_on)
    pet.auto_var = tk.BooleanVar(value=pet.autostart_on)
    pet.clickthrough_var = tk.BooleanVar(value=pet._clickthrough_on)
    pet.hotkey_var = tk.BooleanVar(value=pet.hotkey_on)
    pet.action_hotkey_var = tk.BooleanVar(
        value=getattr(pet, "action_hotkey_on", False))
    pet.sound_var = tk.BooleanVar(value=pet.sound_on)
    pet.sound_choice_var = tk.StringVar(value=pet.sound_choice)
    pet.sound_volume_var = tk.IntVar(value=pet.sound_volume)
    pet.auto_update_var = tk.BooleanVar(value=pet.auto_check_update)
    pet.interval_var = tk.IntVar(value=pet.update_check_hours)

    ahm = [
        _chk("menu_action_hotkey_on", tr("menu_action_hotkey_on"),
             pet.action_hotkey_var, pet._toggle_action_hotkeys,
             needs_visible=False),
        _cmd("menu_action_hotkey_cfg", tr("menu_action_hotkey_cfg"),
             pet._action_hotkey_settings),
        _sep(),
    ]
    for act, tkey in (("open_url", "acthot_url"),
                      ("open_app", "acthot_app"),
                      ("run_script", "acthot_script")):
        tgt = str((getattr(pet, "action_targets", {}) or {}).get(act, ""))
        shown = (os.path.basename(tgt) if act != "open_url" else tgt) \
            if tgt else tr("acthot_not_set")
        if len(shown) > 26:
            shown = "…" + shown[-25:]
        ahm.append(_cmd(
            "acthot_target:" + act,
            tr("menu_acthot_target", n=tr(tkey), v=shown),
            lambda a=act: pet._action_target_prompt(a)))

    sm = [
        _rad("sound:" + key, tr("sound_" + key), pet.sound_choice_var,
             key, lambda k=key: pet._pick_sound(k), needs_visible=False)
        for key in SOUND_KEYS
    ]
    sm += [
        _rad("sound:custom", tr("sound_custom"), pet.sound_choice_var,
             "custom", pet._pick_custom_sound),
        _sep(),
        _cascade("menu_sound_volume", tr("menu_sound_volume"), [
            _rad("volume:%d" % vv, "%d%%" % vv, pet.sound_volume_var, vv,
                 lambda n=vv: pet._set_sound_volume(n), needs_visible=False)
            for vv in (25, 50, 75, 100)
        ]),
    ]
    wm = [
        _chk("menu_pin", tr("menu_pin"), pet.pin_var, pet._toggle_pin,
             needs_visible=False),
        _chk("menu_clickthrough", tr("menu_clickthrough"),
             pet.clickthrough_var, pet._toggle_clickthrough,
             needs_visible=False),
        _chk("menu_dnd", tr("menu_dnd"), pet.dnd_var, pet._toggle_dnd,
             needs_visible=False),
        _chk("menu_auto", tr("menu_auto"), pet.auto_var,
             pet._toggle_autostart, needs_visible=False),
        _chk("menu_hotkey", tr("menu_hotkey"), pet.hotkey_var,
             pet._toggle_hotkey, needs_visible=False),
        _cmd("settings_hotkeys", tr("settings_hotkeys"),
             pet._hotkey_settings),
        _cascade("menu_action_hotkeys", tr("menu_action_hotkeys"), ahm),
        _chk("menu_sound", tr("menu_sound"), pet.sound_var,
             pet._toggle_sound, needs_visible=False),
        _cascade("menu_sound_pick", tr("menu_sound_pick"), sm),
        _sep(),
        _chk("menu_auto_update", tr("menu_auto_update"),
             pet.auto_update_var, pet._toggle_auto_update,
             needs_visible=False),
        _cmd("menu_check_update", tr("menu_check_update"),
             lambda: pet._check_updates(manual=True)),
        _cmd("menu_mirror", tr("menu_mirror"), pet._mirror_settings),
        _cascade("menu_update_interval", tr("menu_update_interval"), [
            _rad("interval:%d" % hh, "%dh" % hh, pet.interval_var, hh,
                 lambda h=hh: pet._set_interval(h), needs_visible=False)
            for hh in (6, 12, 24)
        ]),
    ]
    nodes.append(_cascade("menu_window", tr("menu_window"), wm))

    # ---- 其他 ----
    nodes += [
        _sep(),
        _cmd("menu_settings", tr("menu_settings"), pet._settings_hub),
        _cmd("menu_greet", tr("menu_greet"), pet._greet),
        _cmd("menu_history", tr("menu_history"), pet._show_history),
        _cmd("menu_reload_phrases", tr("menu_reload_phrases"),
             pet._reload_phrase_packs),
        _cmd("menu_about", tr("menu_about"), pet._about),
        _cmd("menu_lang", tr("menu_lang"), pet._toggle_lang,
             needs_visible=False),
        _sep(),
        _cmd("menu_exit", tr("menu_exit"), pet.quit, needs_visible=False),
    ]
    return nodes


def _render_tk(pet, parent, nodes):
    font = _ctx["menu_font"](10)
    m = tk.Menu(parent, tearoff=0, font=font)
    for n in nodes:
        if n.kind == "separator":
            m.add_separator()
        elif n.kind == "cascade":
            m.add_cascade(label=n.label,
                          menu=_render_tk(pet, m, n.children))
        elif n.kind == "command":
            if n.image is not None:
                m.add_command(label=n.label, command=n.action,
                              image=n.image, compound="left")
            else:
                m.add_command(label=n.label, command=n.action)
        elif n.kind == "check":
            m.add_checkbutton(label=n.label, variable=n.var,
                              command=n.action)
        elif n.kind == "radio":
            if n.image is not None:
                m.add_radiobutton(label=n.label, value=n.value,
                                  variable=n.var, command=n.action,
                                  image=n.image, compound="left")
            else:
                m.add_radiobutton(label=n.label, value=n.value,
                                  variable=n.var, command=n.action)
    return m


def build_menu(pet):
    """构建 Tk 右键菜单，并保存同一份菜单树供托盘使用。"""
    nodes = build_spec(pet)
    pet._menu_spec = nodes
    pet._menu_rev = getattr(pet, "_menu_rev", 0) + 1
    pet.menu = _render_tk(pet, pet.root, nodes)


def _tray_action(post, node):
    def _on_click(icon, item):
        post(("menu", node))
    return _on_click


def _tray_items(nodes, post, pystray):
    out = []
    for n in nodes:
        if n.kind == "separator":
            out.append(pystray.Menu.SEPARATOR)
        elif n.kind == "cascade":
            out.append(pystray.MenuItem(
                n.label, pystray.Menu(*_tray_items(n.children, post, pystray))))
        elif n.kind in ("command", "check", "radio"):
            kwargs = {}
            if n.kind in ("check", "radio"):
                checked = bool(n.checked())
                kwargs["checked"] = lambda item, v=checked: v
            if n.kind == "radio":
                kwargs["radio"] = True
            out.append(pystray.MenuItem(
                n.label,
                _tray_action(post, n),
                **kwargs))
    return out


def build_tray_menu(pet, post, pystray=None):
    """构建托盘菜单：顶部快捷显示/隐藏（左键默认）与点击穿透开关，后接完整右键菜单。

    返回纯数据快照（不含 Tk 访问），由主线程在状态变化后重建并赋给
    pystray.Icon.menu；动作通过 ``post(("menu", node))`` 交给主线程执行。
    """
    if pystray is None:
        import pystray
    nodes = getattr(pet, "_menu_spec", None)
    if nodes is None:
        nodes = build_spec(pet)
    hidden = bool(getattr(pet, "_tray_hidden", False))
    click_checked = bool(getattr(pet, "_clickthrough_on", False))
    top = [
        pystray.MenuItem(
            pet.tr("tray_show" if hidden else "tray_hide"),
            lambda icon, item: post("toggle"),
            default=True),
        pystray.MenuItem(
            pet.tr("tray_clickthrough_quick"),
            lambda icon, item: post("toggle_clickthrough"),
            checked=lambda item, v=click_checked: v),
        pystray.Menu.SEPARATOR,
    ] + _tray_items(nodes, post, pystray)
    return pystray.Menu(*top)

# -*- coding: utf-8 -*-
"""右键菜单构建（从主程序拆出；依赖通过 configure 注入）。"""
import os
import tkinter as tk

_ctx = {}


def configure(**kw):
    _ctx.update(kw)


def build_menu(pet):
    _menu_font = _ctx["menu_font"]
    SKINS = _ctx["skins"]
    ZOOM_STEPS = _ctx["zoom_steps"]
    SOUND_KEYS = _ctx["sound_keys"]
    m = tk.Menu(pet.root, tearoff=0, font=_menu_font(10))

    # ---- 提醒（稍后提醒 / 安静时段） ----
    rm = tk.Menu(m, tearoff=0, font=_menu_font(10))
    rm.add_command(label=pet.tr("menu_snooze"),
                   command=pet._snooze_settings)
    rm.add_separator()
    pet.quiet_var = tk.BooleanVar(value=pet.quiet_enabled)
    rm.add_checkbutton(label=pet.tr("menu_quiet_on"),
                       variable=pet.quiet_var, command=pet._toggle_quiet)
    rm.add_command(label=pet.tr("menu_quiet"),
                   command=pet._quiet_settings)
    pet.quiet2_var = tk.BooleanVar(value=pet.quiet2_enabled)
    rm.add_checkbutton(label=pet.tr("menu_quiet2_on"),
                       variable=pet.quiet2_var,
                       command=pet._toggle_quiet2)
    rm.add_command(label=pet.tr("menu_quiet2"),
                   command=pet._quiet2_settings)
    m.add_cascade(label=pet.tr("menu_reminders"), menu=rm)

    # 暂停提醒（一级菜单）
    pmenu = tk.Menu(m, tearoff=0, font=_menu_font(10))
    for mins, key in ((30, "pause_30"), (60, "pause_60"),
                      (120, "pause_120")):
        pmenu.add_command(label=pet.tr(key),
                          command=lambda mm=mins: pet._pause_reminders(mm))
    pmenu.add_separator()
    pmenu.add_command(label=pet.tr("pause_resume"),
                      command=lambda: pet._pause_reminders(0))
    m.add_cascade(label=pet.tr("menu_pause"), menu=pmenu)

    # 定时日程 / 健康模式 / 待办清单（一级菜单）
    scm = tk.Menu(m, tearoff=0, font=_menu_font(10))
    scm.add_command(
        label=pet.tr("schedule_add_daily"),
        command=lambda: pet._prompt_schedule_add(list(range(7))))
    scm.add_command(
        label=pet.tr("schedule_add_weekdays"),
        command=lambda: pet._prompt_schedule_add(list(range(5))))
    scm.add_command(
        label=pet.tr("schedule_add_weekend"),
        command=lambda: pet._prompt_schedule_add([5, 6]))
    if getattr(pet, "schedules", None):
        scm.add_separator()
        for s in pet.schedules:
            sid = s.get("id")
            sv = tk.BooleanVar(value=bool(s.get("enabled", True)))
            scm.add_checkbutton(
                label=pet._schedule_label(s), variable=sv,
                command=lambda sid=sid, v=sv:
                pet._set_schedule_enabled(sid, v.get()))
        dm = tk.Menu(scm, tearoff=0, font=_menu_font(10))
        for s in pet.schedules:
            sid = s.get("id")
            dm.add_command(
                label=pet._schedule_label(s, short=True),
                command=lambda sid=sid: pet._remove_schedule(sid))
        dm.add_separator()
        dm.add_command(label=pet.tr("schedule_clear_all"),
                       command=pet._clear_schedules)
        scm.add_cascade(label=pet.tr("schedule_manage"), menu=dm)
    m.add_cascade(label=pet.tr("menu_schedules"), menu=scm)

    hm = tk.Menu(m, tearoff=0, font=_menu_font(10))
    hm.add_command(
        label=pet.tr("health_disable" if pet._health_mode_active()
                      else "health_enable"),
        command=pet._toggle_health_mode)
    hm.add_separator()
    # 喝水 / 锻炼提醒及其设置归入健康模式
    pet.water_var = tk.BooleanVar(value=pet.water_enabled)
    hm.add_checkbutton(label=pet.tr("menu_water"), variable=pet.water_var,
                       command=pet._toggle_water)
    hm.add_command(label=pet.tr("menu_water_settings"),
                   command=pet._water_settings)
    pet.ex_var = tk.BooleanVar(value=pet.exercise_enabled)
    hm.add_checkbutton(label=pet.tr("menu_ex"), variable=pet.ex_var,
                       command=pet._toggle_exercise)
    hm.add_command(label=pet.tr("menu_ex_settings"),
                   command=pet._exercise_settings)
    hm.add_separator()
    pet.eye_var = tk.BooleanVar(value=getattr(pet, "eye_enabled", False))
    hm.add_checkbutton(label=pet.tr("menu_eye"), variable=pet.eye_var,
                       command=pet._toggle_eye)
    pet.eye_interval_var = tk.IntVar(
        value=max(1, int(getattr(pet, "eye_interval", 20 * 60000)
                         // 60000)))
    em = tk.Menu(hm, tearoff=0, font=_menu_font(10))
    for mm in (20, 30, 45, 60):
        em.add_radiobutton(label=pet.tr("eye_every", n=mm), value=mm,
                           variable=pet.eye_interval_var,
                           command=lambda m=mm: pet._set_eye_interval(m))
    hm.add_cascade(label=pet.tr("menu_eye_interval"), menu=em)
    m.add_cascade(label=pet.tr("menu_health"), menu=hm)

    tdm = tk.Menu(m, tearoff=0, font=_menu_font(10))
    tdm.add_command(label=pet.tr("todo_add"),
                    command=pet._prompt_todo_add)
    open_todos = [t for t in getattr(pet, "todos", [])
                  if not t.get("done")]
    done_todos = [t for t in getattr(pet, "todos", []) if t.get("done")]
    if open_todos:
        tdm.add_separator()
        for t in open_todos[:12]:
            txt = str(t.get("text", ""))
            if len(txt) > 18:
                txt = txt[:17] + "…"
            tid = t.get("id")
            tdm.add_command(
                label=pet.tr("todo_mark_done", text=txt),
                command=lambda tid=tid: pet._complete_todo(tid))
    if done_todos:
        dm2 = tk.Menu(tdm, tearoff=0, font=_menu_font(10))
        for t in done_todos[:20]:
            txt = str(t.get("text", ""))
            if len(txt) > 18:
                txt = txt[:17] + "…"
            tid = t.get("id")
            dm2.add_command(
                label=pet.tr("todo_reopen_item", text=txt),
                command=lambda tid=tid: pet._reopen_todo(tid))
        dm2.add_separator()
        dm2.add_command(label=pet.tr("todo_clear_done_menu"),
                        command=pet._clear_done_todos)
        tdm.add_cascade(label=pet.tr("todo_done_group",
                                      n=len(done_todos)), menu=dm2)
    tdm.add_separator()
    tdm.add_command(label=pet.tr("todo_view"), command=pet._show_todos)
    tdm.add_command(label=pet.tr("todo_clear_all"),
                    command=pet._clear_todos)
    m.add_cascade(label=pet.tr("menu_todos"), menu=tdm)

    # ---- 番茄钟 ----
    tom = tk.Menu(m, tearoff=0, font=_menu_font(10))
    tom.add_command(label=pet.tr("menu_pomo_start"),
                    command=pet.start_pomodoro)
    tom.add_command(label=pet.tr("menu_pomo_stop"),
                    command=pet.stop_pomodoro)
    tom.add_command(label=pet.tr("menu_pomo_settings"),
                    command=pet._pomo_settings)
    m.add_cascade(label=pet.tr("menu_pomodoro"), menu=tom)

    # ---- 外观：表演动作 / 大小 / 换肤 ----
    am = tk.Menu(m, tearoff=0, font=_menu_font(10))
    emo = tk.Menu(am, tearoff=0, font=_menu_font(10))
    for tkey, sem in pet._perform_items_for_skin():
        emo.add_command(label=pet.tr(tkey),
                        command=lambda s=sem: pet._do_act(s))
    am.add_cascade(label=pet.tr("menu_perform"), menu=emo)
    zm = tk.Menu(am, tearoff=0, font=_menu_font(10))
    pet.zoom_var = tk.DoubleVar(value=pet.zoom)
    for z in ZOOM_STEPS:
        zm.add_radiobutton(
            label="%g%%" % (z * 100),
            value=z, variable=pet.zoom_var,
            command=lambda zz=z: pet._set_zoom(zz))
    am.add_cascade(label=pet.tr("menu_size"), menu=zm)
    sk = tk.Menu(am, tearoff=0, font=_menu_font(10))
    pet.skin_var = tk.StringVar(value=pet.skin)
    pet._skin_thumbs = {}
    for sid, label in SKINS:
        thumb = pet._skin_thumb(sid)
        pet._skin_thumbs[sid] = thumb
        sk.add_radiobutton(label=label, value=sid, image=thumb,
                           compound="left", variable=pet.skin_var,
                           command=lambda s=sid: pet._set_skin(s))
    am.add_cascade(label=pet.tr("menu_skin"), menu=sk)
    thm = tk.Menu(am, tearoff=0, font=_menu_font(10))
    pet.theme_var = tk.StringVar(
        value=getattr(pet, "bubble_theme", "classic"))
    for tname, tkey in (("classic", "theme_classic"),
                        ("dark", "theme_dark"),
                        ("light", "theme_light")):
        thm.add_radiobutton(label=pet.tr(tkey), value=tname,
                            variable=pet.theme_var,
                            command=lambda n=tname:
                            pet._set_bubble_theme(n))
    am.add_cascade(label=pet.tr("menu_theme"), menu=thm)
    am.add_separator()
    am.add_command(label=pet.tr("menu_reset_pos"),
                   command=pet._reset_position)
    m.add_cascade(label=pet.tr("menu_appearance"), menu=am)

    # ---- 窗口与系统：置顶/免打扰/自启/快捷键/声音/更新 ----
    wm = tk.Menu(m, tearoff=0, font=_menu_font(10))
    pet.pin_var = tk.BooleanVar(value=pet.pin_on)
    pet.dnd_var = tk.BooleanVar(value=pet.dnd_on)
    pet.auto_var = tk.BooleanVar(value=pet.autostart_on)
    wm.add_checkbutton(label=pet.tr("menu_pin"), variable=pet.pin_var,
                       command=pet._toggle_pin)
    pet.clickthrough_var = tk.BooleanVar(value=pet._clickthrough_on)
    wm.add_checkbutton(label=pet.tr("menu_clickthrough"),
                       variable=pet.clickthrough_var,
                       command=pet._toggle_clickthrough)
    wm.add_checkbutton(label=pet.tr("menu_dnd"), variable=pet.dnd_var,
                       command=pet._toggle_dnd)
    wm.add_checkbutton(label=pet.tr("menu_auto"), variable=pet.auto_var,
                       command=pet._toggle_autostart)
    pet.hotkey_var = tk.BooleanVar(value=pet.hotkey_on)
    wm.add_checkbutton(label=pet.tr("menu_hotkey"),
                       variable=pet.hotkey_var,
                       command=pet._toggle_hotkey)
    wm.add_command(label=pet.tr("settings_hotkeys"),
                   command=pet._hotkey_settings)
    ahm = tk.Menu(wm, tearoff=0, font=_menu_font(10))
    pet.action_hotkey_var = tk.BooleanVar(
        value=getattr(pet, "action_hotkey_on", False))
    ahm.add_checkbutton(label=pet.tr("menu_action_hotkey_on"),
                        variable=pet.action_hotkey_var,
                        command=pet._toggle_action_hotkeys)
    ahm.add_command(label=pet.tr("menu_action_hotkey_cfg"),
                    command=pet._action_hotkey_settings)
    ahm.add_separator()
    for act, tkey in (("open_url", "acthot_url"),
                      ("open_app", "acthot_app"),
                      ("run_script", "acthot_script")):
        tgt = str((getattr(pet, "action_targets", {}) or {}).get(act, ""))
        shown = (os.path.basename(tgt) if act != "open_url" else tgt) \
            if tgt else pet.tr("acthot_not_set")
        if len(shown) > 26:
            shown = "…" + shown[-25:]
        ahm.add_command(
            label=pet.tr("menu_acthot_target",
                          n=pet.tr(tkey), v=shown),
            command=lambda a=act: pet._action_target_prompt(a))
    wm.add_cascade(label=pet.tr("menu_action_hotkeys"), menu=ahm)
    pet.sound_var = tk.BooleanVar(value=pet.sound_on)
    wm.add_checkbutton(label=pet.tr("menu_sound"),
                       variable=pet.sound_var,
                       command=pet._toggle_sound)
    sm = tk.Menu(wm, tearoff=0, font=_menu_font(10))
    pet.sound_choice_var = tk.StringVar(value=pet.sound_choice)
    for key in SOUND_KEYS:
        sm.add_radiobutton(label=pet.tr("sound_" + key), value=key,
                           variable=pet.sound_choice_var,
                           command=lambda k=key: pet._pick_sound(k))
    sm.add_radiobutton(label=pet.tr("sound_custom"), value="custom",
                       variable=pet.sound_choice_var,
                       command=pet._pick_custom_sound)
    sm.add_separator()
    pet.sound_volume_var = tk.IntVar(value=pet.sound_volume)
    vm = tk.Menu(sm, tearoff=0, font=_menu_font(10))
    for vv in (25, 50, 75, 100):
        vm.add_radiobutton(label="%d%%" % vv, value=vv,
                           variable=pet.sound_volume_var,
                           command=lambda n=vv: pet._set_sound_volume(n))
    sm.add_cascade(label=pet.tr("menu_sound_volume"), menu=vm)
    wm.add_cascade(label=pet.tr("menu_sound_pick"), menu=sm)
    wm.add_separator()
    pet.auto_update_var = tk.BooleanVar(value=pet.auto_check_update)
    wm.add_checkbutton(label=pet.tr("menu_auto_update"),
                       variable=pet.auto_update_var,
                       command=pet._toggle_auto_update)
    wm.add_command(label=pet.tr("menu_check_update"),
                   command=lambda: pet._check_updates(manual=True))
    wm.add_command(label=pet.tr("menu_mirror"),
                   command=pet._mirror_settings)
    im = tk.Menu(wm, tearoff=0, font=_menu_font(10))
    pet.interval_var = tk.IntVar(value=pet.update_check_hours)
    for hh in (6, 12, 24):
        im.add_radiobutton(label="%dh" % hh, value=hh,
                           variable=pet.interval_var,
                           command=lambda h=hh: pet._set_interval(h))
    wm.add_cascade(label=pet.tr("menu_update_interval"), menu=im)
    m.add_cascade(label=pet.tr("menu_window"), menu=wm)

    # ---- 其他 ----
    m.add_separator()
    m.add_command(label=pet.tr("menu_settings"),
                  command=pet._settings_hub)
    m.add_command(label=pet.tr("menu_greet"), command=pet._greet)
    m.add_command(label=pet.tr("menu_history"), command=pet._show_history)
    m.add_command(label=pet.tr("menu_reload_phrases"),
                  command=pet._reload_phrase_packs)
    m.add_command(label=pet.tr("menu_about"), command=pet._about)
    m.add_command(label=pet.tr("menu_lang"), command=pet._toggle_lang)
    m.add_separator()
    m.add_command(label=pet.tr("menu_exit"), command=pet.quit)
    pet.menu = m


def _tray_checked(menu, index, root):
    """读取 Tk 菜单条目当前的勾选/单选状态（供托盘菜单生成勾选标记）。"""
    try:
        typ = menu.type(index)
        var = menu.entrycget(index, "variable")
        cur = root.getvar(var)
        if typ == "checkbutton":
            if isinstance(cur, bool):
                return cur
            return str(cur).strip().lower() not in ("", "0", "false", "no", "off")
        value = menu.entrycget(index, "value")
        try:
            return float(cur) == float(value)
        except (TypeError, ValueError):
            return str(cur) == str(value)
    except Exception:
        return False


def _tray_invoke(post, menu, index):
    """托盘点击：把 Tk 菜单条目的调用转回主线程执行（主线程调用 menu.invoke）。"""
    def _on_click(icon, item):
        post(("menu", menu, index))
    return _on_click


def build_tray_menu(pet, post, pystray=None):
    """构建托盘右键菜单：顶部保留显示/隐藏与点击穿透开关，其后包含完整右键菜单。

    直接从当前 Tk 右键菜单实时遍历生成，条目、子菜单、勾选/单选状态与
    右键菜单保持一致；实际动作由主线程执行 ``menu.invoke(index)``。
    菜单为纯数据快照（不把 Tk 调用留给托盘线程），由主线程在状态变化后重建。
    """
    if pystray is None:
        import pystray

    def items_from(menu):
        items = []
        end = menu.index("end")
        if end is None:
            return items
        for i in range(end + 1):
            typ = menu.type(i)
            if typ == "separator":
                items.append(pystray.Menu.SEPARATOR)
                continue
            if typ == "cascade":
                sub = pet.root.nametowidget(menu.entrycget(i, "menu"))
                items.append(pystray.MenuItem(
                    str(menu.entrycget(i, "label")),
                    pystray.Menu(*items_from(sub))))
                continue
            if typ not in ("command", "checkbutton", "radiobutton"):
                continue
            label = str(menu.entrycget(i, "label"))
            kwargs = {}
            if typ in ("checkbutton", "radiobutton"):
                checked = _tray_checked(menu, i, pet.root)
                kwargs["checked"] = lambda item, v=checked: v
            if typ == "radiobutton":
                kwargs["radio"] = True
            items.append(pystray.MenuItem(
                label, _tray_invoke(post, menu, i), **kwargs))
        return items

    click_checked = bool(getattr(pet, "_clickthrough_on", False))
    top = [
        pystray.MenuItem(
            pet.tr("tray_toggle"),
            lambda icon, item: post("toggle")),
        pystray.MenuItem(
            pet.tr("menu_clickthrough"),
            lambda icon, item: post("toggle_clickthrough"),
            checked=lambda item, v=click_checked: v),
        pystray.Menu.SEPARATOR,
    ] + items_from(pet.menu)
    return pystray.Menu(*top)

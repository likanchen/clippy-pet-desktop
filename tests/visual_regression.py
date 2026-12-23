# -*- coding: utf-8 -*-
"""气泡/菜单/对话框视觉回归：按 DPI 缩放渲染关键界面并与基线 PNG 比较。

用法：
  python -X utf8 tests/visual_regression.py            # 比较（CI）
  python -X utf8 tests/visual_regression.py --update   # 重新生成基线
基线存于 tests/visual_baseline/；容忍少量抗锯齿差异（>1.5% 像素明显不同才失败），
但尺寸、布局、颜色主题变化都会触发失败。
"""
import base64
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import clippy_pet as cp  # noqa: E402
import clippy_actions as ca  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

BASELINE = os.path.join(ROOT, "tests", "visual_baseline")
SCALES = (1.0, 1.25, 1.5, 2.0)


def _img(data):
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def _speech_lines():
    return cp._wrap_text(
        "记得喝口水，起来活动一下，顺便看看 6 米外 20 秒保护眼睛~",
        cp._load_logic_font(11), 220)


def _cases():
    """返回 [(name, PIL RGB image)]，覆盖 1x–2x 与三套主题。"""
    out = []
    actions = ["save", "print", "search", "mail", "trash", "processing"]
    labels = {a: "动作-" + a for a in actions}
    combos = {a: {"mods": ["Ctrl", "Shift"], "key": "p"} for a in actions}
    action_labels = {a: cp.TR["zh"][ca.ACTION_LABEL_KEYS[a]]
                     for a in cp.ACTION_HOTKEY_ACTIONS}
    action_targets = {
        "open_url": "https://github.com/likanchen/clippy-pet-desktop",
        "run_script": r"C:\Tools\backup daily.ps1",
    }
    action_hint = cp.TR["zh"]["acthot_hint"]
    action_lay = cp._action_hotkey_layout(
        cp.ACTION_HOTKEY_ACTIONS, action_labels, cp.ACTION_TARGET_ACTIONS,
        action_hint)
    sections = [
        ("提醒", [("喝水提醒", "water"), ("喝水间隔…", "water_set"),
                ("锻炼提醒", "exercise"), ("暂停提醒", "pause")]),
        ("系统", [("显示在最前", "pin"), ("点击穿透", "click"),
                ("检查更新", "update"), ("设置", "settings")]),
    ]
    for scale in SCALES:
        cp._set_ui_scale_value(scale)
        cp._bubble.set_bubble_theme("classic")
        tag = ("%g" % scale).replace(".", "p")
        # 1) 消息气泡
        out.append(("speech_%s.png" % tag, _img(cp.render_speech_png(
            300, 174, 300, 152, "喝水提醒", _speech_lines(),
            [("喝过了", "done"), ("10 分钟后", "snooze")],
            "bottom", 158))))
        # 2) 设置气泡
        out.append(("settings_%s.png" % tag, _img(cp.render_bubble_png(
            300, 174, "番茄钟设置", "工作时长（分钟）", "休息时长（分钟）",
            "确定", "取消", tail_edge="bottom", tail_pos=158))))
        # 3) 设置菜单
        rows, body_h = cp._menu_layout(sections, 300)
        out.append(("menu_%s.png" % tag, _img(cp.render_menu_png(
            300, body_h + 22, 300, body_h, "设置", sections, "关闭",
            "bottom", 158))))
        # 4) 文本输入气泡
        out.append(("input_%s.png" % tag, _img(cp.render_input_png(
            360, 172, 360, 150, "镜像前缀", "镜像地址（https://…）",
            "确定", "取消", "bottom", 180))))
        # 5) 快捷键设置气泡
        bw, bh, _rows, _e, _r, _c = cp._hotkey_layout(actions, labels)
        out.append(("hotkeys_%s.png" % tag, _img(cp.render_hotkeys_png(
            bw, bh + 22, bw, bh, "快捷键设置", actions, labels, combos,
            "", "恢复默认", "关闭", "修改", "bottom", bw // 2))))
        # 6) 动作热键设置气泡（8 动作 + 目标动作两行）
        abw, abh = action_lay["body_w"], action_lay["body_h"]
        out.append(("action_hotkeys_%s.png" % tag, _img(
            cp.render_action_hotkeys_png(
                abw, abh + 22, "动作热键设置", cp.ACTION_HOTKEY_ACTIONS,
                action_labels, cp.ACTION_TARGET_ACTIONS, action_targets,
                "", action_hint, "清空热键", "关闭", "修改", "设置目标",
                "目标：", "未设置（点「设置目标」）", "bottom", abw // 2,
                accent=cp.OTA_ACCENT))))
    # 主题变体（1.5x 消息气泡）
    cp._set_ui_scale_value(1.5)
    for theme in ("dark", "light"):
        cp._bubble.set_bubble_theme(theme)
        out.append(("speech_%s_1p5.png" % theme, _img(
            cp.render_speech_png(
                300, 174, 300, 152, "喝水提醒", _speech_lines(),
                [("喝过了", "done"), ("10 分钟后", "snooze")],
                "bottom", 158))))
    cp._bubble.set_bubble_theme("classic")
    cp._set_ui_scale_value(1.0)
    return out


def _diff_ratio(a, b):
    if a.size != b.size:
        return 1.0, "size %s != %s" % (a.size, b.size)
    diff = ImageChops.difference(a, b)
    hist = diff.convert("L").histogram()
    total = a.size[0] * a.size[1]
    bad = sum(hist[9:])          # 灰度差 >8 视为明显差异（抗锯齿抖动忽略）
    return bad / float(total), "bad=%d/%d (%.3f%%)" % (
        bad, total, 100.0 * bad / total)


def main():
    update = "--update" in sys.argv[1:]
    os.makedirs(BASELINE, exist_ok=True)
    failures = []
    cases = _cases()
    for name, im in cases:
        path = os.path.join(BASELINE, name)
        if update:
            im.save(path)
            print("saved", name, im.size)
            continue
        if not os.path.exists(path):
            failures.append("%s: baseline missing" % name)
            continue
        with Image.open(path) as base:
            ratio, msg = _diff_ratio(im.convert("RGB"), base.convert("RGB"))
        if ratio > 0.015:
            failures.append("%s: %s" % (name, msg))
            print("DIFF", name, msg)
        else:
            print("OK  ", name, im.size, msg)
    if update:
        print("VISUAL BASELINES UPDATED: %d" % len(cases))
        return
    if failures:
        print("\nVISUAL REGRESSION FAILED:")
        for f in failures:
            print(" -", f)
        raise SystemExit(1)
    print("VISUAL REGRESSION OK: %d cases" % len(cases))


if __name__ == "__main__":
    main()

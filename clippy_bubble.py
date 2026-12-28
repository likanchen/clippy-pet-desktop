# -*- coding: utf-8 -*-
"""Clippy 气泡组件：消息气泡、设置气泡菜单、输入气泡、快捷键气泡及
全部渲染函数。由 clippy_pet.py 拆出，通过依赖注入使用主模块的平台函数。
"""
import base64
import io
import logging
import os
import tkinter as tk

from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger("clippy_pet")

# 依赖注入：由 clippy_pet.py 在 import 后设置
_diag = None
_short_err = None
_virtual_screen = None
OTA_ACCENT = (37, 116, 214)
HOTKEY_ACTIONS = []
DEFAULT_HOTKEYS = {}
_h = {}

# 气泡主题：classic（经典淡黄）/ dark（深色）/ light（浅色）
BUBBLE_THEMES = {
    "classic": {
        "fill": (247, 247, 200), "border": (16, 16, 16),
        "text": (16, 16, 16), "body_text": (26, 26, 26),
        "title": (64, 64, 64), "muted": (128, 128, 128),
        "input_fill": (255, 255, 255), "input_outline": (128, 128, 128),
        "button_fill": (235, 235, 235), "button_outline": (90, 90, 90),
        "button_shine": (255, 255, 255), "button_text": (16, 16, 16),
        "tk_bg": "#F7F7C8", "tk_fg": "#111111", "error": "#B00020",
        "entry_bg": "#FFFFFF", "entry_fg": "#111111",
    },
    "dark": {
        "fill": (43, 45, 49), "border": (222, 226, 232),
        "text": (238, 240, 243), "body_text": (232, 234, 238),
        "title": (126, 200, 255), "muted": (158, 164, 172),
        "input_fill": (62, 65, 70), "input_outline": (140, 144, 150),
        "button_fill": (60, 64, 70), "button_outline": (150, 155, 162),
        "button_shine": (104, 110, 118), "button_text": (240, 242, 245),
        "tk_bg": "#2B2D31", "tk_fg": "#EEF0F3", "error": "#FF8A8A",
        "entry_bg": "#3E4146", "entry_fg": "#F2F4F7",
    },
    "light": {
        "fill": (248, 250, 252), "border": (40, 55, 75),
        "text": (24, 32, 44), "body_text": (24, 32, 44),
        "title": (24, 72, 140), "muted": (120, 134, 152),
        "input_fill": (255, 255, 255), "input_outline": (130, 145, 165),
        "button_fill": (230, 236, 244), "button_outline": (90, 110, 135),
        "button_shine": (255, 255, 255), "button_text": (24, 32, 44),
        "tk_bg": "#F8FAFC", "tk_fg": "#18202C", "error": "#B00020",
        "entry_bg": "#FFFFFF", "entry_fg": "#18202C",
    },
}
_theme_name = "classic"


def set_bubble_theme(name):
    """切换气泡主题（classic/dark/light）；返回生效名称。"""
    global _theme_name
    _theme_name = name if name in BUBBLE_THEMES else "classic"
    return _theme_name


def get_bubble_theme():
    return _theme_name


def _theme():
    return BUBBLE_THEMES.get(_theme_name, BUBBLE_THEMES["classic"])


def _hotkey_conflict(*a, **kw):
    return _h.get("conflict", lambda *a, **kw: None)(*a, **kw)

def _key_vk(key):
    return _h.get("key_vk", lambda key: 0)(key)

def _set_deps(diag, short_err, virtual_screen, accent, hotkey_actions,
              default_hotkeys, conflict, key_vk):
    global _diag, _short_err, _virtual_screen, OTA_ACCENT
    global HOTKEY_ACTIONS, DEFAULT_HOTKEYS, _h
    _diag, _short_err, _virtual_screen = diag, short_err, virtual_screen
    OTA_ACCENT = accent
    HOTKEY_ACTIONS, DEFAULT_HOTKEYS = hotkey_actions, default_hotkeys
    _h = {"conflict": conflict, "key_vk": key_vk}


def _hide_dialog(win):
    """隐藏并销毁对话框（被新气泡替换/免打扰/退出时）：
    释放 grab、通知主程序清除 bubble 引用，但不触发取消回调
    （避免关闭对话框后又弹回一级设置菜单）。"""
    try:
        win.grab_release()
    except tk.TclError:
        pass
    cb = getattr(win, "_hide_cb", None)
    if callable(cb):
        win._hide_cb = None          # 防止重复通知
        try:
            cb()
        except Exception:
            pass
    try:
        win.destroy()
    except tk.TclError:
        pass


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

        # 布局测量统一用逻辑字体（不随 DPI 放大），渲染时才按 DPI 放大一次
        f_text = _load_logic_font(11)
        f_title = _load_logic_font(11)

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
                       highlightthickness=0, bd=0, takefocus=1)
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
        # 键盘操作（不抢焦点；点击气泡聚焦后可用）：Tab/↑↓ 选择、Enter/空格执行、Esc 关闭
        self._accent = accent or (37, 116, 214)
        self._kb_sel = -1
        self._kb_box = None
        self._kb_targets = list(self._buttons) + [(self._close_rect, None)]
        self.bind("<Escape>", lambda _e: self.hide())
        for seq in ("<Tab>", "<Down>"):
            self.bind(seq, lambda _e: self._kb_move(1))
        for seq in ("<Shift-Tab>", "<Up>"):
            self.bind(seq, lambda _e: self._kb_move(-1))
        for seq in ("<Return>", "<space>"):
            self.bind(seq, lambda _e: self._kb_activate())

        self.geometry(f"+{bx}+{by}")
        if auto_hide_ms:
            self._auto_job = self.after(auto_hide_ms, self.hide)

    def _in_rect(self, px, py, r):
        x1, y1, x2, y2 = r
        return x1 <= px <= x2 and y1 <= py <= y2

    def _on_click(self, e):
        cv = getattr(self, "_cv", None)
        if cv is not None:
            try:
                cv.focus_set()
            except tk.TclError:
                pass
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

    def _kb_focus(self, index):
        if self._kb_box is not None:
            try:
                self._cv.delete(self._kb_box)
            except tk.TclError:
                pass
            self._kb_box = None
        if not (0 <= index < len(self._kb_targets)):
            return
        rect, _key = self._kb_targets[index]
        accent = self._accent
        if isinstance(accent, (tuple, list)):
            accent = "#%02x%02x%02x" % tuple(accent[:3])
        try:
            self._kb_box = self._cv.create_rectangle(
                rect[0], rect[1], rect[2], rect[3],
                outline=str(accent), width=2)
        except tk.TclError:
            self._kb_box = None

    def _kb_move(self, delta):
        if not self._kb_targets:
            return
        if self._kb_sel < 0:
            self._kb_sel = 0 if delta > 0 else len(self._kb_targets) - 1
        else:
            self._kb_sel = (self._kb_sel + delta) % len(self._kb_targets)
        self._kb_focus(self._kb_sel)

    def _kb_activate(self):
        if not self._kb_targets:
            self.hide()
            return
        if self._kb_sel < 0:
            self._kb_sel = 0
        _rect, key = self._kb_targets[self._kb_sel]
        self.hide()
        if key is not None and callable(self.on_action):
            self.on_action(key)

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
    """按词/字符贪心换行；没有空格的中文长句与超长英文单词按字符硬折行。"""
    def _hard_wrap(line):
        parts, cur = [], ""
        for ch in line:
            trial = cur + ch
            if font.getlength(trial) <= max_px or not cur:
                cur = trial
            else:
                parts.append(cur)
                cur = ch
        if cur or not parts:
            parts.append(cur)
        return parts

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
    return [part for line in lines for part in _hard_wrap(line)]


_FONT_CACHE = {}        # 渲染字体缓存（字号已乘 UI_SCALE）
_LOGIC_FONT_CACHE = {}  # 逻辑字体缓存（不随 DPI，仅供排版测量）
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
    """原生 Tk 菜单字体：Tk 在点→像素换算时已按系统 DPI 自动缩放，
    这里不能再乘 UI_SCALE，否则高 DPI 下双重放大导致菜单过大。"""
    px = max(9, size)
    return ("Microsoft YaHei UI", px, "bold") if bold else (
        "Microsoft YaHei UI", px)

def _font_at_px(px, cache):
    """按像素字号加载系统中文/英文字体（带缓存），失败回退默认字体。"""
    if px in cache:
        return cache[px]
    for path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
                 "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc"):
        if os.path.exists(path):
            try:
                font = ImageFont.truetype(path, px)
                cache[px] = font
                return font
            except OSError:
                continue
    cache[px] = ImageFont.load_default()
    return cache[px]


def _load_font(size):
    """渲染用字体：字号按 UI_SCALE 放大（Pillow 绘制用）。"""
    return _font_at_px(max(8, int(round(size * UI_SCALE))), _FONT_CACHE)


def _load_logic_font(size):
    """排版测量用字体：不乘 UI_SCALE，返回逻辑字号。
    布局尺寸统一用逻辑单位计算，渲染时由 _ScaledDraw 与 _load_font 放大一次，
    避免「测量已放大、坐标又放大」导致文字/按钮错位。"""
    return _font_at_px(max(8, int(round(size))), _LOGIC_FONT_CACHE)


def _draw_button(d, x1, y1, x2, y2, text, font):
    """Pillow 绘制 Windows 风格按钮（浅灰底 + 顶部高光 + 黑字）。"""
    tpal = _theme()
    d.rounded_rectangle([x1, y1, x2, y2], radius=5,
                        fill=tpal["button_fill"],
                        outline=tpal["button_outline"],
                        width=1)
    d.line([(x1 + 3, y1 + 1), (x2 - 3, y1 + 1)],
           fill=tpal["button_shine"])
    # 字体是已缩放的物理字号，bbox 也是物理像素；_ScaledDraw 会再乘 s，
    # 因此这里把 bbox 换算回逻辑单位，文字才能真正居中于按钮。
    s = getattr(d, "s", 1.0) or 1.0
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = (bbox[2] - bbox[0]) / s, (bbox[3] - bbox[1]) / s
    d.text(((x1 + x2) / 2 - tw / 2 - bbox[0] / s,
            (y1 + y2) / 2 - th / 2 - bbox[1] / s),
           text, font=font, fill=tpal["button_text"])


def render_bubble_png(w, h, title, work_label, break_label,
                      ok_text, cancel_text, tail_edge="bottom",
                      tail_pos=158, single=False, body_w=300, body_h=152):
    """整张渲染原版 Clippy 风格气泡：淡黄底圆角矩形 + 黑边 + 三角尾巴。
    尾巴可朝下/上/左/右（tail_edge），tail_pos 为尾巴在对边上正对
    Clippy 中心的坐标。圆角外填充 MAGENTA 色键（窗口透明），
    单图层不透明 PNG——无 alpha 混色、无图层错位、无控件溢出。"""
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(13)
    f_body = _load_font(11)
    f_btn = _load_font(11)

    ox = TAIL_LEN if tail_edge == "left" else 0
    oy = TAIL_LEN if tail_edge == "top" else 0
    tp = tail_pos
    bx0, by0 = BODY_X0, BODY_Y0
    bx1, by1 = body_w - 4, body_h - 4
    dx = (body_w - 300) / 2.0          # 居中/右侧元素随 body 宽度平移
    dy = body_h - 152                  # 底部按钮随 body 高度平移

    # 气泡主体：淡黄底圆角矩形 + 黑边框（随尾巴方向平移）
    d.rounded_rectangle([bx0 + ox, by0 + oy, bx1 + ox, by1 + oy],
                        radius=16, fill=CREAM, outline=BLACK, width=2)
    # 三角尾巴（淡黄填充 + 两条斜边黑线，正对 Clippy 中心）
    if tail_edge == "bottom":
        tri = [(tp - 13, by1 + oy), (tp + 13, by1 + oy),
               (tp, by1 + oy + TAIL_LEN)]
    elif tail_edge == "top":
        tri = [(tp - 13, by0 + oy), (tp + 13, by0 + oy),
               (tp, by0 + oy - TAIL_LEN)]
    elif tail_edge == "left":
        tri = [(bx0 + ox, tp - 13), (bx0 + ox, tp + 13),
               (bx0 + ox - TAIL_LEN, tp)]
    else:  # right
        tri = [(bx1 + ox, tp - 13), (bx1 + ox, tp + 13),
               (bx1 + ox + TAIL_LEN, tp)]
    d.polygon(tri, fill=CREAM)
    # 盖掉圆角矩形底边黑线在三角根部的残留（原版无此横线）
    d.line([tri[0], tri[1]], fill=CREAM, width=3)
    d.line([tri[0], tri[2]], fill=BLACK, width=2)
    d.line([tri[1], tri[2]], fill=BLACK, width=2)

    # 标题 / 标签（随 body 平移）
    d.text((150 + dx + ox, 26 + oy), title, font=f_title, fill=BLACK, anchor="mm")
    d.text((28 + ox, 59 + oy), work_label, font=f_body, fill=BLACK, anchor="lm")
    if not single:
        d.text((28 + ox, 93 + oy), break_label, font=f_body,
               fill=BLACK, anchor="lm")
    # 输入框白底（无边框 Entry 将叠放其上）
    d.rectangle([168 + dx + ox, 46 + oy, 242 + dx + ox, 72 + oy],
                fill=_theme()["input_fill"], outline=_theme()["input_outline"])
    if not single:
        d.rectangle([168 + dx + ox, 80 + oy, 242 + dx + ox, 106 + oy],
                    fill=_theme()["input_fill"], outline=_theme()["input_outline"])
    # 按钮
    _draw_button(d, 72 + dx + ox, 112 + dy + oy,
                 138 + dx + ox, 140 + dy + oy, ok_text, f_btn)
    _draw_button(d, 162 + dx + ox, 112 + dy + oy,
                 228 + dx + ox, 140 + dy + oy, cancel_text, f_btn)

    # 形状外强制填充色键（与绘制用同一圆角矩形/三角形几何）
    _punch_transparent(img, [bx0 + ox, by0 + oy, bx1 + ox, by1 + oy], tri,
                       scale=UI_SCALE)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def render_speech_png(w, h, body_w, body_h, title, lines, buttons,
                      tail_edge, tail_pos, accent=None):
    """整张渲染 Clippy 风格消息气泡：淡黄底圆角矩形 + 黑边 + 三角尾巴
    + 标题/关闭 ✕/多行正文/按钮。圆角外填充 MAGENTA 色键（窗口透明），
    单图层不透明 PNG。w/h 为窗口尺寸（含尾巴）。"""
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(11)
    f_text = _load_font(11)
    f_btn = _load_font(11)
    f_title_m = _load_logic_font(11)
    f_text_m = _load_logic_font(11)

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
           fill=accent if accent else _theme()["title"])
    if accent:
        _tw = f_title_m.getlength(title)
        d.line([(18 + ox, 31 + oy), (18 + ox + _tw, 31 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 22 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=_theme()["muted"], width=1)
    # 正文（多行）
    y = 34 + oy
    line_h = max(16, f_text_m.getbbox("中")[3] + 5)
    for ln in lines:
        d.text((18 + ox, y), ln, font=f_text, fill=_theme()["body_text"])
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
    （bottom 表示气泡在宠物上方），ox/oy 为尾巴占位偏移。
    body_w/body_h/w2/h2/tail_pos 为逻辑单位（渲染时乘 UI_SCALE），而宠物与
    屏幕坐标是物理像素；方位判定与夹紧必须用物理尺寸，否则高 DPI 下窗口
    比规划的大，会压住宠物或越界。"""
    if vx is None:
        vx, vy, sw, sh = _virtual_screen()
    s = UI_SCALE
    tail_px = int(round(TAIL_LEN * s))
    bw_px = int(round(body_w * s))
    bh_px = int(round(body_h * s))
    side, bx, by = _pick_side(
        cx, cy, cw, ch, sw, sh,
        bw_px + tail_px, bh_px + tail_px, vx, vy)
    if side == "top":
        edge, ox, oy, w2, h2 = "bottom", 0, 0, body_w, body_h + TAIL_LEN
        win_w, win_h = bw_px, bh_px + tail_px
    elif side == "bottom":
        edge, ox, oy, w2, h2 = "top", 0, TAIL_LEN, body_w, body_h + TAIL_LEN
        win_w, win_h = bw_px, bh_px + tail_px
    elif side == "left":
        edge, ox, oy, w2, h2 = "right", 0, 0, body_w + TAIL_LEN, body_h
        win_w, win_h = bw_px + tail_px, bh_px
    else:
        edge, ox, oy, w2, h2 = "left", TAIL_LEN, 0, body_w + TAIL_LEN, body_h
        win_w, win_h = bw_px + tail_px, bh_px
    bx = max(vx + 4, min(bx, vx + sw - win_w - 4))
    by = max(vy + 4, min(by, vy + sh - win_h - 4))
    if edge in ("bottom", "top"):
        tp = (cx + cw // 2 - bx) / s
        tp = max(30, min(tp, w2 - 30))
    else:
        tp = (cy + ch // 2 - by) / s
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
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(12)
    f_head = _load_font(10)
    f_item = _load_font(11)
    f_btn = _load_font(11)
    f_title_m = _load_logic_font(12)
    s = getattr(d, "s", 1.0) or 1.0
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
    title_color = accent if accent else _theme()["title"]
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=title_color)
    if accent:
        tw = f_title_m.getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 22 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=_theme()["muted"], width=1)
    rows, _ = _menu_layout(sections, body_w)
    for kind, text, _key, y in rows:
        if kind == "header":
            d.text((18 + ox, y + oy), text, font=f_head, fill=_theme()["muted"])
        elif kind == "item":
            x1, x2 = 14 + ox, body_w - 14 + ox
            y1, y2 = y + oy, y + oy + 24
            _th = _theme()
            d.rounded_rectangle([x1, y1, x2, y2], radius=6,
                                fill=_th["button_fill"],
                                outline=_th["button_outline"], width=1)
            d.line([(x1 + 3, y1 + 1), (x2 - 3, y1 + 1)],
                   fill=_th["button_shine"])
            bb = d.textbbox((0, 0), text, font=f_item)
            # bbox 为物理像素，换算回逻辑坐标后再交给 _ScaledDraw 缩放
            th = (bb[3] - bb[1]) / s
            d.text((x1 + 10, (y1 + y2) / 2 - th / 2 - bb[1] / s), text,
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
        f_text = _load_logic_font(11)   # 逻辑字体测量，避免高 DPI 下宽度重复放大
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
        # 键盘可访问性：Tab/↑↓ 选择条目，Enter/空格执行，Esc 关闭
        self._accent = accent or (37, 116, 214)
        self._kb_sel = -1
        self._kb_box = None
        self._kb_targets = [
            (rect, key) for rect, key in self._hits
        ] + [(self._close_rect, None)]
        for seq in ("<Escape>",):
            self.bind(seq, lambda _e: self.hide())
        for seq in ("<Tab>", "<Down>"):
            self.bind(seq, lambda _e: self._kb_move(1))
        for seq in ("<Shift-Tab>", "<Up>"):
            self.bind(seq, lambda _e: self._kb_move(-1))
        for seq in ("<Return>", "<space>"):
            self.bind(seq, lambda _e: self._kb_activate())
        try:
            cv.focus_set()
        except tk.TclError:
            pass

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

    def _kb_focus(self, index):
        """在画布上高亮当前键盘选中项。"""
        if self._kb_box is not None:
            try:
                self._cv.delete(self._kb_box)
            except tk.TclError:
                pass
            self._kb_box = None
        if not (0 <= index < len(self._kb_targets)):
            return
        rect, _key = self._kb_targets[index]
        accent = self._accent
        if isinstance(accent, (tuple, list)):
            color = "#%02x%02x%02x" % tuple(accent[:3])
        else:
            color = str(accent)
        try:
            self._kb_box = self._cv.create_rectangle(
                rect[0], rect[1], rect[2], rect[3], outline=color, width=2)
        except tk.TclError:
            self._kb_box = None

    def _kb_move(self, delta):
        if not self._kb_targets:
            return
        if self._kb_sel < 0:
            self._kb_sel = 0 if delta > 0 else len(self._kb_targets) - 1
        else:
            self._kb_sel = (self._kb_sel + delta) % len(self._kb_targets)
        self._kb_focus(self._kb_sel)

    def _kb_activate(self):
        if not self._kb_targets:
            self.hide()
            return
        if self._kb_sel < 0:
            self._kb_sel = 0
        index = self._kb_sel
        _rect, key = self._kb_targets[index]
        self.hide()
        if key is not None and callable(self.on_action):
            self.on_action(key)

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
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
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
    title_color = accent if accent else _theme()["title"]
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=title_color)
    if accent:
        tw = _load_logic_font(12).getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 28 + ox
    cy0 = 15 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.text((20 + ox, 45 + oy), label, font=f_body, fill=_theme()["body_text"])
    d.rectangle([20 + ox, 64 + oy, body_w - 20 + ox, 92 + oy],
                fill=_theme()["input_fill"], outline=_theme()["input_outline"])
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
                       bg=_theme()["entry_bg"],
                       highlightthickness=0, fg=_theme()["entry_fg"],
                       insertbackground=_theme()["entry_fg"],
                       font=("Microsoft YaHei UI", 10))
        cv.create_window(int((22 + ox) * UI_SCALE),
                         int((66 + oy) * UI_SCALE), anchor="nw",
                         width=int((body_w - 44) * UI_SCALE),
                         height=int(round(24 * UI_SCALE)), window=ent)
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
        self.bind("<Escape>", lambda _e: self._cancel())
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

    def hide(self):
        _hide_dialog(self)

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
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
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
    color = accent if accent else _theme()["title"]
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=color)
    if accent:
        tw = _load_logic_font(12).getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 28 + ox
    cy0 = 14 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=_theme()["muted"], width=1)
    _bw, _bh, rows, edits, reset, close = _hotkey_layout(actions, labels)
    for (action, y), rect in zip(rows, edits, strict=False):
        d.text((18 + ox, y + oy), labels.get(action, action),
               font=f_body, fill=BLACK)
        _draw_button(d, rect[0] + ox, rect[1] + oy,
                     rect[2] + ox, rect[3] + oy, edit_text, f_btn)
    if status:
        d.text((18 + ox, HOTKEY_STATUS_Y + oy), status,
               font=f_body, fill=_theme()["error"])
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
            lbl = tk.Label(self, text="", bg=_theme()["tk_bg"], fg=_theme()["tk_fg"],
                           bd=0, padx=0, pady=0, highlightthickness=0,
                           anchor="w",
                           font=("Consolas", 10))
            cv.create_window(int((150 + ox) * UI_SCALE),
                             int((y + oy) * UI_SCALE), anchor="nw",
                             width=int(round(132 * UI_SCALE)), window=lbl)
            self._combo_labels[action] = lbl
        self._status = tk.StringVar(value="")
        st = tk.Label(self, textvariable=self._status,
                      bg=_theme()["tk_bg"], fg=_theme()["error"],
                      bd=0, padx=0, pady=0,
                      highlightthickness=0, anchor="w")
        cv.create_window(int((18 + ox) * UI_SCALE),
                         int((HOTKEY_STATUS_Y + oy) * UI_SCALE),
                         anchor="nw",
                         width=int(round((body_w - 36) * UI_SCALE)),
                         window=st)
        shift = lambda r: (r[0] + ox, r[1] + oy, r[2] + ox, r[3] + oy)
        self._hits = [(tuple(int(v * UI_SCALE) for v in shift(r)),
                       "edit:" + a)
                      for (a, _y), r in zip(rows, edits, strict=False)]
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
        if not _key_vk(key):
            return "break"
        action = self._capturing
        self._capturing = None
        accepted = self._on_change(action, mods, key)
        if accepted is not False:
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

    def hide(self):
        self._capturing = None
        _hide_dialog(self)

    def _close(self):
        try:
            self.destroy()
        finally:
            if callable(getattr(self, "_hide_cb", None)):
                self._hide_cb()
            self._on_close()


# ---------------- 动作热键设置气泡（独立布局：8 动作 + 目标动作目标编辑） ----------------
ACTION_HOTKEY_BODY_W = 480
ACTION_HOTKEY_LABEL_X = 20
ACTION_HOTKEY_COMBO_X = 198
ACTION_HOTKEY_COMBO_W = 140
ACTION_HOTKEY_EDIT_X = (348, 402)
ACTION_HOTKEY_TARGET_X = (408, 464)


def _truncate_to_width(text, font, max_px):
    """按像素宽度截断文本并追加省略号（超宽时）。"""
    text = str(text)
    if font.getlength(text) <= max_px:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.getlength(text[:mid] + ell) <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ell


def _action_hotkey_layout(actions, labels, target_actions, hint):
    """动作热键设置气泡布局：目标动作占两行（热键行 + 当前目标行），
    底部依次为状态行、说明提示、清空热键/关闭按钮。"""
    target_set = set(target_actions or ())
    f_small = _load_logic_font(9)
    rows, edits, target_rects = [], [], {}
    y = 48
    for action in actions:
        is_target = action in target_set
        row = {"action": action,
               "label": str((labels or {}).get(action, action)),
               "y": y, "target": is_target}
        edits.append((ACTION_HOTKEY_EDIT_X[0], y - 3,
                      ACTION_HOTKEY_EDIT_X[1], y + 21))
        if is_target:
            target_rects[action] = (
                ACTION_HOTKEY_TARGET_X[0], y - 3,
                ACTION_HOTKEY_TARGET_X[1], y + 21)
            row["target_y"] = y + 25
            y += 44
        else:
            y += 28
        rows.append(row)
    status_y = y + 4
    hint_lines = []
    for para in str(hint or "").split("\n"):
        for line in _wrap_text(para, f_small, ACTION_HOTKEY_BODY_W - 40):
            if line:
                hint_lines.append(line)
    hint_y = status_y + 22
    hint_h = len(hint_lines) * 15
    btn_y = hint_y + hint_h + 10
    clear_rect = (132, btn_y, 252, btn_y + 24)
    close_rect = (268, btn_y, 348, btn_y + 24)
    return {
        "body_w": ACTION_HOTKEY_BODY_W,
        "body_h": btn_y + 24 + 14,
        "rows": rows, "edits": edits, "target_rects": target_rects,
        "clear": clear_rect, "close": close_rect,
        "status_y": status_y, "hint_lines": hint_lines,
        "hint_y": hint_y, "btn_y": btn_y,
    }


def render_action_hotkeys_png(w, h, title, actions, labels, target_actions,
                              targets, status, hint, clear_text, close_text,
                              edit_text, target_text, target_prefix,
                              target_unset, tail_edge, tail_pos, accent=None):
    """渲染动作热键设置气泡（整张不透明 PNG + 色键透明），布局见
    _action_hotkey_layout：基础动作单行，目标动作多一行当前目标。"""
    lay = _action_hotkey_layout(actions, labels, target_actions, hint)
    body_w, body_h = lay["body_w"], lay["body_h"]
    CREAM = _theme()["fill"]
    BLACK = _theme()["text"]
    img = Image.new("RGB", (int(round(w * UI_SCALE)),
                            int(round(h * UI_SCALE))), MAGENTA)
    d = _ScaledDraw(img)
    f_title = _load_font(12)
    f_body = _load_font(11)
    f_small = _load_font(9)
    f_status = _load_font(10)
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
    color = accent if accent else _theme()["title"]
    d.text((18 + ox, 13 + oy), title, font=f_title, fill=color)
    if accent:
        tw = _load_logic_font(12).getlength(title)
        d.line([(18 + ox, 30 + oy), (18 + ox + tw, 30 + oy)],
               fill=accent, width=2)
    cx0 = body_w - 28 + ox
    cy0 = 14 + oy
    d.line([(cx0, cy0), (cx0 + 10, cy0 + 10)], fill=_theme()["muted"], width=1)
    d.line([(cx0 + 10, cy0), (cx0, cy0 + 10)], fill=_theme()["muted"], width=1)

    max_label_w = (ACTION_HOTKEY_COMBO_X - 12 - ACTION_HOTKEY_LABEL_X) \
        * UI_SCALE
    for row, rect in zip(lay["rows"], lay["edits"], strict=False):
        action, y = row["action"], row["y"]
        label = _truncate_to_width(row["label"], f_body, max_label_w)
        d.text((ACTION_HOTKEY_LABEL_X + ox, y + oy), label,
               font=f_body, fill=BLACK)
        _draw_button(d, rect[0] + ox, rect[1] + oy,
                     rect[2] + ox, rect[3] + oy, edit_text, f_btn)
        if row["target"]:
            trect = lay["target_rects"][action]
            _draw_button(d, trect[0] + ox, trect[1] + oy,
                         trect[2] + ox, trect[3] + oy, target_text, f_btn)
            tgt = str((targets or {}).get(action, "") or "").strip()
            line = target_prefix + (tgt if tgt else target_unset)
            line = _truncate_to_width(line, f_small, (body_w - 40) * UI_SCALE)
            d.text((ACTION_HOTKEY_LABEL_X + ox, (y + 25) + oy), line,
                   font=f_small,
                   fill=_theme()["body_text"] if tgt else _theme()["error"])
    if status:
        d.text((ACTION_HOTKEY_LABEL_X + ox, lay["status_y"] + oy),
               _truncate_to_width(status, f_status,
                                  (body_w - 40) * UI_SCALE),
               font=f_status, fill=_theme()["error"])
    for i, line in enumerate(lay["hint_lines"]):
        d.text((ACTION_HOTKEY_LABEL_X + ox, lay["hint_y"] + i * 15 + oy),
               line, font=f_small, fill=_theme()["muted"])
    clear, close = lay["clear"], lay["close"]
    _draw_button(d, clear[0] + ox, clear[1] + oy,
                 clear[2] + ox, clear[3] + oy, clear_text, f_btn)
    _draw_button(d, close[0] + ox, close[1] + oy,
                 close[2] + ox, close[3] + oy, close_text, f_btn)
    _punch_transparent(img, [4 + ox, 4 + oy, body_w - 4 + ox, body_h - 4 + oy],
                       tri, scale=UI_SCALE)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class BubbleActionHotkeys(tk.Toplevel):
    """动作热键设置气泡：显示 8 个动作、热键、目标动作当前目标与目标/清空按钮。"""
    BG = "#FF00FF"

    def __init__(self, master, title, actions, labels, combos, targets,
                 target_actions, clippy_pos, texts, on_change, on_close,
                 on_target=None, on_clear=None, hide_cb=None):
        super().__init__(master)
        self._title = title
        self._actions = list(actions)
        self._labels = dict(labels or {})
        self._combos = combos
        self._targets = dict(targets or {})
        self._target_actions = tuple(target_actions or ())
        self._texts = dict(texts or {})
        self._on_change = on_change
        self._on_close = on_close
        self._on_target = on_target
        self._on_clear = on_clear
        self._hide_cb = hide_cb
        self._capturing = None
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-transparentcolor", "magenta")
        except tk.TclError:
            pass
        self.configure(bg=self.BG)
        lay = _action_hotkey_layout(
            self._actions, self._labels, self._target_actions,
            self._texts.get("hint", ""))
        self._lay = lay
        body_w, body_h = lay["body_w"], lay["body_h"]
        cx, cy = clippy_pos
        vx, vy, sw, sh = _virtual_screen()
        cw = master.winfo_width() or 248
        ch = master.winfo_height() or 186
        bx, by, W, H, edge, tp, ox, oy = plan_tail_bubble(
            cx, cy, cw, ch, body_w, body_h, vx, vy, sw, sh)
        self._ox, self._oy = ox, oy
        self._frame = (W, H, edge, tp, ox, oy)
        self._photo = tk.PhotoImage(master=self, data=self._render(""))
        cv = tk.Canvas(self, width=int(round(W * UI_SCALE)),
                       height=int(round(H * UI_SCALE)), bg=self.BG,
                       highlightthickness=0, bd=0)
        cv.pack()
        self._cv = cv
        self._img = cv.create_image(int(round(W * UI_SCALE)) // 2,
                                    int(round(H * UI_SCALE)) // 2,
                                    image=self._photo)
        self._combo_labels = {}
        for row in lay["rows"]:
            lbl = tk.Label(self, text="", bg=_theme()["tk_bg"],
                           fg=_theme()["tk_fg"], bd=0, padx=0, pady=0,
                           highlightthickness=0, anchor="w",
                           font=("Consolas", 10))
            cv.create_window(
                int((ACTION_HOTKEY_COMBO_X + ox) * UI_SCALE),
                int((row["y"] + oy) * UI_SCALE), anchor="nw",
                width=int(round(ACTION_HOTKEY_COMBO_W * UI_SCALE)),
                window=lbl)
            self._combo_labels[row["action"]] = lbl
        self._status = tk.StringVar(value="")
        self._status_label = tk.Label(
            self, textvariable=self._status, bg=_theme()["tk_bg"],
            fg=_theme()["error"], bd=0, padx=0, pady=0,
            highlightthickness=0, anchor="w")
        cv.create_window(
            int((ACTION_HOTKEY_LABEL_X + ox) * UI_SCALE),
            int((lay["status_y"] + oy) * UI_SCALE), anchor="nw",
            width=int(round((body_w - 40) * UI_SCALE)),
            window=self._status_label)
        shift = lambda r: (r[0] + ox, r[1] + oy, r[2] + ox, r[3] + oy)
        self._hits = []
        for row, rect in zip(lay["rows"], lay["edits"], strict=False):
            self._hits.append((tuple(int(v * UI_SCALE) for v in shift(rect)),
                               "edit:" + row["action"]))
        for action, rect in lay["target_rects"].items():
            self._hits.append((tuple(int(v * UI_SCALE) for v in shift(rect)),
                               "target:" + action))
        self._hits += [
            (tuple(int(v * UI_SCALE) for v in shift(lay["clear"])), "clear"),
            (tuple(int(v * UI_SCALE) for v in shift(lay["close"])), "close"),
        ]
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
        W, H, edge, tp, _ox, _oy = self._frame
        return render_action_hotkeys_png(
            W, H, self._title, self._actions, self._labels,
            self._target_actions, self._targets, status,
            self._texts.get("hint", ""), self._texts.get("clear", "Clear"),
            self._texts.get("close", "Close"),
            self._texts.get("edit", "Edit"),
            self._texts.get("target_btn", "Target"),
            self._texts.get("target_prefix", "Target: "),
            self._texts.get("target_unset", "not set"),
            edge, tp, accent=OTA_ACCENT)

    def _refresh(self):
        muted = "#%02x%02x%02x" % _theme()["muted"]
        for action, lbl in self._combo_labels.items():
            combo = self._combos.get(action) or {}
            if combo.get("key"):
                txt = "+".join(list(combo.get("mods", []))
                               + [str(combo.get("key", ""))])
                lbl.configure(text=txt, fg=_theme()["tk_fg"])
            else:
                lbl.configure(text=self._texts.get("unset", "Not set"),
                              fg=muted)
        self._status.set("")
        self._photo.configure(data=self._render(""))

    def _set_status(self, text, error=True):
        self._status.set(text)
        self._status_label.configure(
            fg=_theme()["error"] if error else _theme()["tk_fg"])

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
        if not _key_vk(key):
            return "break"
        action = self._capturing
        self._capturing = None
        accepted = self._on_change(action, mods, key)
        if accepted is not False:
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
                elif key.startswith("target:"):
                    action = key[7:]
                    if callable(self._on_target):
                        self._on_target(action)
                elif key == "clear":
                    if callable(self._on_clear):
                        self._on_clear()
                    self._refresh()
                    self._set_status(self._texts.get("cleared", ""),
                                     error=False)
                elif key == "close":
                    self._close()
                return
        if self._in(e.x, e.y, self._close_rect):
            self._close()

    def _on_motion(self, e):
        over = any(self._in(e.x, e.y, r) for r, _k in self._hits) or \
            self._in(e.x, e.y, self._close_rect)
        self._cv.config(cursor="hand2" if over else "")

    def hide(self):
        self._capturing = None
        _hide_dialog(self)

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
            cx, cy, cw, ch, 300, 152, vx, vy, sw, sh)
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
                         bd=0, relief="flat", bg=_theme()["entry_bg"],
                         fg=_theme()["entry_fg"],
                         insertbackground=_theme()["entry_fg"],
                         highlightthickness=0,
                         font=("Microsoft YaHei UI", 10))
            self._widgets.append(e)
            cv.create_window(int((205 + ox) * UI_SCALE),
                             int(y * UI_SCALE),
                             width=int(round(56 * UI_SCALE)),
                             height=int(round(24 * UI_SCALE)), window=e)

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

    def hide(self):
        _hide_dialog(self)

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

# -*- coding: utf-8 -*-
"""
二维码工具箱 —— 生成与识别二维码（Windows 桌面小工具）

功能：
  * 生成：输入任意文字，选择模块形状（标准方块 / 圆点 / 圆角 / 菱形 / 六边形 /
    星形 / 十字 / 竖条 / 横条 / 叶形）、定位点样式、配色与渐变、中心 Logo、
    输出尺寸，实时预览，保存为 PNG/JPG/WEBP
  * 识别：读取本地图片、屏幕框选截图、剪贴板图片，输出二维码内容

依赖：Pillow（必需）、pyzbar（识别）、opencv-python（增强识别）。
二维码编码与渲染由本目录的 qr_core.py / qr_render.py 完成，不依赖任何联网库。
"""

from __future__ import annotations

import io
import os
import sys

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageGrab, ImageTk

# 保证从任意工作目录启动都能找到同目录下的 qrcodelib 包
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from qrcodelib import qr_core, qr_render  # noqa: E402

try:  # 识别功能依赖 pyzbar（内部含 zbar 动态库）
    from pyzbar.pyzbar import decode as _zbar_decode
    HAS_ZBAR = True
except Exception:  # noqa: BLE001
    _zbar_decode = None
    HAS_ZBAR = False

try:
    import cv2
    import numpy as np
    HAS_CV2 = True
except Exception:  # noqa: BLE001
    cv2 = None
    np = None
    HAS_CV2 = False


APP_TITLE = "二维码工具箱 · 生成 / 识别"
DEFAULT_TEXT = "https://example.com\n点这里换成你自己的内容"

# 内容模板：(名称, 说明, 模板文本)
TEMPLATES = [
    ("纯文本", "任意文字", "你好，这是一个二维码"),
    ("网址", "http / https 链接", "https://example.com"),
    ("电话", "拨号", "tel:13800138000"),
    ("短信", "SMSTO:号码:内容", "SMSTO:13800138000:你好"),
    ("邮件", "mailto:地址?subject=主题", "mailto:someone@example.com?subject=你好"),
    ("WiFi", "扫码直接连网", "WIFI:T:WPA;S:网络名称;P:密码;;"),
    ("名片", "vCard 联系人", "BEGIN:VCARD\nVERSION:3.0\nFN:张三\nORG:某某公司\n"
                            "TEL:13800138000\nEMAIL:zhangsan@example.com\nEND:VCARD"),
    ("位置", "geo:纬度,经度", "geo:31.2304,121.4737"),
]

EC_CHOICES = [
    ("L · 低（约 7%）", "L"),
    ("M · 中（约 15%）", "M"),
    ("Q · 较高（约 25%）", "Q"),
    ("H · 最高（约 30%）", "H"),
]

SIZE_PRESETS = [256, 320, 480, 512, 768, 1024, 1536, 2048]


class ScrollableFrame(ttk.Frame):
    """带纵向滚动条的容器，窗口变小时内容仍可访问。"""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.inner = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor=tk.NW)
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        if self.canvas.winfo_height() < self.inner.winfo_reqheight():
            self.canvas.yview_scroll(int(-event.delta / 120), "units")


# ---------------------------------------------------------------------------
# 屏幕框选
# ---------------------------------------------------------------------------

class CaptureWindow:
    """全屏截图 + 鼠标框选，返回裁剪后的图片。"""

    def __init__(self, parent: tk.Misc, callback):
        self.callback = callback
        self.start_x = 0
        self.start_y = 0
        self.current_rect = None
        self.closed = False

        try:
            self.screen_img = ImageGrab.grab()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"无法截取屏幕：{exc}") from exc
        self.width, self.height = self.screen_img.size

        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.width}x{self.height}+0+0")
        self.win.configure(cursor="cross")

        self.canvas = tk.Canvas(self.win, width=self.width, height=self.height,
                                highlightthickness=0, bg="black")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.tk_img = ImageTk.PhotoImage(self.screen_img)
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.tk_img)

        self.canvas.create_rectangle(0, 0, self.width, 52, fill="#1f2937", outline="")
        self.canvas.create_text(
            self.width // 2, 26,
            text="拖动鼠标框选二维码区域 · 按 Esc 取消",
            fill="#f9fafb", font=("Microsoft YaHei UI", 12, "bold"))

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.win.bind("<Escape>", lambda e: self.cancel())
        self.win.focus_force()

    def on_press(self, event):
        self.start_x, self.start_y = event.x, event.y
        if self.current_rect:
            self.canvas.delete(self.current_rect)
            self.current_rect = None

    def on_drag(self, event):
        if self.current_rect:
            self.canvas.delete(self.current_rect)
        self.current_rect = self.canvas.create_rectangle(
            self.start_x, self.start_y, event.x, event.y,
            outline="#22c55e", width=2, dash=(4, 3))
        self.canvas.create_rectangle(self.start_x, self.start_y, event.x, event.y,
                                     outline="#ffffff", width=1)

    def on_release(self, event):
        x1, x2 = sorted([self.start_x, event.x])
        y1, y2 = sorted([self.start_y, event.y])
        if x2 - x1 > 8 and y2 - y1 > 8:
            cropped = self.screen_img.crop((x1, y1, x2, y2))
            self._close(cropped)
        else:
            messagebox.showwarning("提示", "选区太小，请重新框选", parent=self.win)

    def cancel(self):
        self._close(None)

    def _close(self, image):
        if self.closed:
            return
        self.closed = True
        self.win.destroy()
        self.callback(image)


# ---------------------------------------------------------------------------
# 主程序
# ---------------------------------------------------------------------------

class QRCodeStudio:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1120x820")
        self.root.minsize(960, 620)

        self.logo_image: Image.Image | None = None
        self.logo_name = ""
        self.preview_image: Image.Image | None = None
        self.tk_preview = None
        self._update_job = None
        self._last_code = None
        self._last_options: dict | None = None
        self._last_text = ""
        self.reader_image: Image.Image | None = None

        self._init_style()
        self._init_vars()
        self._build_ui()
        self._bind_events()
        self._apply_template(0)
        self.root.after(120, self.refresh_preview)

        if not HAS_ZBAR:
            self.set_status("未检测到 pyzbar，识别功能不可用；生成功能不受影响。", warn=True)

    # -- 主题与变量 --------------------------------------------------------

    def _init_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        base_font = ("Microsoft YaHei UI", 9)
        self.root.option_add("*Font", base_font)
        style.configure("Card.TLabelframe", padding=10)
        style.configure("Card.TLabelframe.Label", font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("Hint.TLabel", foreground="#6b7280")
        style.configure("Warn.TLabel", foreground="#b45309")
        style.configure("Ok.TLabel", foreground="#047857")
        style.configure("Primary.TButton", font=("Microsoft YaHei UI", 9, "bold"))

    def _init_vars(self):
        self.style_var = tk.StringVar(value="标准方块")
        self.eye_var = tk.StringVar(value="方形")
        self.gradient_var = tk.StringVar(value="无")
        self.fg_var = tk.StringVar(value="#111827")
        self.bg_var = tk.StringVar(value="#FFFFFF")
        self.fg2_var = tk.StringVar(value="#2563EB")
        self.quiet_var = tk.IntVar(value=4)
        self.size_var = tk.StringVar(value="768")
        self.ratio_var = tk.DoubleVar(value=0.9)
        self.ratio_enabled = tk.BooleanVar(value=False)
        self.transparent_var = tk.BooleanVar(value=False)
        self.boost_var = tk.BooleanVar(value=False)
        self.eci_var = tk.BooleanVar(value=True)
        self.logo_ratio_var = tk.DoubleVar(value=0.2)
        self.status_var = tk.StringVar(value="准备就绪")
        self.info_var = tk.StringVar(value="")
        self.counter_var = tk.StringVar(value="0 字符")

    # -- 界面搭建 ----------------------------------------------------------

    def _build_ui(self):
        self._build_menu()

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 0))

        self.gen_tab = ttk.Frame(self.notebook, padding=(4, 8))
        self.read_tab = ttk.Frame(self.notebook, padding=(4, 8))
        self.notebook.add(self.gen_tab, text="   生成二维码   ")
        self.notebook.add(self.read_tab, text="   识别二维码   ")

        self._build_generate_tab()
        self._build_read_tab()

        bar = ttk.Frame(self.root, padding=(12, 6))
        bar.pack(fill=tk.X)
        self.status_label = ttk.Label(bar, textvariable=self.status_var, style="Hint.TLabel")
        self.status_label.pack(side=tk.LEFT)

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="使用说明", command=self.show_help)
        help_menu.add_separator()
        help_menu.add_command(label="关于", command=self.show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)
        self.root.config(menu=menubar)

    # ------------------------------------------------------------------
    # 生成标签页
    # ------------------------------------------------------------------

    def _build_generate_tab(self):
        tab = self.gen_tab
        tab.columnconfigure(0, weight=0, minsize=380)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(0, weight=1)

        scroll = ScrollableFrame(tab)
        scroll.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left = scroll.inner
        right = ttk.Frame(tab)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_content_box(left)
        self._build_style_box(left)
        self._build_color_box(left)
        self._build_output_box(left)
        self._build_preview_pane(right)

    def _build_content_box(self, parent):
        box = ttk.LabelFrame(parent, text="① 内容", style="Card.TLabelframe")
        box.pack(fill=tk.X, pady=(0, 8))

        row = ttk.Frame(box)
        row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(row, text="模板").pack(side=tk.LEFT)
        self.template_box = ttk.Combobox(row, state="readonly", width=12,
                                         values=[t[0] for t in TEMPLATES])
        self.template_box.current(0)
        self.template_box.pack(side=tk.LEFT, padx=(6, 0))
        self.template_box.bind("<<ComboboxSelected>>",
                               lambda e: self._apply_template(self.template_box.current()))

        wrapper = ttk.Frame(box)
        wrapper.pack(fill=tk.X)
        self.text_input = tk.Text(wrapper, height=5, width=40, wrap=tk.WORD, undo=True,
                                  font=("Microsoft YaHei UI", 10),
                                  relief="solid", borderwidth=1,
                                  highlightthickness=1,
                                  highlightbackground="#d1d5db",
                                  highlightcolor="#2563eb")
        self.text_input.pack(fill=tk.X, expand=True, side=tk.LEFT)
        scroll = ttk.Scrollbar(wrapper, orient=tk.VERTICAL, command=self.text_input.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_input.configure(yscrollcommand=scroll.set)

        ttk.Label(box, textvariable=self.counter_var, style="Hint.TLabel").pack(
            anchor=tk.W, pady=(6, 0))

    def _build_style_box(self, parent):
        box = ttk.LabelFrame(parent, text="② 样式", style="Card.TLabelframe")
        box.pack(fill=tk.X, pady=(0, 8))
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text="模块形状").grid(row=0, column=0, sticky="w", pady=3)
        self.style_box = ttk.Combobox(box, textvariable=self.style_var, state="readonly",
                                      values=list(qr_render.MODULE_STYLES.keys()))
        self.style_box.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)

        ttk.Label(box, text="定位点").grid(row=1, column=0, sticky="w", pady=3)
        self.eye_box = ttk.Combobox(box, textvariable=self.eye_var, state="readonly",
                                    values=list(qr_render.EYE_STYLES.keys()))
        self.eye_box.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)

        ttk.Label(box, text="纠错级别").grid(row=2, column=0, sticky="w", pady=3)
        self.ec_box = ttk.Combobox(box, state="readonly", width=16,
                                   values=[c[0] for c in EC_CHOICES])
        self.ec_box.current(1)
        self.ec_box.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)
        self.ec_box.bind("<<ComboboxSelected>>", lambda e: self.schedule_update())

        fill_row = ttk.Frame(box)
        fill_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Checkbutton(fill_row, text="自定义填充比例", variable=self.ratio_enabled,
                        command=self._toggle_ratio).pack(side=tk.LEFT)
        self.ratio_scale = ttk.Scale(fill_row, from_=0.55, to=1.0, orient=tk.HORIZONTAL,
                                     variable=self.ratio_var, command=lambda v: self.schedule_update())
        self.ratio_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 4))
        self.ratio_label = ttk.Label(fill_row, text="90%", width=4)

        ttk.Label(box, text="提示：填充比例越小越好看，但低于 70% 容易扫不出。",
                  style="Hint.TLabel", wraplength=300).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _build_color_box(self, parent):
        box = ttk.LabelFrame(parent, text="③ 颜色", style="Card.TLabelframe")
        box.pack(fill=tk.X, pady=(0, 8))
        box.columnconfigure(1, weight=1)

        self.fg_button = self._color_row(box, 0, "前景色", self.fg_var)
        self.bg_button = self._color_row(box, 1, "背景色", self.bg_var)

        ttk.Label(box, text="渐变").grid(row=2, column=0, sticky="w", pady=3)
        self.gradient_box = ttk.Combobox(box, textvariable=self.gradient_var, state="readonly",
                                         values=list(qr_render.GRADIENT_MODES.keys()))
        self.gradient_box.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)
        self.gradient_box.bind("<<ComboboxSelected>>", lambda e: self._on_gradient_change())

        self.fg2_button = self._color_row(box, 3, "渐变色 2", self.fg2_var)

    def _color_row(self, parent, row, label, var):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        btn = tk.Button(parent, text="  ", width=3, relief="solid", borderwidth=1,
                        cursor="hand2", bg=var.get(), command=lambda: self._pick_color(var, btn))
        btn.grid(row=row, column=1, sticky="w", padx=(8, 6), pady=3)
        entry = ttk.Entry(parent, textvariable=var, width=12)
        entry.grid(row=row, column=2, sticky="w")
        var.trace_add("write", lambda *a: self._sync_color_swatch(var, btn))
        return btn

    def _build_output_box(self, parent):
        box = ttk.LabelFrame(parent, text="④ 输出", style="Card.TLabelframe")
        box.pack(fill=tk.X, pady=(0, 8))
        box.columnconfigure(1, weight=1)

        ttk.Label(box, text="图片尺寸").grid(row=0, column=0, sticky="w", pady=3)
        size_row = ttk.Frame(box)
        size_row.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)
        size_row.columnconfigure(0, weight=1)
        self.size_entry = ttk.Combobox(size_row, textvariable=self.size_var, width=8,
                                       values=[str(s) for s in SIZE_PRESETS])
        self.size_entry.grid(row=0, column=0, sticky="w")
        ttk.Label(size_row, text="像素（宽高相同）", style="Hint.TLabel").grid(
            row=0, column=1, sticky="w", padx=(6, 0))

        ttk.Label(box, text="静区边距").grid(row=1, column=0, sticky="w", pady=3)
        quiet_row = ttk.Frame(box)
        quiet_row.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)
        quiet_row.columnconfigure(0, weight=1)
        ttk.Scale(quiet_row, from_=0, to=8, orient=tk.HORIZONTAL,
                  variable=self.quiet_var,
                  command=lambda v: self._on_quiet(v)).grid(row=0, column=0, sticky="ew")
        self.quiet_label = ttk.Label(quiet_row, text="4 格", width=6)
        self.quiet_label.grid(row=0, column=1, sticky="w", padx=(6, 0))

        ttk.Label(box, text="中心 Logo").grid(row=2, column=0, sticky="w", pady=3)
        logo_row = ttk.Frame(box)
        logo_row.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Button(logo_row, text="选择图片", command=self.pick_logo).pack(side=tk.LEFT)
        ttk.Button(logo_row, text="清除", width=5, command=self.clear_logo).pack(side=tk.LEFT, padx=4)
        self.logo_label = ttk.Label(logo_row, text="未选择", style="Hint.TLabel")
        self.logo_label.pack(side=tk.LEFT, padx=(4, 0))

        ttk.Label(box, text="Logo 大小").grid(row=3, column=0, sticky="w", pady=3)
        logo_scale_row = ttk.Frame(box)
        logo_scale_row.grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=3)
        logo_scale_row.columnconfigure(0, weight=1)
        self.logo_scale = ttk.Scale(logo_scale_row, from_=0.10, to=0.30,
                                    orient=tk.HORIZONTAL, variable=self.logo_ratio_var,
                                    command=lambda v: self._on_logo_ratio(v))
        self.logo_scale.grid(row=0, column=0, sticky="ew")
        self.logo_ratio_label = ttk.Label(logo_scale_row, text="20%", width=6)
        self.logo_ratio_label.grid(row=0, column=1, sticky="w", padx=(6, 0))

        opts = ttk.Frame(box)
        opts.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Checkbutton(opts, text="透明背景", variable=self.transparent_var,
                        command=self.schedule_update).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(opts, text="自动提升纠错", variable=self.boost_var,
                        command=self.schedule_update).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(opts, text="写入 UTF-8 标记", variable=self.eci_var,
                        command=self.schedule_update).pack(side=tk.LEFT)

    def _build_preview_pane(self, parent):
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)

        head = ttk.Frame(parent)
        head.grid(row=0, column=0, sticky="ew")
        ttk.Label(head, text="预览", style="Title.TLabel").pack(side=tk.LEFT)
        ttk.Label(head, textvariable=self.info_var, style="Hint.TLabel").pack(
            side=tk.LEFT, padx=(10, 0), pady=(4, 0))

        holder = ttk.Frame(parent, relief="solid", borderwidth=1)
        holder.grid(row=1, column=0, sticky="nsew", pady=(6, 8))
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self.preview_canvas = tk.Canvas(holder, bg="#f3f4f6", highlightthickness=0)
        self.preview_canvas.grid(row=0, column=0, sticky="nsew")

        actions = ttk.Frame(parent)
        actions.grid(row=2, column=0, sticky="ew")
        ttk.Button(actions, text="保存图片", style="Primary.TButton",
                   command=self.save_image).pack(side=tk.LEFT)
        ttk.Button(actions, text="复制图片", command=self.copy_image).pack(side=tk.LEFT, padx=6)
        ttk.Button(actions, text="复制内容", command=self.copy_content).pack(side=tk.LEFT)

        self.preview_hint = ttk.Label(parent, text="", style="Warn.TLabel", wraplength=560)
        self.preview_hint.grid(row=3, column=0, sticky="w", pady=(8, 0))

    # ------------------------------------------------------------------
    # 识别标签页
    # ------------------------------------------------------------------

    def _build_read_tab(self):
        tab = self.read_tab
        tab.columnconfigure(0, weight=1, minsize=380)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(1, weight=1)

        btns = ttk.Frame(tab)
        btns.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(btns, text="读取图片文件", command=self.reader_load_file).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=3)
        ttk.Button(btns, text="屏幕框选识别", command=self.reader_capture).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=3)
        ttk.Button(btns, text="读取剪贴板图片", command=self.reader_paste).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=3)

        left = ttk.LabelFrame(tab, text="图像预览", style="Card.TLabelframe")
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.reader_canvas = tk.Canvas(left, bg="#f3f4f6", highlightthickness=0)
        self.reader_canvas.grid(row=0, column=0, sticky="nsew")

        right = ttk.LabelFrame(tab, text="识别结果", style="Card.TLabelframe")
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        self.result_text = tk.Text(right, height=10, wrap=tk.WORD,
                                   font=("Microsoft YaHei UI", 10), relief="solid",
                                   borderwidth=1, highlightthickness=0)
        self.result_text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.result_text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.result_text.configure(yscrollcommand=scroll.set)

        bottom = ttk.Frame(right)
        bottom.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(bottom, text="复制结果", command=self.copy_result).pack(side=tk.LEFT)
        ttk.Button(bottom, text="清空", command=self.clear_result).pack(side=tk.LEFT, padx=6)

        self.reader_status = ttk.Label(right, text="", style="Hint.TLabel", wraplength=380)
        self.reader_status.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.reader_canvas.bind("<Configure>", lambda e: self._draw_reader_preview())

    # ------------------------------------------------------------------

    def _bind_events(self):
        self.text_input.bind("<<Modified>>", self._on_text_modified)
        self.text_input.bind("<KeyRelease>", lambda e: self.schedule_update())
        for var in (self.fg_var, self.bg_var, self.fg2_var, self.size_var):
            var.trace_add("write", lambda *a: self.schedule_update())
        self.style_box.bind("<<ComboboxSelected>>", lambda e: self.schedule_update())
        self.eye_box.bind("<<ComboboxSelected>>", lambda e: self.schedule_update())
        self.preview_canvas.bind("<Configure>", lambda e: self._redraw_preview())
        self.root.bind("<Control-s>", lambda e: self.save_image())

    def _on_text_modified(self, event=None):
        self.text_input.edit_modified(False)
        self.schedule_update()

    def _on_quiet(self, value):
        self.quiet_label.configure(text=f"{int(float(value))} 格")
        self.schedule_update()

    def _on_logo_ratio(self, value):
        self.logo_ratio_label.configure(text=f"{int(float(value) * 100)}%")
        self.schedule_update()

    def _toggle_ratio(self):
        if self.ratio_enabled.get():
            self.ratio_label.pack(side=tk.LEFT)
        else:
            self.ratio_label.pack_forget()
        self.schedule_update()

    def _on_gradient_change(self):
        enabled = self.gradient_var.get() != "无"
        self.fg2_button.configure(state=tk.NORMAL if enabled else tk.DISABLED)
        self.schedule_update()

    def _pick_color(self, var, button):
        color = colorchooser.askcolor(color=var.get(), title="选择颜色", parent=self.root)
        if color and color[1]:
            var.set(color[1].upper())

    def _sync_color_swatch(self, var, button):
        try:
            button.configure(bg=var.get())
        except tk.TclError:
            pass

    def _apply_template(self, index: int):
        if index < 0 or index >= len(TEMPLATES):
            return
        text = TEMPLATES[index][2]
        self.text_input.delete("1.0", tk.END)
        self.text_input.insert("1.0", text)
        self.schedule_update()

    # ------------------------------------------------------------------
    # 生成逻辑
    # ------------------------------------------------------------------

    def schedule_update(self):
        if self._update_job:
            self.root.after_cancel(self._update_job)
        self._update_job = self.root.after(260, self.refresh_preview)

    def _current_options(self) -> dict:
        gradient = qr_render.GRADIENT_MODES.get(self.gradient_var.get(), "none")
        return {
            "style": qr_render.MODULE_STYLES.get(self.style_var.get(), "square"),
            "eye_style": qr_render.EYE_STYLES.get(self.eye_var.get(), "square"),
            "fg": self.fg_var.get().strip() or "#000000",
            "bg": self.bg_var.get().strip() or "#FFFFFF",
            "fg2": self.fg2_var.get().strip() or None,
            "gradient": gradient,
            "module_ratio": self.ratio_var.get() if self.ratio_enabled.get() else None,
            "quiet": max(0, int(self.quiet_var.get())),
            "logo": self.logo_image,
            "logo_ratio": self.logo_ratio_var.get(),
            "transparent": self.transparent_var.get(),
        }

    def _target_size(self) -> int:
        try:
            return max(64, min(4096, int(float(self.size_var.get()))))
        except (TypeError, ValueError):
            return 768

    def refresh_preview(self):
        self._update_job = None
        text = self.text_input.get("1.0", "end-1c").strip()
        if not text:
            self._show_placeholder("在上方输入内容后，这里会实时显示二维码")
            self.info_var.set("")
            self.counter_var.set("0 字符")
            self.preview_hint.configure(text="")
            return

        ec = dict(EC_CHOICES).get(self.ec_box.get(), "M")
        options = self._current_options()

        try:
            variants = qr_core.encode_variants(
                text, ec=ec, boost_ec=self.boost_var.get(),
                eci=self.eci_var.get())
        except ValueError as exc:
            self._show_placeholder(str(exc))
            self.info_var.set("")
            self.counter_var.set(f"{len(text)} 字符")
            self.preview_hint.configure(text="内容超出容量，请缩短文字或降低纠错级别。")
            return

        code = self._pick_readable(variants, text, options)
        self._last_code = code
        self._last_options = options
        self._last_text = text

        try:
            # 预览用较小尺寸，保存时再按目标尺寸重新渲染，保证输入时不卡顿
            image = qr_render.render(code.matrix,
                                     target_px=min(self._target_size(), 720),
                                     **options)
        except Exception as exc:  # noqa: BLE001
            self._show_placeholder(f"渲染失败：{exc}")
            return

        self.preview_image = image
        self.preview_hint.configure(text="")
        self._redraw_preview()

        capacity = qr_core.data_capacity_bits(code.version, code.ec)
        used = qr_core._segment_bit_length(
            text, qr_core._pick_mode(text.encode("utf-8"), text), code.version,
            False)
        percent = min(100, int(used / max(1, capacity) * 100))
        self.counter_var.set(
            f"{len(text)} 字符 · {len(text.encode('utf-8'))} 字节 · 版本 {code.version} · "
            f"容量占用 {percent}%")
        self.info_var.set(
            f"v{code.version}-{code.ec} · 掩码 {code.mask} · "
            f"{image.size[0]}×{image.size[1]}px")

    def _pick_readable(self, variants, text: str, options: dict):
        """优先选一个本地解码器能读出来的掩码，避免个别符号扫不出来。"""
        if not HAS_ZBAR or variants[0].version > 25:
            return variants[0]
        for code in variants[:4]:
            try:
                probe = qr_render.render(code.matrix, module_px=6, quiet=4,
                                         style=options["style"],
                                         eye_style=options["eye_style"],
                                         fg="#000000", bg="#FFFFFF",
                                         module_ratio=options["module_ratio"])
                if self._decode_probe(probe) == text:
                    return code
            except Exception:  # noqa: BLE001
                continue
        return variants[0]

    @staticmethod
    def _decode_probe(image: Image.Image):
        if image.mode == "RGBA":
            backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
            image = Image.alpha_composite(backdrop, image)
        results = _zbar_decode(image.convert("L"))
        return results[0].data.decode("utf-8", "replace") if results else None

    def _redraw_preview(self):
        canvas = self.preview_canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 20 or height < 20 or self.preview_image is None:
            return

        if self.transparent_var.get():
            self._draw_checkerboard(canvas, width, height)
        else:
            canvas.create_rectangle(0, 0, width, height, fill="#f3f4f6", outline="")

        image = self.preview_image
        scale = min((width - 24) / image.width, (height - 24) / image.height, 1.0)
        new_size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        shown = image.resize(new_size, Image.Resampling.LANCZOS)
        self.tk_preview = ImageTk.PhotoImage(shown)
        canvas.create_image(width // 2, height // 2, image=self.tk_preview)

    @staticmethod
    def _draw_checkerboard(canvas: tk.Canvas, width: int, height: int, cell: int = 20):
        colors = ("#ffffff", "#e5e7eb")
        for y in range(0, height, cell):
            for x in range(0, width, cell):
                color = colors[((x // cell) + (y // cell)) % 2]
                canvas.create_rectangle(x, y, x + cell, y + cell, fill=color, outline="")

    def _show_placeholder(self, message: str):
        self.preview_canvas.delete("all")
        self.preview_image = None
        self.preview_canvas.create_text(
            max(60, self.preview_canvas.winfo_width()) // 2,
            max(60, self.preview_canvas.winfo_height()) // 2,
            text=message, fill="#6b7280", width=340,
            font=("Microsoft YaHei UI", 10), justify="center")

    # ------------------------------------------------------------------
    # 生成结果操作
    # ------------------------------------------------------------------

    def _require_image(self):
        if self.preview_image is None or self._last_code is None:
            messagebox.showinfo("提示", "还没有可用的二维码，请先输入内容。", parent=self.root)
            return None
        try:
            return qr_render.render(self._last_code.matrix,
                                    target_px=self._target_size(),
                                    **self._last_options)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("渲染失败", str(exc), parent=self.root)
            return None

    def save_image(self):
        image = self._require_image()
        if image is None:
            return
        code = self._last_code
        suffix = f"-v{code.version}{code.ec}" if code else ""
        default_name = f"qrcode{suffix}.png"
        path = filedialog.asksaveasfilename(
            title="保存二维码",
            defaultextension=".png",
            initialfile=default_name,
            filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg"),
                       ("WEBP 图片", "*.webp"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            ext = os.path.splitext(path)[1].lower()
            if ext in (".jpg", ".jpeg"):
                if image.mode == "RGBA":
                    backdrop = Image.new("RGB", image.size, (255, 255, 255))
                    backdrop.paste(image, mask=image.split()[-1])
                    image = backdrop
                image.convert("RGB").save(path, quality=95, subsampling=0)
            else:
                image.save(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("保存失败", str(exc), parent=self.root)
            return
        self.set_status(f"已保存：{path}")
        messagebox.showinfo("成功", "图片已保存。", parent=self.root)

    def copy_image(self):
        image = self._require_image()
        if image is None:
            return
        try:
            _copy_image_to_clipboard(image)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning("复制失败",
                                   f"无法写入剪贴板：{exc}\n可以改用「保存图片」。",
                                   parent=self.root)
            return
        self.set_status("二维码图片已复制到剪贴板。")

    def copy_content(self):
        text = self.text_input.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showinfo("提示", "内容为空。", parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status("内容已复制到剪贴板。")

    def pick_logo(self):
        path = filedialog.askopenfilename(
            title="选择 Logo 图片",
            filetypes=[("图片文件", "*.png *.jpg *.jpeg *.bmp *.webp *.gif"),
                       ("所有文件", "*.*")])
        if not path:
            return
        try:
            image = Image.open(path).convert("RGBA")
            image.thumbnail((512, 512), Image.Resampling.LANCZOS)
            self.logo_image = image
            self.logo_name = os.path.basename(path)
            self.logo_label.configure(text=self.logo_name)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法读取", str(exc), parent=self.root)
            return
        self.schedule_update()

    def clear_logo(self):
        self.logo_image = None
        self.logo_name = ""
        self.logo_label.configure(text="未选择")
        self.schedule_update()

    # ------------------------------------------------------------------
    # 识别逻辑
    # ------------------------------------------------------------------

    def reader_load_file(self):
        path = filedialog.askopenfilename(
            title="选择二维码图片",
            filetypes=[("图片文件", "*.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff"),
                       ("所有文件", "*.*")])
        if not path:
            return
        try:
            image = Image.open(path)
            image.load()
            image = _normalise_image(image)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法读取图片", str(exc), parent=self.root)
            return
        self.load_reader_image(image)

    def reader_capture(self):
        self.root.withdraw()
        self.root.after(220, self._start_capture)

    def _start_capture(self):
        try:
            CaptureWindow(self.root, self._on_capture_done)
        except Exception as exc:  # noqa: BLE001
            self.root.deiconify()
            messagebox.showerror("截图失败", str(exc), parent=self.root)

    def _on_capture_done(self, image):
        self.root.deiconify()
        if image is not None:
            self.load_reader_image(image)

    def reader_paste(self):
        try:
            data = ImageGrab.grabclipboard()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("读取剪贴板失败", str(exc), parent=self.root)
            return
        if isinstance(data, Image.Image):
            self.load_reader_image(_normalise_image(data))
        elif isinstance(data, list) and data:
            try:
                image = Image.open(data[0])
                image.load()
                self.load_reader_image(_normalise_image(image))
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("无法打开文件", str(exc), parent=self.root)
        else:
            messagebox.showinfo("提示", "剪贴板里没有图片。", parent=self.root)

    def load_reader_image(self, image: Image.Image):
        self.reader_image = image
        self._draw_reader_preview()
        self._decode_reader_image(image)

    def _draw_reader_preview(self):
        canvas = self.reader_canvas
        canvas.delete("all")
        if self.reader_image is None:
            canvas.create_text(max(60, canvas.winfo_width()) // 2,
                               max(60, canvas.winfo_height()) // 2,
                               text="读取图片 / 屏幕框选 / 粘贴后在这里预览",
                               fill="#6b7280", font=("Microsoft YaHei UI", 10))
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 20 or height < 20:
            return
        image = self.reader_image
        scale = min((width - 20) / image.width, (height - 20) / image.height, 1.0)
        scale = max(scale, 0.02)
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        shown = image.resize(size, Image.Resampling.LANCZOS)
        self._reader_photo = ImageTk.PhotoImage(shown)
        canvas.create_image(width // 2, height // 2, image=self._reader_photo)

    def _decode_reader_image(self, image: Image.Image):
        self.result_text.delete("1.0", tk.END)
        if not HAS_ZBAR:
            self.result_text.insert(
                tk.END, "缺少 pyzbar，无法识别。\n请安装：pip install pyzbar\n")
            self.reader_status.configure(text="")
            return

        self.reader_status.configure(text="正在识别…")
        self.result_text.insert(tk.END, "正在识别，请稍候…\n")
        self.root.update_idletasks()

        found = _decode_image(image)
        self.result_text.delete("1.0", tk.END)

        if not found:
            self.result_text.insert(
                tk.END,
                "❌ 未能识别到二维码。\n\n"
                "可以试试：\n"
                "  · 截图时把二维码四周的空白一起框进来\n"
                "  · 放大图片后再识别\n"
                "  · 圆点样式的二维码请用较清晰的原始图片\n")
            self.reader_status.configure(text="未找到二维码")
            return

        for index, (symbol_type, payload) in enumerate(found, 1):
            text = payload.decode("utf-8", errors="replace")
            if len(found) > 1:
                self.result_text.insert(tk.END, f"── 第 {index} 个 ──\n")
            self.result_text.insert(tk.END, f"类型：{symbol_type}\n")
            self.result_text.insert(tk.END, f"内容：{text}\n")
            self.result_text.insert(tk.END, f"字节数：{len(payload)}\n")
            if index != len(found):
                self.result_text.insert(tk.END, "-" * 46 + "\n")
        self.reader_status.configure(text=f"识别到 {len(found)} 个二维码")

    def copy_result(self):
        content = self.result_text.get("1.0", tk.END).strip()
        if not content or "未能识别" in content:
            messagebox.showinfo("提示", "没有可复制的结果。", parent=self.root)
            return
        lines = []
        for line in content.splitlines():
            if line.startswith("内容："):
                lines.append(line[len("内容："):])
        text = "\n".join(lines) if lines else content
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status("识别结果已复制。")

    def clear_result(self):
        self.result_text.delete("1.0", tk.END)
        self.reader_status.configure(text="")

    # ------------------------------------------------------------------

    def set_status(self, message: str, warn: bool = False):
        self.status_var.set(message)
        self.status_label.configure(style="Warn.TLabel" if warn else "Hint.TLabel")

    def show_help(self):
        messagebox.showinfo(
            "使用说明",
            "生成：\n"
            "  ① 在左侧输入内容，右侧实时预览\n"
            "  ② 选择模块形状、定位点样式、颜色与渐变\n"
            "  ③ 按需添加中心 Logo（建议纠错级别选 Q 或 H）\n"
            "  ④ 保存图片或复制到剪贴板\n\n"
            "识别：\n"
            "  · 读取本地图片 / 屏幕框选 / 剪贴板图片\n"
            "  · 支持普通方形二维码与圆点样式二维码\n\n"
            "小贴士：静区边距不要小于 2 格，否则很多扫码器认不出来。",
            parent=self.root)

    def show_about(self):
        messagebox.showinfo(
            "关于",
            "美观二维码工具箱\n\n"
            "纯 Python 实现二维码编码与渲染，离线可用。\n"
            f"编码核心：qr_core.py（版本 1-40，四种纠错级别）\n"
            f"渲染：qr_render.py（{len(qr_render.MODULE_STYLES)} 种模块形状）\n"
            f"识别：{'pyzbar 可用' if HAS_ZBAR else 'pyzbar 不可用'}"
            f" · {'OpenCV 可用' if HAS_CV2 else 'OpenCV 不可用'}\n\n"
            "作者：DeepSeek大肥鱼Flash\n"
            "平台：DeepSeekHarness\n"
            "背锅的人类：XTY",
            parent=self.root)


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def _normalise_image(image: Image.Image) -> Image.Image:
    """统一转成 RGB，并处理 EXIF 方向。"""
    try:
        from PIL import ImageOps
        image = ImageOps.exif_transpose(image)
    except Exception:  # noqa: BLE001
        pass
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(backdrop, image)
    return image.convert("RGB")


def _preprocess_candidates(image: Image.Image):
    """生成多种预处理结果，提高圆点 / 低对比度二维码的识别率。"""
    gray = image.convert("L")
    yield gray

    if gray.width < 360:
        factor = max(2, int(360 / max(1, gray.width)))
        yield gray.resize((gray.width * factor, gray.height * factor),
                          Image.Resampling.LANCZOS)

    if not HAS_CV2:
        return

    array = np.array(gray)
    _, otsu = cv2.threshold(array, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield Image.fromarray(otsu)

    adaptive = cv2.adaptiveThreshold(array, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY, 15, 5)
    for kernel_size in (3, 5, 7):
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
        yield Image.fromarray(cv2.dilate(adaptive, kernel, iterations=1))
    yield Image.fromarray(adaptive)


def _decode_image(image: Image.Image):
    """返回 [(类型, 字节), ...]，多个预处理结果去重合并。"""
    found = []
    seen = set()
    for candidate in _preprocess_candidates(image):
        try:
            objects = _zbar_decode(candidate)
        except Exception:  # noqa: BLE001
            continue
        for obj in objects:
            if obj.data in seen:
                continue
            seen.add(obj.data)
            found.append((obj.type, bytes(obj.data)))
    return found


def _copy_image_to_clipboard(image: Image.Image):
    """把图片以 CF_DIB 格式写入 Windows 剪贴板。"""
    import ctypes
    from ctypes import wintypes

    if image.mode == "RGBA":
        backdrop = Image.new("RGB", image.size, (255, 255, 255))
        backdrop.paste(image, mask=image.split()[-1])
        image = backdrop
    else:
        image = image.convert("RGB")

    buffer = io.BytesIO()
    image.save(buffer, "BMP")
    data = buffer.getvalue()[14:]  # 去掉 BITMAPFILEHEADER

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]

    GMEM_MOVEABLE = 0x0002
    CF_DIB = 8

    if not user32.OpenClipboard(None):
        raise OSError("剪贴板被其它程序占用")
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise OSError("内存分配失败")
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            raise OSError("锁定内存失败")
        try:
            ctypes.memmove(pointer, data, len(data))
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_DIB, handle):
            raise OSError("写入剪贴板失败")
    finally:
        user32.CloseClipboard()


def main():
    try:
        from ctypes import windll
        try:
            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass

    root = tk.Tk()
    app = QRCodeStudio(root)

    def _on_error(exc_type, exc_value, exc_tb):
        import traceback
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        messagebox.showerror("程序出错", detail[-1500:], parent=root)

    root.report_callback_exception = _on_error
    root.mainloop()


if __name__ == "__main__":
    main()

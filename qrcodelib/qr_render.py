# -*- coding: utf-8 -*-
"""
qr_render —— 把 qr_core 的模块矩阵渲染成各种视觉风格的二维码图片。

支持：
  * 模块形状：标准方块 / 圆角 / 圆点 / 菱形 / 六边形 / 星形 / 十字 / 竖条 / 横条 /
    以及“混合”（数据区圆点 + 定位图案圆角）等组合
  * 定位图案（三个角）单独样式：方形 / 圆角 / 圆形 / 花瓣
  * 纯色、双色渐变（线性 / 径向）、透明背景
  * 中心 Logo（自动留白衬底）
  * 超采样抗锯齿，输出锐利
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

# 展示名称 -> 内部标识
MODULE_STYLES = {
    "标准方块": "square",
    "圆角方块": "rounded",
    "圆点": "dot",
    "菱形": "diamond",
    "六边形": "hexagon",
    "星形": "star",
    "十字": "cross",
    "竖条": "vbar",
    "横条": "hbar",
    "叶形": "leaf",
}

EYE_STYLES = {
    "方形": "square",
    "圆角": "rounded",
    "圆形": "circle",
    "花瓣": "petal",
}

GRADIENT_MODES = {
    "无": "none",
    "线性渐变": "linear",
    "径向渐变": "radial",
}

# 每种形状建议的填充比例（越大越接近满格，越容易识别）
_STYLE_RATIO = {
    "square": 1.0,
    "rounded": 0.96,
    "dot": 0.88,
    "diamond": 0.92,
    "hexagon": 0.94,
    "star": 0.96,
    "cross": 0.92,
    "vbar": 0.72,
    "hbar": 0.72,
    "leaf": 0.94,
}


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        raise ValueError(f"颜色格式不正确: {value}")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _is_dark(matrix, row: int, col: int) -> bool:
    return bool(matrix[row][col])


def _eye_origins(size: int) -> list[tuple[int, int]]:
    """三个定位图案左上角坐标。"""
    return [(0, 0), (0, size - 7), (size - 7, 0)]


def _draw_module(draw: ImageDraw.ImageDraw, style: str, x: float, y: float,
                 box: float, fill: int = 255) -> None:
    """在 (x, y) 处画一个边长为 box 的模块。"""
    if style == "vbar":
        w = box * 0.74
        draw.rectangle([x + (box - w) / 2, y, x + (box + w) / 2, y + box], fill=fill)
        return
    if style == "hbar":
        h = box * 0.74
        draw.rectangle([x, y + (box - h) / 2, x + box, y + (box + h) / 2], fill=fill)
        return

    ratio = _STYLE_RATIO.get(style, 1.0)
    s = box * ratio
    off = (box - s) / 2.0
    x += off
    y += off
    cx = x + s / 2.0
    cy = y + s / 2.0

    if style == "square":
        draw.rectangle([x, y, x + s, y + s], fill=fill)
    elif style == "rounded":
        draw.rounded_rectangle([x, y, x + s, y + s], radius=s * 0.28, fill=fill)
    elif style == "dot":
        draw.ellipse([x, y, x + s, y + s], fill=fill)
    elif style == "diamond":
        draw.polygon([(cx, y), (x + s, cy), (cx, y + s), (x, cy)], fill=fill)
    elif style == "hexagon":
        h = s * 0.25
        draw.polygon([
            (x + h, y), (x + s - h, y), (x + s, cy),
            (x + s - h, y + s), (x + h, y + s), (x, cy),
        ], fill=fill)
    elif style == "star":
        points = []
        for i in range(10):
            angle = math.radians(-90 + i * 36)
            radius = s * (0.5 if i % 2 == 0 else 0.22)
            points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
        draw.polygon(points, fill=fill)
    elif style == "cross":
        arm = s * 0.36
        draw.rectangle([cx - arm / 2, y, cx + arm / 2, y + s], fill=fill)
        draw.rectangle([x, cy - arm / 2, x + s, cy + arm / 2], fill=fill)
    elif style == "leaf":
        r = s * 0.55
        draw.rectangle([x, y, x + s - r, y + s], fill=fill)
        draw.rectangle([x + s - r, y, x + s, y + s - r], fill=fill)
        draw.pieslice([x + s - 2 * r, y + s - 2 * r, x + s, y + s], 0, 90, fill=fill)
    else:
        draw.rectangle([x, y, x + s, y + s], fill=fill)


def _draw_eye(draw: ImageDraw.ImageDraw, style: str, x: float, y: float,
              module: float, fill: int = 255) -> None:
    """画一个 7x7 的定位图案（外环 + 中心 3x3）。"""
    box = module * 7
    if style in ("square", "rounded", "petal"):
        radius = 0.0 if style == "square" else module * 1.6
        draw.rounded_rectangle([x, y, x + box, y + box], radius=radius,
                               outline=fill, width=max(2, int(round(module))))
        inner = module * 2  # 外环宽 1 模块，中心块边长 3 模块
        ix = x + module * 2
        iy = y + module * 2
        inner_box = module * 3
        if style == "square":
            draw.rectangle([ix, iy, ix + inner_box, iy + inner_box], fill=fill)
        else:
            draw.rounded_rectangle([ix, iy, ix + inner_box, iy + inner_box],
                                   radius=module * 0.9 if style != "petal" else module * 1.5,
                                   fill=fill)
    elif style == "circle":
        draw.ellipse([x, y, x + box, y + box], outline=fill, width=max(2, int(round(module))))
        r = module * 1.5
        cx, cy = x + box / 2, y + box / 2
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
    else:
        draw.rectangle([x, y, x + box, y + box], outline=fill, width=max(2, int(round(module))))
        ix, iy = x + module * 2, y + module * 2
        draw.rectangle([ix, iy, ix + module * 3, iy + module * 3], fill=fill)


def _gradient_image(size: tuple[int, int], color1, color2, mode: str) -> Image.Image:
    """生成渐变底图（不含透明度）。"""
    width, height = size
    if mode == "radial":
        ys, xs = np.mgrid[0:height, 0:width]
        cx, cy = (width - 1) / 2.0, (height - 1) / 2.0
        dist = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2)
        factor = np.clip(dist / max(1.0, math.hypot(cx, cy)), 0.0, 1.0)
    else:  # linear，左上 -> 右下
        ys, xs = np.mgrid[0:height, 0:width]
        factor = (xs / max(1, width - 1) + ys / max(1, height - 1)) / 2.0

    c1 = np.array(color1, dtype=np.float32)
    c2 = np.array(color2, dtype=np.float32)
    arr = c1[None, None, :] + (c2 - c1)[None, None, :] * factor[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _rounded_logo(img: Image.Image, radius_ratio: float = 0.18) -> Image.Image:
    """给 Logo 加圆角。"""
    img = img.convert("RGBA")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, img.size[0] - 1, img.size[1] - 1],
        radius=max(2, int(min(img.size) * radius_ratio)), fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def render(matrix, *, style: str = "square", eye_style: str = "square",
           fg: str = "#000000", bg: str = "#FFFFFF", fg2: str | None = None,
           gradient: str = "none", module_ratio: float | None = None,
           quiet: int = 4, module_px: int = 10, target_px: int | None = None,
           logo: Image.Image | None = None, logo_ratio: float = 0.2,
           logo_bg: str = "#FFFFFF", transparent: bool = False,
           eye_color: str | None = None, supersample: int | None = None,
           dark_is_one: bool = True) -> Image.Image:
    """把矩阵渲染为 PIL 图像。

    matrix      : qr_core 生成的矩阵（1=深色）
    style       : 模块形状标识，见 MODULE_STYLES
    eye_style   : 定位图案样式，见 EYE_STYLES
    fg / bg     : 前景 / 背景颜色
    fg2         : 渐变终点色（配合 gradient 使用）
    gradient    : "none" / "linear" / "radial"
    module_ratio: 覆盖形状默认填充比例（0.5-1.0）
    quiet       : 静区宽度（模块数），建议 >= 4
    module_px   : 每个模块的像素数
    target_px   : 目标总宽（会反推模块像素，优先于 module_px）
    logo        : 中心 Logo 图片
    logo_ratio  : Logo 宽度占码宽的比例
    """
    size = len(matrix)
    if quiet < 0:
        quiet = 0

    if target_px:
        # 向下取整，保证每个模块都是整数像素；不足的部分稍后用静区补齐
        module_px = max(2, int(target_px // (size + quiet * 2)))
    module_px = max(2, int(module_px))

    total_modules = size + quiet * 2
    final_px = total_modules * module_px

    if supersample is None:
        supersample = 4 if final_px <= 900 else (3 if final_px <= 1400 else (2 if final_px <= 2200 else 1))

    scale = module_px * supersample
    canvas = total_modules * scale

    # 1. 数据模块遮罩（不含定位图案）
    data_mask = Image.new("L", (canvas, canvas), 0)
    md = ImageDraw.Draw(data_mask)
    eyes = _eye_origins(size)
    eye_cells = set()
    for er, ec in eyes:
        for dr in range(7):
            for dc in range(7):
                eye_cells.add((er + dr, ec + dc))

    ratio_override = module_ratio

    def box_at(row, col):
        return ((col + quiet) * scale, (row + quiet) * scale, scale)

    for row in range(size):
        for col in range(size):
            if (row, col) in eye_cells:
                continue
            if _is_dark(matrix, row, col):
                x, y, box = box_at(row, col)
                if ratio_override is None:
                    _draw_module(md, style, x, y, box)
                else:
                    # 用比例覆盖：直接画圆形/方形
                    s = box * ratio_override
                    off = (box - s) / 2.0
                    shape = "square" if style in ("square", "vbar", "hbar") else style
                    if shape == "square":
                        md.rectangle([x + off, y + off, x + off + s, y + off + s], fill=255)
                    else:
                        _draw_module(md, style, x + off, y + off, s)

    # 2. 定位图案遮罩
    eye_mask = Image.new("L", (canvas, canvas), 0)
    ed = ImageDraw.Draw(eye_mask)
    if eye_style == "auto":
        eye_style = "square" if style in ("square", "vbar", "hbar", "cross") else "rounded"
    for row, col in eyes:
        _draw_eye(ed, eye_style, (col + quiet) * scale, (row + quiet) * scale, scale)

    # 3. 合成颜色
    bg_rgba = (0, 0, 0, 0) if transparent else _hex_to_rgb(bg) + (255,)
    result = Image.new("RGBA", (canvas, canvas), bg_rgba)

    color1 = _hex_to_rgb(fg)
    if gradient and gradient != "none" and fg2:
        color2 = _hex_to_rgb(fg2)
        fg_layer = _gradient_image((canvas, canvas), color1, color2, gradient).convert("RGBA")
    else:
        fg_layer = Image.new("RGBA", (canvas, canvas), color1 + (255,))

    result = Image.composite(fg_layer, result, data_mask)

    if eye_color:
        eye_layer = Image.new("RGBA", (canvas, canvas), _hex_to_rgb(eye_color) + (255,))
        result = Image.composite(eye_layer, result, eye_mask)
    else:
        result = Image.composite(fg_layer, result, eye_mask)

    # 4. 缩放到目标尺寸（抗锯齿）
    if supersample != 1:
        result = result.resize((final_px, final_px), Image.Resampling.LANCZOS)

    # 5. 贴 Logo
    if logo is not None:
        result = _paste_logo(result, logo, logo_ratio, logo_bg, transparent)

    # 6. 补齐到精确的目标尺寸（补的像素并入静区，不影响模块清晰度）
    if target_px and result.size[0] < target_px:
        canvas = Image.new("RGBA", (target_px, target_px), bg_rgba)
        offset = ((target_px - result.size[0]) // 2, (target_px - result.size[1]) // 2)
        canvas.paste(result, offset, result)
        result = canvas

    return result


def _paste_logo(canvas: Image.Image, logo: Image.Image, ratio: float,
                logo_bg: str, transparent: bool) -> Image.Image:
    width = canvas.size[0]
    target = max(16, int(width * ratio))
    logo = logo.convert("RGBA")
    # 等比缩放
    scale = target / max(logo.size)
    new_size = (max(1, int(logo.size[0] * scale)), max(1, int(logo.size[1] * scale)))
    logo = logo.resize(new_size, Image.Resampling.LANCZOS)

    pad = max(2, int(target * 0.09))
    card_size = max(new_size) + pad * 2
    card = Image.new("RGBA", (card_size, card_size), (0, 0, 0, 0))
    if not transparent:
        ImageDraw.Draw(card).rounded_rectangle(
            [0, 0, card_size - 1, card_size - 1],
            radius=max(3, int(card_size * 0.14)),
            fill=_hex_to_rgb(logo_bg) + (255,))
    else:
        ImageDraw.Draw(card).rounded_rectangle(
            [0, 0, card_size - 1, card_size - 1],
            radius=max(3, int(card_size * 0.14)),
            fill=(255, 255, 255, 255))

    logo = _rounded_logo(logo, 0.16)
    card.paste(logo, ((card_size - new_size[0]) // 2, (card_size - new_size[1]) // 2), logo)

    pos = ((width - card_size) // 2, (canvas.size[1] - card_size) // 2)
    canvas.paste(card, pos, card)
    return canvas


def preview_size(matrix, max_px: int = 380, quiet: int = 4) -> int:
    """按可用宽度挑一个整数模块像素，保证预览清晰不模糊。"""
    size = len(matrix) + quiet * 2
    px = max(2, max_px // size)
    return px * size

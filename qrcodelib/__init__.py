# -*- coding: utf-8 -*-
"""qrcodelib —— 美观二维码工具箱的库代码。

- qr_core   二维码编码核心（纯标准库，版本 1-40、L/M/Q/H、ECI）
- qr_render 模块矩阵渲染（形状 / 配色 / 渐变 / Logo）
- qr_parse  矩阵反向解析，用于自检
"""

from . import qr_core, qr_parse, qr_render

__all__ = ["qr_core", "qr_render", "qr_parse"]
__version__ = "1.0.0"

# -*- coding: utf-8 -*-
"""样式自检：每种模块形状 / 配色都要能被解码器读出来。

用法：python tests/test_styles.py
退出码 0 表示全部通过；没装 pyzbar 时跳过并返回 0。
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import qr_core  # noqa: E402
import qr_render  # noqa: E402

try:
    from PIL import Image, ImageDraw
    from pyzbar.pyzbar import decode as zbar_decode
    HAS_DECODER = True
except Exception:  # noqa: BLE001
    HAS_DECODER = False

SAMPLES = [
    "https://example.com/二维码工具",
    "Hello QR 12345",
    "WIFI:T:WPA;S:MyNet;P:12345678;;",
]

MAX_TRIES = 4


def decode(image):
    """透明背景要垫白底，否则转灰度后变成黑底黑码。"""
    if image.mode == "RGBA":
        backdrop = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(backdrop, image)
    results = zbar_decode(image.convert("L"))
    return results[0].data.decode("utf-8", "replace") if results else None


def best_variant(text: str, ec: str, **render_kwargs):
    """按惩罚顺序尝试掩码，返回 (变体, 尝试次数, 是否成功)。"""
    variants = qr_core.encode_variants(text, ec=ec)
    for index, variant in enumerate(variants[:MAX_TRIES]):
        if decode(qr_render.render(variant.matrix, **render_kwargs)) == text:
            return variant, index + 1, True
    return variants[0], MAX_TRIES, False


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    if not HAS_DECODER:
        print("未安装 pyzbar / Pillow，跳过样式解码自检。")
        return 0

    failures = []
    print(f"{'模块形状':<10}{'定位点':<8}{'结果':<6}{'平均尝试':<10}备注")
    for name, style in qr_render.MODULE_STYLES.items():
        for eye_name, eye_style in qr_render.EYE_STYLES.items():
            attempts, bad = [], []
            for text in SAMPLES:
                variant, tries, ok = best_variant(text, "M", style=style,
                                                  eye_style=eye_style, module_px=8)
                attempts.append(tries)
                if not ok:
                    bad.append(f"v{variant.version}")
            average = sum(attempts) / len(attempts)
            if bad:
                failures.append(f"{name}/{eye_name}: {','.join(bad)}")
            print(f"{name:<10}{eye_name:<8}{'OK' if not bad else 'FAIL':<6}{average:<10.1f}{','.join(bad)}")

    print("\n--- 渐变 / 透明 / Logo ---")
    logo = Image.new("RGB", (120, 120), (230, 60, 60))
    ImageDraw.Draw(logo).ellipse([30, 30, 90, 90], fill=(255, 255, 255))
    extras = [
        ("线性渐变", dict(gradient="linear", fg="#1B4F72", fg2="#E74C3C")),
        ("径向渐变", dict(gradient="radial", fg="#0B5345", fg2="#F1C40F")),
        ("中心 Logo", dict(logo=logo, logo_ratio=0.2)),
        ("透明背景", dict(transparent=True, fg="#000000")),
        ("定位点异色", dict(eye_color="#8E44AD")),
        ("小填充比例", dict(style="dot", module_ratio=0.7)),
    ]
    for label, kwargs in extras:
        text = SAMPLES[0]
        _variant, tries, ok = best_variant(text, "H", module_px=8, **kwargs)
        if not ok:
            failures.append(f"{label}: 解码失败")
        print(f"{label:<10}{'OK' if ok else 'FAIL':<6}尝试 {tries} 次")

    print("\n--- 输出尺寸 ---")
    code = qr_core.encode(SAMPLES[0], ec="M")
    for target in (256, 512, 1024):
        image = qr_render.render(code.matrix, target_px=target)
        if image.size[0] != target:
            failures.append(f"目标 {target}px 实际 {image.size[0]}px")
        print(f"  目标 {target}px -> 实际 {image.size[0]}px")

    print("\n结果:", "全部通过" if not failures else f"{len(failures)} 项失败")
    for item in failures:
        print("  ", item)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())

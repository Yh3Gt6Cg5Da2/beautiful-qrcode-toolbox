# -*- coding: utf-8 -*-
"""核心自检：容量表、几何、40 版本 × 4 纠错级别的逐字节还原。

用法：python tests/test_core.py
退出码 0 表示全部通过。
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import qr_core  # noqa: E402
import qr_parse  # noqa: E402

try:  # 解码器相关的检查是可选的
    from pyzbar.pyzbar import decode as zbar_decode
    HAS_ZBAR = True
except Exception:  # noqa: BLE001
    zbar_decode = None
    HAS_ZBAR = False

# 官方码字总数（版本 1..40）
OFFICIAL_TOTAL = [
    26, 44, 70, 100, 134, 172, 196, 242, 292, 346,
    404, 466, 532, 581, 655, 733, 815, 901, 991, 1085,
    1156, 1258, 1364, 1474, 1588, 1706, 1828, 1921, 2051, 2185,
    2323, 2465, 2611, 2761, 2876, 3034, 3196, 3362, 3532, 3706,
]

# 官方数据码字数
OFFICIAL_DATA = {
    "L": [19, 34, 55, 80, 108, 136, 156, 194, 232, 274, 324, 370, 428, 461,
          523, 589, 647, 721, 795, 861, 932, 1006, 1094, 1174, 1276, 1370,
          1468, 1531, 1631, 1735, 1843, 1955, 2071, 2191, 2306, 2434, 2566,
          2702, 2812, 2956],
    "M": [16, 28, 44, 64, 86, 108, 124, 154, 182, 216, 254, 290, 334, 365,
          415, 453, 507, 563, 627, 669, 714, 782, 860, 914, 1000, 1062,
          1128, 1193, 1267, 1373, 1455, 1541, 1631, 1725, 1812, 1914, 1992,
          2102, 2216, 2334],
    "Q": [13, 22, 34, 48, 62, 76, 88, 110, 132, 154, 180, 206, 244, 261,
          295, 325, 367, 397, 445, 485, 512, 568, 614, 664, 718, 754, 808,
          871, 911, 985, 1033, 1115, 1171, 1231, 1286, 1354, 1426, 1502,
          1582, 1666],
    "H": [9, 16, 26, 36, 46, 60, 66, 86, 100, 122, 140, 158, 180, 197, 223,
          253, 283, 313, 341, 385, 406, 442, 464, 514, 538, 596, 628, 661,
          701, 745, 793, 845, 901, 961, 986, 1054, 1096, 1142, 1222, 1276],
}

SAMPLES = [
    "Hello, QR!",
    "1234567890",
    "https://example.com/path?query=1&x=中文",
    "中文测试：二维码生成与识别",
    "0123456789" * 30,
    "A" * 100 + "b" * 100,
    "a" * 2953,
    "🙂 emoji 也支持 🙂",
    "WIFI:T:WPA;S:MyNet;P:12345678;;",
    "BEGIN:VCARD\nVERSION:3.0\nFN:张三\nTEL:13800138000\nEND:VCARD",
]


def check_tables() -> list[str]:
    """容量表必须与官方码字表完全一致。"""
    problems = []
    for version in range(1, 41):
        got = qr_core.total_codewords(version)
        if got != OFFICIAL_TOTAL[version - 1]:
            problems.append(f"v{version} 码字总数 {got} != {OFFICIAL_TOTAL[version - 1]}")
        for ec in qr_core.EC_LEVELS:
            got = qr_core.data_codewords(version, ec)
            want = OFFICIAL_DATA[ec][version - 1]
            if got != want:
                problems.append(f"v{version}-{ec} 数据码字 {got} != {want}")
    return problems


def check_alignment() -> list[str]:
    expected = {
        2: [6, 18], 7: [6, 22, 38], 14: [6, 26, 46, 66], 21: [6, 28, 50, 72, 94],
        22: [6, 26, 50, 74, 98], 32: [6, 34, 60, 86, 112, 138],
        36: [6, 24, 50, 76, 102, 128, 154], 39: [6, 26, 54, 82, 110, 138, 166],
        40: [6, 30, 58, 86, 114, 142, 170],
    }
    return [f"v{v} 对齐坐标 {qr_core.alignment_positions(v)} != {want}"
            for v, want in expected.items() if qr_core.alignment_positions(v) != want]


def max_byte_len(version: int, ec: str) -> int:
    group = qr_core._version_group(version)
    bits = qr_core.data_capacity_bits(version, ec) - 4 - qr_core._CHAR_COUNT_BITS[qr_core.MODE_BYTE][group]
    return max(0, bits // 8)


def check_all_versions() -> list[str]:
    """占满容量的内容，逐个版本 / 纠错级别做精确还原。"""
    failures = []
    for version in range(1, 41):
        for ec in qr_core.EC_LEVELS:
            payload = "a" * max_byte_len(version, ec)
            try:
                code = qr_core.encode(payload, ec=ec, version=version)
            except Exception as exc:  # noqa: BLE001
                failures.append(f"v{version}-{ec} 编码异常: {exc}")
                continue
            parsed = qr_parse.decode_matrix(code.matrix)
            got = parsed["text_bytes"].decode("utf-8", "replace")
            if not parsed["valid"]:
                failures.append(f"v{version}-{ec} 码字校验失败 {parsed['bad_blocks']}")
            elif got != payload:
                failures.append(f"v{version}-{ec} 还原不一致")
    return failures


def check_samples() -> list[str]:
    failures = []
    for text in SAMPLES:
        for ec in qr_core.EC_LEVELS:
            try:
                code = qr_core.encode(text, ec=ec)
            except ValueError:
                if len(text.encode("utf-8")) > 1273:
                    continue  # 高纠错级别放不下属正常
                failures.append(f"{text[:10]!r}-{ec} 编码失败")
                continue
            parsed = qr_parse.decode_matrix(code.matrix)
            if parsed["text_bytes"] != text.encode("utf-8"):
                failures.append(f"{text[:10]!r}-{ec} 还原不一致")
    return failures


def check_decoder_readability() -> str:
    """可选：统计解码器（zbar）可读性。"""
    if not HAS_ZBAR:
        return "跳过（未安装 pyzbar）"
    try:
        import numpy as np
        from PIL import Image
    except Exception:  # noqa: BLE001
        return "跳过（缺少 Pillow / numpy）"

    def render(matrix, scale=5, quiet=4):
        size = len(matrix)
        total = (size + quiet * 2) * scale
        arr = np.full((total, total), 255, dtype=np.uint8)
        for row in range(size):
            for col in range(size):
                if matrix[row][col]:
                    arr[(row + quiet) * scale:(row + quiet + 1) * scale,
                        (col + quiet) * scale:(col + quiet + 1) * scale] = 0
        return Image.fromarray(arr)

    def zbar_text(img):
        res = zbar_decode(img.convert("L"))
        return res[0].data.decode("utf-8", "replace") if res else None

    total = default_ok = any_ok = 0
    for text in SAMPLES[:8]:
        for ec in ("L", "M", "Q", "H"):
            try:
                variants = qr_core.encode_variants(text, ec=ec)
            except ValueError:
                continue
            total += 1
            if zbar_text(render(variants[0].matrix)) == text:
                default_ok += 1
            if any(zbar_text(render(v.matrix)) == text for v in variants):
                any_ok += 1
    return f"默认掩码可读 {default_ok}/{total}，换掩码后 {any_ok}/{total}"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    problems = []
    print("=" * 64)
    print("1. 容量表核对（对照官方码字表）")
    result = check_tables()
    problems += result
    print("   OK" if not result else "\n".join("   " + r for r in result))

    print("2. 对齐图案坐标")
    result = check_alignment()
    problems += result
    print("   OK" if not result else "\n".join("   " + r for r in result))

    print("3. 40 版本 × 4 纠错级别 = 160 组合精确还原")
    result = check_all_versions()
    problems += result
    print("   OK 全部通过" if not result else "\n".join("   " + r for r in result))

    print("4. 多语种 / 边界长度样例还原")
    result = check_samples()
    problems += result
    print("   OK 全部通过" if not result else "\n".join("   " + r for r in result))

    print("5. 本地解码器可读性统计")
    print("  ", check_decoder_readability())

    print("=" * 64)
    print("结果:", "全部通过" if not problems else f"{len(problems)} 项失败")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())

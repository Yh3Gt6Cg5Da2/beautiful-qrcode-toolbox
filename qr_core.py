# -*- coding: utf-8 -*-
"""
qr_core —— 纯 Python 实现的二维码编码核心，仅依赖标准库。

之所以自带编码器：本机无法联网安装 qrcode / segno 等库，而二维码编码规则
（ISO/IEC 18004）本身是公开且有限的，自己实现即可离线运行。

对外接口：
    code = encode("你好", ec="M")        # 自动选择版本与掩码
    code.matrix      -> list[list[int]]  # 1=深色, 0=浅色, 索引 [row][col]
    code.size        -> 模块边长（21..177）
    code.version     -> 1..40
    code.ec          -> "L"/"M"/"Q"/"H"
    code.mask        -> 0..7

支持的编码模式：数字 / 字母数字 / 字节（UTF-8）。
"""

from __future__ import annotations

import math

# ---------------------------------------------------------------------------
# 纠错级别
# ---------------------------------------------------------------------------

EC_LEVELS = ("L", "M", "Q", "H")

# 格式信息中的纠错级别编码
_ECL_FORMAT_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}

# 每个纠错级别可纠错的码字比例（仅用于提示信息）
EC_RATIO = {"L": 0.07, "M": 0.15, "Q": 0.25, "H": 0.30}

# 每块纠错码字数，索引 [纠错级别][版本]；版本 0 占位不用
_ECC_PER_BLOCK = {
    "L": (-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22,
          24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30,
          30, 30, 30, 30, 30, 30, 30, 30, 30),
    "M": (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24,
          28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28,
          28, 28, 28, 28, 28, 28, 28, 28, 28),
    "Q": (-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30,
          24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30,
          30, 30, 30, 30, 30, 30, 30, 30, 30),
    "H": (-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24,
          30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30,
          30, 30, 30, 30, 30, 30, 30, 30, 30),
}

# 纠错块数量，索引 [纠错级别][版本]
_NUM_BLOCKS = {
    "L": (-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7,
          8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20,
          21, 22, 24, 25),
    "M": (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14,
          16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40,
          43, 45, 47, 49),
    "Q": (-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18,
          21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53,
          56, 59, 62, 65, 68),
    "H": (-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21,
          25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63,
          66, 70, 74, 77, 81),
}

# 编码模式标识与每段字符计数位数（按版本区间：1-9, 10-26, 27-40）
MODE_NUMERIC = 1
MODE_ALNUM = 2
MODE_BYTE = 4
MODE_ECI = 7

ECI_UTF8 = 26

_CHAR_COUNT_BITS = {
    MODE_NUMERIC: (10, 12, 14),
    MODE_ALNUM: (9, 11, 13),
    MODE_BYTE: (8, 16, 16),
}

_ALNUM_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


# ---------------------------------------------------------------------------
# 基础几何：容量、对齐图案
# ---------------------------------------------------------------------------

def _num_raw_data_modules(version: int) -> int:
    """版本 v 中可用于数据的模块总数（扣除全部功能图案）。"""
    result = (16 * version + 128) * version + 64
    if version >= 2:
        num_align = version // 7 + 2
        result -= (25 * num_align - 10) * num_align - 55
        if version >= 7:
            result -= 36  # 版本信息区
    return result


def total_codewords(version: int) -> int:
    """版本 v 的码字总数（含纠错码字）。"""
    return _num_raw_data_modules(version) // 8


def _version_group(version: int) -> int:
    """0: 版本 1-9, 1: 版本 10-26, 2: 版本 27-40。"""
    if version <= 9:
        return 0
    if version <= 26:
        return 1
    return 2


def ecc_per_block(version: int, ec: str) -> int:
    return _ECC_PER_BLOCK[ec][version]


def num_blocks(version: int, ec: str) -> int:
    return _NUM_BLOCKS[ec][version]


def data_codewords(version: int, ec: str) -> int:
    """该版本 / 纠错级别下可用的数据码字数。"""
    return total_codewords(version) - ecc_per_block(version, ec) * num_blocks(version, ec)


def data_capacity_bits(version: int, ec: str) -> int:
    return data_codewords(version, ec) * 8


def alignment_positions(version: int) -> list[int]:
    """对齐图案中心坐标集合（版本 1 没有对齐图案）。"""
    if version == 1:
        return []
    num_align = version // 7 + 2
    if version == 32:
        step = 26  # 版本 32 是唯一间距不规则的特例
    else:
        step = int(math.ceil((version * 4 + 4) / (num_align * 2 - 2))) * 2
    positions = []
    pos = version * 4 + 10
    for _ in range(num_align - 1):
        positions.insert(0, pos)
        pos -= step
    positions.insert(0, 6)
    return positions


# ---------------------------------------------------------------------------
# 比特缓冲与数据码字生成
# ---------------------------------------------------------------------------

class _BitBuffer:
    """按位写入的简单缓冲，最高位先入。"""

    def __init__(self) -> None:
        self.bits: list[int] = []

    def append(self, value: int, length: int) -> None:
        if length < 0 or value >> length:
            raise ValueError(f"数值 {value} 超出 {length} 位可表示范围")
        for i in reversed(range(length)):
            self.bits.append((value >> i) & 1)

    def __len__(self) -> int:
        return len(self.bits)


def _pick_mode(data: bytes, text: str) -> int:
    """为整段内容选择最省空间的模式。"""
    if text.isdigit() and text.isascii():
        return MODE_NUMERIC
    if all(ch in _ALNUM_CHARSET for ch in text) and text.isascii():
        return MODE_ALNUM
    return MODE_BYTE


def _payload_bits(text: str, mode: int) -> list[tuple[int, int]]:
    """返回 [(数值, 位宽), ...] 形式的段内容。"""
    out: list[tuple[int, int]] = []
    if mode == MODE_NUMERIC:
        for i in range(0, len(text), 3):
            chunk = text[i:i + 3]
            out.append((int(chunk), {1: 4, 2: 7, 3: 10}[len(chunk)]))
    elif mode == MODE_ALNUM:
        for i in range(0, len(text) - 1, 2):
            a = _ALNUM_CHARSET.index(text[i])
            b = _ALNUM_CHARSET.index(text[i + 1])
            out.append((a * 45 + b, 11))
        if len(text) % 2:
            out.append((_ALNUM_CHARSET.index(text[-1]), 6))
    else:
        for byte in text.encode("utf-8"):
            out.append((byte, 8))
    return out


def _char_count(text: str, mode: int) -> int:
    """字节模式按 UTF-8 字节数计数，其余按字符数。"""
    if mode == MODE_BYTE:
        return len(text.encode("utf-8"))
    return len(text)


def _segment_bit_length(text: str, mode: int, version: int, eci: bool = False) -> int:
    group = _version_group(version)
    length = 4 + _CHAR_COUNT_BITS[mode][group] + sum(n for _, n in _payload_bits(text, mode))
    if eci:
        length += 12  # ECI 模式标识 4 位 + UTF-8 指示符 8 位
    return length


def _rs_divisor(degree: int) -> list[int]:
    """GF(256) 上的生成多项式系数（不含最高次项）。"""
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data: list[int], divisor: list[int]) -> list[int]:
    """计算纠错码字。"""
    result = [0] * len(divisor)
    for byte in data:
        factor = byte ^ result[0]
        result = result[1:] + [0]
        for i, coef in enumerate(divisor):
            result[i] ^= _gf_mul(coef, factor)
    return result


def _gf_mul(x: int, y: int) -> int:
    """GF(256) 乘法，本原多项式 0x11D。"""
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z & 0xFF


def _make_data_codewords(text: str, mode: int, version: int, ec: str,
                         eci: bool = False) -> list[int]:
    """生成最终交织前的数据码字序列。"""
    group = _version_group(version)
    capacity = data_capacity_bits(version, ec)

    buf = _BitBuffer()
    if eci:
        # 显式声明 UTF-8，避免部分解码器猜错字符集
        buf.append(MODE_ECI, 4)
        buf.append(ECI_UTF8, 8)
    buf.append(mode, 4)
    buf.append(_char_count(text, mode), _CHAR_COUNT_BITS[mode][group])
    for value, length in _payload_bits(text, mode):
        buf.append(value, length)

    if len(buf) > capacity:
        raise ValueError(f"内容超出容量（版本 {version}-{ec}）")

    # 结束符
    buf.append(0, min(4, capacity - len(buf)))
    # 补齐到整字节
    buf.append(0, (-len(buf)) % 8)
    assert len(buf) == capacity // 8 * 8 or len(buf) <= capacity

    # 转成码字
    codewords = []
    for i in range(0, len(buf.bits), 8):
        byte = 0
        for bit in buf.bits[i:i + 8]:
            byte = (byte << 1) | bit
        codewords.append(byte)

    # 填充码字 0xEC / 0x11 交替
    pad = 0xEC
    while len(codewords) < data_codewords(version, ec):
        codewords.append(pad)
        pad ^= 0xEC ^ 0x11
    return codewords


def _interleave(codewords: list[int], version: int, ec: str) -> list[int]:
    """按标准把数据与纠错码字拆块并交织。"""
    num_blocks_ = num_blocks(version, ec)
    ec_len = ecc_per_block(version, ec)
    raw_total = total_codewords(version)
    num_short = num_blocks_ - raw_total % num_blocks_
    short_len = raw_total // num_blocks_

    divisor = _rs_divisor(ec_len)
    blocks: list[list[int]] = []
    eccs: list[list[int]] = []
    k = 0
    for i in range(num_blocks_):
        length = short_len - ec_len + (0 if i < num_short else 1)
        chunk = codewords[k:k + length]
        k += length
        blocks.append(chunk)
        eccs.append(_rs_remainder(chunk, divisor))

    result: list[int] = []
    for i in range(short_len - ec_len + 1):
        for block in blocks:
            if i < len(block):
                result.append(block[i])
    for i in range(ec_len):
        for ecc in eccs:
            result.append(ecc[i])
    return result


# ---------------------------------------------------------------------------
# 矩阵绘制
# ---------------------------------------------------------------------------

def _build_base(version: int) -> tuple[list[list[int | None]], list[list[bool]]]:
    """铺设功能图案，返回 (模块矩阵, 功能模块标记)。"""
    size = version * 4 + 17
    modules: list[list[int | None]] = [[None] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_module(row: int, col: int, dark: int, function: bool = True) -> None:
        modules[row][col] = dark
        if function:
            is_func[row][col] = True

    # 定位图案（含 1 模块宽的分隔符）
    for row, col, dark in _finder_patterns(size):
        set_module(row, col, dark)

    # 对齐图案
    centers = alignment_positions(version)
    for i, row in enumerate(centers):
        for j, col in enumerate(centers):
            # 跳过与定位图案重叠的三个角
            if (i == 0 and j == 0) or (i == 0 and j == len(centers) - 1) or (i == len(centers) - 1 and j == 0):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dist = max(abs(dr), abs(dc))
                    set_module(row + dr, col + dc, 1 if dist != 1 else 0)

    # 时序图案
    for i in range(size):
        if not is_func[6][i]:
            set_module(6, i, 1 if i % 2 == 0 else 0)
        if not is_func[i][6]:
            set_module(i, 6, 1 if i % 2 == 0 else 0)

    # 预留格式信息区域（稍后写入）
    for i in range(9):
        if modules[8][i] is None:
            set_module(8, i, 0)
        if modules[i][8] is None:
            set_module(i, 8, 0)
    for i in range(8):
        if modules[8][size - 1 - i] is None:
            set_module(8, size - 1 - i, 0)
        if modules[size - 1 - i][8] is None:
            set_module(size - 1 - i, 8, 0)

    # 固定深色模块
    set_module(size - 8, 8, 1)

    # 版本信息区域（版本 >= 7）
    if version >= 7:
        for i in range(18):
            a = size - 11 + i % 3
            b = i // 3
            set_module(b, a, 0)
            set_module(a, b, 0)

    return modules, is_func


def _finder_patterns(size: int):
    """生成三个定位图案与分隔符的 (row, col, dark) 序列。"""
    corners = ((0, 0), (0, size - 7), (size - 7, 0))
    for base_row, base_col in corners:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                row = base_row + dr
                col = base_col + dc
                if not (0 <= row < size and 0 <= col < size):
                    continue
                within = 0 <= dr <= 6 and 0 <= dc <= 6
                if not within:
                    yield row, col, 0  # 分隔符
                    continue
                dist = max(abs(dr - 3), abs(dc - 3))
                yield row, col, 1 if dist != 2 else 0


def _draw_codewords(modules: list[list[int | None]], is_func: list[list[bool]],
                    bits: list[int], version: int) -> None:
    size = version * 4 + 17
    index = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in (0, 1):
                col = right - j
                upward = ((right + 1) & 2) == 0
                row = (size - 1 - vert) if upward else vert
                if not is_func[row][col] and modules[row][col] is None:
                    bit = bits[index] if index < len(bits) else 0
                    modules[row][col] = bit
                    index += 1
        right -= 2


def _mask_bit(mask: int, row: int, col: int) -> bool:
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    if mask == 7:
        return ((row + col) % 2 + (row * col) % 3) % 2 == 0
    raise ValueError("掩码编号必须是 0-7")


def _format_bits(ec: str, mask: int) -> int:
    """15 位格式信息（BCH + 固定掩码）。"""
    data = (_ECL_FORMAT_BITS[ec] << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    """18 位版本信息（仅版本 >= 7）。"""
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | rem


def _write_format_info(modules: list[list[int]], ec: str, mask: int) -> None:
    size = len(modules)
    bits = _format_bits(ec, mask)

    def bit(i: int) -> int:
        return (bits >> i) & 1

    # 左上角副本
    for i in range(6):
        modules[8][i] = bit(i)
    modules[8][7] = bit(6)
    modules[8][8] = bit(7)
    modules[7][8] = bit(8)
    for i in range(9, 15):
        modules[14 - i][8] = bit(i)

    # 右上横向副本：行 8，列 size-1 .. size-8
    for i in range(8):
        modules[8][size - 1 - i] = bit(i)
    # 左下纵向副本：列 8，行 size-7 .. size-1
    for i in range(8, 15):
        modules[size - 15 + i][8] = bit(i)

    modules[size - 8][8] = 1  # 固定深色模块


def _write_version_info(modules: list[list[int]], version: int) -> None:
    if version < 7:
        return
    size = len(modules)
    bits = _version_bits(version)
    for i in range(18):
        value = (bits >> i) & 1
        a = size - 11 + i % 3
        b = i // 3
        modules[b][a] = value
        modules[a][b] = value


def _penalty(modules: list[list[int]]) -> int:
    size = len(modules)
    score = 0

    # 规则 1：同色连续 5 个以上
    for lines in (modules, list(zip(*modules))):
        for line in lines:
            run_value = line[0]
            run_len = 1
            for value in line[1:]:
                if value == run_value:
                    run_len += 1
                else:
                    if run_len >= 5:
                        score += 3 + (run_len - 5)
                    run_value = value
                    run_len = 1
            if run_len >= 5:
                score += 3 + (run_len - 5)

    # 规则 2：2x2 同色块
    for row in range(size - 1):
        for col in range(size - 1):
            v = modules[row][col]
            if v == modules[row][col + 1] == modules[row + 1][col] == modules[row + 1][col + 1]:
                score += 3

    # 规则 3：类定位图案 1:1:3:1:1
    pattern_a = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    pattern_b = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for lines in (modules, list(zip(*modules))):
        for line in lines:
            line = list(line)
            for start in range(size - 10):
                window = tuple(line[start:start + 11])
                if window == pattern_a or window == pattern_b:
                    score += 40

    # 规则 4：深色比例偏离 50%
    dark = sum(sum(row) for row in modules)
    total = size * size
    score += 10 * (abs(dark * 20 - total * 10) // total)

    return score


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------

class QRCode:
    """编码完成的二维码。"""

    __slots__ = ("matrix", "version", "ec", "mask", "mode", "text")

    def __init__(self, matrix, version, ec, mask, mode, text):
        self.matrix = matrix
        self.version = version
        self.ec = ec
        self.mask = mask
        self.mode = mode
        self.text = text

    @property
    def size(self) -> int:
        return len(self.matrix)

    def rows(self) -> list[str]:
        """便于调试的文本表示。"""
        return ["".join("██" if v else "  " for v in row) for row in self.matrix]

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<QRCode v{self.version}-{self.ec} size={self.size} mask={self.mask}>"


_MODE_NAMES = {MODE_NUMERIC: "numeric", MODE_ALNUM: "alnum", MODE_BYTE: "byte"}


def best_version(text: str, ec: str = "M", eci: bool = False) -> int:
    """能满足内容的最小版本；内容过长时抛 ValueError。"""
    mode = _pick_mode(text.encode("utf-8"), text)
    for version in range(1, 41):
        if _segment_bit_length(text, mode, version, eci) <= data_capacity_bits(version, ec):
            return version
    raise ValueError("内容过长，超出二维码最大容量（约 2953 字节）")


def capacity_chars(ec: str = "M", version: int = 40) -> int:
    """给定版本 / 纠错级别下的字节容量（UTF-8 字符数约等于字节数）。"""
    bits = data_capacity_bits(version, ec) - 4 - _CHAR_COUNT_BITS[MODE_BYTE][_version_group(version)]
    return max(0, bits // 8)


def _prepare(text: str, ec: str, version: int | None, eci: str | bool):
    """公共预处理：确定模式、版本、纠错级别与实际使用的 ECI 开关。"""
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")
    if not text:
        raise ValueError("内容不能为空")
    ec = ec.upper()
    if ec not in EC_LEVELS:
        raise ValueError(f"纠错级别必须是 {EC_LEVELS} 之一")
    if version is not None and not 1 <= version <= 40:
        raise ValueError("版本必须在 1-40 之间")

    mode = _pick_mode(text.encode("utf-8"), text)
    use_eci = (not text.isascii()) if eci == "auto" else bool(eci)

    if version is None:
        version = best_version(text, ec, use_eci)
    elif _segment_bit_length(text, mode, version, use_eci) > data_capacity_bits(version, ec):
        raise ValueError(f"内容放不进版本 {version}-{ec}，请增大版本或降低纠错级别")

    return mode, ec, version, use_eci


def _base_modules(text: str, mode: int, version: int, ec: str, use_eci: bool):
    """铺设功能图案并写入数据，返回 (模块矩阵, 功能标记, 数据区坐标)。"""
    codewords = _make_data_codewords(text, mode, version, ec, use_eci)
    bits = _interleave(codewords, version, ec)

    stream: list[int] = []
    for byte in bits:
        for i in reversed(range(8)):
            stream.append((byte >> i) & 1)

    modules, is_func = _build_base(version)
    _draw_codewords(modules, is_func, stream, version)
    data_positions = [(row, col) for row in range(len(modules))
                      for col in range(len(modules)) if not is_func[row][col]]
    return modules, data_positions


def encode_variants(text: str, ec: str = "M", version: int | None = None,
                    eci: str | bool = "auto", boost_ec: bool = False) -> list[QRCode]:
    """返回 8 种掩码的编码结果，按惩罚分数从优到劣排序。

    若某种掩码在本地解码器上读不出来，可以按顺序换用下一种。
    """
    mode, ec, version, use_eci = _prepare(text, ec, version, eci)
    if boost_ec:
        for candidate in ("H", "Q", "M"):
            if EC_LEVELS.index(candidate) > EC_LEVELS.index(ec):
                if _segment_bit_length(text, mode, version, use_eci) <= data_capacity_bits(version, candidate):
                    ec = candidate
                    break

    modules, data_positions = _base_modules(text, mode, version, ec, use_eci)

    results: list[tuple[int, int, list[list[int]]]] = []
    for mask in range(8):
        trial = [row[:] for row in modules]
        for row, col in data_positions:
            if _mask_bit(mask, row, col):
                trial[row][col] ^= 1
        _write_format_info(trial, ec, mask)
        _write_version_info(trial, version)
        score = _penalty(trial)
        results.append((score, mask, [[1 if v else 0 for v in row] for row in trial]))

    results.sort(key=lambda item: item[0])
    return [QRCode(matrix, version, ec, mask, _MODE_NAMES[mode], text)
            for _score, mask, matrix in results]


def encode(text: str, ec: str = "M", version: int | None = None,
           mask: int | None = None, boost_ec: bool = False,
           eci: str | bool = "auto") -> QRCode:
    """把文本编码成二维码矩阵。

    text     : 待编码文本（按 UTF-8 编码）
    ec       : 纠错级别 L/M/Q/H
    version  : 强制版本（1-40），None 表示自动选择最小版本
    mask     : 强制掩码（0-7），None 表示按惩罚分数自动选择
    boost_ec : 自动选择版本后，尝试在不增大版本的前提下提升纠错级别
    eci      : "auto"（含非 ASCII 时启用）/ True / False
               启用后写入 ECI 26，显式声明 UTF-8，可避免解码器猜错字符集
    """
    if mask is not None:
        if not 0 <= mask <= 7:
            raise ValueError("掩码必须是 0-7")
        mode, ec, version, use_eci = _prepare(text, ec, version, eci)
        if boost_ec:
            for candidate in ("H", "Q", "M"):
                if EC_LEVELS.index(candidate) > EC_LEVELS.index(ec):
                    if _segment_bit_length(text, mode, version, use_eci) <= data_capacity_bits(version, candidate):
                        ec = candidate
                        break
        modules, data_positions = _base_modules(text, mode, version, ec, use_eci)
        trial = [row[:] for row in modules]
        for row, col in data_positions:
            if _mask_bit(mask, row, col):
                trial[row][col] ^= 1
        _write_format_info(trial, ec, mask)
        _write_version_info(trial, version)
        matrix = [[1 if v else 0 for v in row] for row in trial]
        return QRCode(matrix, version, ec, mask, _MODE_NAMES[mode], text)

    return encode_variants(text, ec=ec, version=version, eci=eci, boost_ec=boost_ec)[0]

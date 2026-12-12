# -*- coding: utf-8 -*-
"""
qr_parse —— 纯 Python 的二维码“矩阵 → 文本”解析器，用于校验编码结果。

它与 qr_core 走同一套规范但独立实现关键步骤：
  * 独立铺设功能图案位置（用于定位数据区）
  * 独立解析两份格式信息并做 BCH 校验
  * 独立去掩码、读取码字、去交织
  * 用 RS 伴随式判断码字是否合法（全 0 即无错）
支持 ECI 26、数字 / 字母数字 / 字节模式。
"""

from __future__ import annotations

from . import qr_core

_ECL_LOOKUP = {1: "L", 0: "M", 3: "Q", 2: "H"}


def _gf_exp() -> list[int]:
    table = [1] * 256
    for i in range(1, 255):
        table[i] = qr_core._gf_mul(table[i - 1], 2)
    return table


_EXP = _gf_exp()


def function_map(version: int) -> list[list[bool]]:
    """独立计算哪些模块属于功能图案（不依赖 qr_core 的绘制代码）。"""
    size = version * 4 + 17
    grid = [[False] * size for _ in range(size)]

    # 三个定位图案 + 分隔符 + 格式信息区
    for row in range(size):
        for col in range(size):
            if (row < 9 and col < 9) or (row < 9 and col >= size - 8) or (row >= size - 8 and col < 9):
                grid[row][col] = True
            elif row == 6 or col == 6:
                grid[row][col] = True

    # 版本信息区（版本 >= 7）：右上 6x3 与左下 3x6
    if version >= 7:
        for i in range(18):
            a = size - 11 + i % 3
            b = i // 3
            grid[b][a] = True
            grid[a][b] = True

    # 对齐图案
    centers = qr_core.alignment_positions(version)
    last = len(centers) - 1
    for i, r in enumerate(centers):
        for j, c in enumerate(centers):
            if (i == 0 and j == 0) or (i == 0 and j == last) or (i == last and j == 0):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    grid[r + dr][c + dc] = True
    return grid


def parse_format(matrix) -> tuple[str, int, int]:
    """返回 (纠错级别, 掩码, BCH 距离)。"""
    size = len(matrix)

    def bits_from(cells):
        value = 0
        for i, (r, c) in enumerate(cells):
            value |= (matrix[r][c] & 1) << i
        return value

    copy1 = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    copy2 = [(8, size - 1 - i) for i in range(8)] + [(size - 15 + i, 8) for i in range(8, 15)]

    best = None
    for cells in (copy1, copy2):
        raw = bits_from(cells) ^ 0x5412
        data = raw >> 10
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        full = (data << 10) | rem
        distance = bin(full ^ raw).count("1")
        if best is None or distance < best[2]:
            best = (_ECL_LOOKUP[(data >> 3) & 0b11], data & 0b111, distance)
    return best


def read_codewords(matrix, mask: int) -> list[int]:
    version = (len(matrix) - 17) // 4
    size = len(matrix)
    grid = function_map(version)
    bits: list[int] = []

    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in (0, 1):
                col = right - j
                upward = ((right + 1) & 2) == 0
                row = (size - 1 - vert) if upward else vert
                if not grid[row][col]:
                    value = matrix[row][col]
                    if qr_core._mask_bit(mask, row, col):
                        value ^= 1
                    bits.append(value & 1)
        right -= 2

    codewords = []
    for i in range(0, len(bits) - 7, 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        codewords.append(byte)
    return codewords


def deinterleave(codewords, version: int, ec: str):
    total = qr_core.total_codewords(version)
    blocks_n = qr_core.num_blocks(version, ec)
    ec_len = qr_core.ecc_per_block(version, ec)
    num_short = blocks_n - total % blocks_n
    short_len = total // blocks_n
    data_lens = [short_len - ec_len + (0 if i < num_short else 1) for i in range(blocks_n)]

    blocks = [[0] * data_lens[i] for i in range(blocks_n)]
    index = 0
    for i in range(max(data_lens)):
        for b in range(blocks_n):
            if i < data_lens[b]:
                blocks[b][i] = codewords[index]
                index += 1
    eccs = [[0] * ec_len for _ in range(blocks_n)]
    for i in range(ec_len):
        for b in range(blocks_n):
            eccs[b][i] = codewords[index]
            index += 1
    return [blocks[b] + eccs[b] for b in range(blocks_n)]


def syndromes(block: list[int], ec_len: int) -> list[int]:
    values = []
    for j in range(ec_len):
        acc = 0
        for k, coef in enumerate(block):
            power = (j * (len(block) - 1 - k)) % 255
            acc ^= qr_core._gf_mul(coef, _EXP[power])
        values.append(acc)
    return values


def _payload_from_bits(bits: list[int], version: int) -> bytes:
    group = qr_core._version_group(version)
    pos = 0

    def take(n: int) -> int:
        nonlocal pos
        value = 0
        for _ in range(n):
            value = (value << 1) | bits[pos]
            pos += 1
        return value

    out = bytearray()
    charset = "utf-8"

    class _OutOfBits(Exception):
        pass

    def take(n: int) -> int:
        nonlocal pos
        if pos + n > len(bits):
            raise _OutOfBits
        value = 0
        for _ in range(n):
            value = (value << 1) | bits[pos]
            pos += 1
        return value

    try:
        while pos + 4 <= len(bits):
            mode = take(4)
            if mode == 0:  # 结束符
                break
            if mode == qr_core.MODE_ECI:
                designator = take(8)
                if designator == 26:
                    charset = "utf-8"
                continue
            if mode == qr_core.MODE_BYTE:
                count = take(qr_core._CHAR_COUNT_BITS[4][group])
                out += bytes(take(8) for _ in range(count))
            elif mode == qr_core.MODE_ALNUM:
                count = take(qr_core._CHAR_COUNT_BITS[2][group])
                text = ""
                for _ in range(count // 2):
                    value = take(11)
                    text += qr_core._ALNUM_CHARSET[value // 45] + qr_core._ALNUM_CHARSET[value % 45]
                if count % 2:
                    text += qr_core._ALNUM_CHARSET[take(6)]
                out += text.encode("ascii")
            elif mode == qr_core.MODE_NUMERIC:
                count = take(qr_core._CHAR_COUNT_BITS[1][group])
                text = ""
                remaining = count
                while remaining > 0:
                    n = min(3, remaining)
                    text += str(take({1: 4, 2: 7, 3: 10}[n])).zfill(n)
                    remaining -= n
                out += text.encode("ascii")
            else:
                break  # 进入填充码字区域，数据段已结束
    except _OutOfBits:
        pass
    return bytes(out)


def decode_matrix(matrix) -> dict:
    """把矩阵解析回文本，返回 {text_bytes, ec, mask, version, valid, ...}。"""
    version = (len(matrix) - 17) // 4
    ec, mask, distance = parse_format(matrix)
    codewords = read_codewords(matrix, mask)
    blocks = deinterleave(codewords, version, ec)
    ec_len = qr_core.ecc_per_block(version, ec)
    bad = [i for i, blk in enumerate(blocks) if any(syndromes(blk, ec_len))]

    data = []
    for block in blocks:
        data.extend(block[:len(block) - ec_len])

    bits = []
    for byte in data:
        for k in range(7, -1, -1):
            bits.append((byte >> k) & 1)

    text_bytes = _payload_from_bits(bits, version)
    return {
        "version": version,
        "ec": ec,
        "mask": mask,
        "format_distance": distance,
        "bad_blocks": bad,
        "valid": not bad and distance <= 3,
        "text_bytes": text_bytes,
    }

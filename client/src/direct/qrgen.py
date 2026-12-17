"""Pure-Python ISO/IEC 18004 QR Code (Byte mode, EC level L, V1-V15) renderer.

Zero third-party dependencies so legacy frozen builds without `segno` still
render crisp, scannable pairing QR codes using PIL `Image.frombytes`.
"""
from __future__ import annotations

from PIL import Image

# (total_codewords, ec_per_block, group1_blocks, group1_data, group2_blocks, group2_data) for EC Level L, V1..V15
_VERSIONS_L = {
    1: (26, 7, 1, 19, 0, 0),
    2: (44, 10, 1, 34, 0, 0),
    3: (70, 15, 1, 55, 0, 0),
    4: (100, 20, 1, 80, 0, 0),
    5: (134, 26, 1, 108, 0, 0),
    6: (172, 18, 2, 68, 0, 0),
    7: (196, 20, 2, 78, 0, 0),
    8: (242, 24, 2, 97, 0, 0),
    9: (292, 30, 2, 116, 0, 0),
    10: (346, 18, 2, 68, 2, 69),
    11: (404, 20, 4, 81, 0, 0),
    12: (466, 24, 2, 92, 2, 93),
    13: (532, 26, 4, 107, 0, 0),
    14: (581, 30, 3, 115, 1, 116),
    15: (655, 22, 5, 87, 1, 88),
}

_ALIGN_COORDS = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
    11: (6, 30, 54),
    12: (6, 32, 58),
    13: (6, 34, 62),
    14: (6, 26, 46, 66),
    15: (6, 26, 48, 70),
}

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_v = 1
for _i in range(255):
    _GF_EXP[_i] = _v
    _GF_EXP[_i + 255] = _v
    _GF_LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_gen_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen_poly(ec_len)
    res = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = res[i]
        if factor:
            for j in range(ec_len + 1):
                res[i + j] ^= _gf_mul(gen[j], factor)
    return res[len(data):]


def _bch_format(mask_id: int) -> int:
    # EC Level L = 01
    data = (0b01 << 3) | (mask_id & 7)
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0b10100110111 << shift
    return ((data << 10) | rem) ^ 0b101010000010010


def _bch_version(ver: int) -> int:
    rem = ver << 12
    for shift in range(5, -1, -1):
        if rem & (1 << (shift + 12)):
            rem ^= 0b1111100100101 << shift
    return (ver << 12) | rem


def _encode_data(raw: bytes) -> tuple[int, list[int]]:
    n = len(raw)
    for ver in range(1, 16):
        _tot, ec_len, b1, d1, b2, d2 = _VERSIONS_L[ver]
        data_cap = b1 * d1 + b2 * d2
        cc_bits = 8 if ver <= 9 else 16
        max_bytes = (data_cap * 8 - 4 - cc_bits) // 8
        if n <= max_bytes:
            break
    else:
        raise ValueError("Payload too long for V1-V15 QR Byte mode")

    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for k in range(width - 1, -1, -1):
            bits.append((val >> k) & 1)

    push(0b0100, 4)
    push(n, cc_bits)
    for b in raw:
        push(b, 8)
    cap_bits = data_cap * 8
    for _ in range(min(4, cap_bits - len(bits))):
        bits.append(0)
    while len(bits) % 8:
        bits.append(0)
    pad = (0xEC, 0x11)
    pi = 0
    while len(bits) < cap_bits:
        push(pad[pi & 1], 8)
        pi += 1

    codewords = [sum(bits[i + k] << (7 - k) for k in range(8)) for i in range(0, len(bits), 8)]

    blocks_d: list[list[int]] = []
    blocks_e: list[list[int]] = []
    idx = 0
    for count, dlen in ((b1, d1), (b2, d2)):
        for _ in range(count):
            blk = codewords[idx : idx + dlen]
            idx += dlen
            blocks_d.append(blk)
            blocks_e.append(_rs_remainder(blk, ec_len))

    out: list[int] = []
    max_d = max(d1, d2)
    for i in range(max_d):
        for blk in blocks_d:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for eblk in blocks_e:
            out.append(eblk[i])
    return ver, out


def _mask_cond(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2 + (r * c) % 3) % 2) == 0
    return (((r + c) % 2 + (r * c) % 3) % 2) == 0


def _penalty(mat: list[list[int]]) -> int:
    sz = len(mat)
    score = 0
    # Rule 1 & Rule 4
    dark = 0
    for r in range(sz):
        run_r = 1
        run_c = 1
        for c in range(sz):
            dark += mat[r][c]
            if c > 0:
                if mat[r][c] == mat[r][c - 1]:
                    run_r += 1
                    if run_r == 5:
                        score += 3
                    elif run_r > 5:
                        score += 1
                else:
                    run_r = 1
                if mat[c][r] == mat[c - 1][r]:
                    run_c += 1
                    if run_c == 5:
                        score += 3
                    elif run_c > 5:
                        score += 1
                else:
                    run_c = 1
    # Rule 2: 2x2 blocks
    for r in range(sz - 1):
        row0, row1 = mat[r], mat[r + 1]
        for c in range(sz - 1):
            v = row0[c]
            if v == row0[c + 1] == row1[c] == row1[c + 1]:
                score += 3
    # Rule 3: finder-like 1:1:3:1:1 patterns
    p1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    p2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(sz):
        row = mat[r]
        for c in range(sz - 10):
            seg_r = tuple(row[c : c + 11])
            if seg_r == p1 or seg_r == p2:
                score += 40
            seg_c = tuple(mat[c + k][r] for k in range(11))
            if seg_c == p1 or seg_c == p2:
                score += 40
    pct = abs(dark * 100 // (sz * sz) - 50) // 5
    score += pct * 10
    return score


def make_matrix(text: str) -> list[list[int]]:
    ver, codewords = _encode_data(text.encode("utf-8"))
    sz = 17 + 4 * ver
    grid: list[list[int | None]] = [[None] * sz for _ in range(sz)]
    reserved = [[False] * sz for _ in range(sz)]

    def set_fn(r: int, c: int, val: int) -> None:
        if 0 <= r < sz and 0 <= c < sz:
            grid[r][c] = val
            reserved[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < sz and 0 <= c < sz:
                    on = (
                        (0 <= dr <= 6 and (dc in (0, 6)))
                        or (0 <= dc <= 6 and (dr in (0, 6)))
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_fn(r, c, 1 if on else 0)

    place_finder(0, 0)
    place_finder(0, sz - 7)
    place_finder(sz - 7, 0)

    coords = _ALIGN_COORDS[ver]
    for ar in coords:
        for ac in coords:
            if reserved[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    on = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)
                    set_fn(ar + dr, ac + dc, 1 if on else 0)

    for i in range(8, sz - 8):
        bit = 1 if i % 2 == 0 else 0
        if not reserved[6][i]:
            set_fn(6, i, bit)
        if not reserved[i][6]:
            set_fn(i, 6, bit)

    set_fn(sz - 8, 8, 1)

    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][sz - 1 - i] = True
        reserved[sz - 1 - i][8] = True

    if ver >= 7:
        vbits = _bch_version(ver)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = sz - 11 + (i % 3)
            set_fn(r, c, bit)
            set_fn(c, r, bit)

    bit_stream = [(cw >> k) & 1 for cw in codewords for k in range(7, -1, -1)]
    bidx = 0
    col = sz - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(sz - 1, -1, -1) if up else range(sz)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    bit = bit_stream[bidx] if bidx < len(bit_stream) else 0
                    bidx += 1
                    grid[r][c] = bit
        col -= 2
        up = not up

    best_mat: list[list[int]] | None = None
    best_score = 1 << 30
    for mask_id in range(8):
        cand = [
            [
                ((grid[r][c] or 0) ^ (1 if (not reserved[r][c] and _mask_cond(mask_id, r, c)) else 0))
                for c in range(sz)
            ]
            for r in range(sz)
        ]
        f = _bch_format(mask_id)
        for bi in range(15):
            b = (f >> bi) & 1
            # Copy 1: bottom-left vertical (LSB 0..6) + top-right horizontal (7..14)
            if bi < 7:
                cand[sz - 1 - bi][8] = b
            else:
                cand[8][sz - 15 + bi] = b
            # Copy 2: top-left L-shape
            if bi <= 5:
                cand[bi][8] = b
            elif bi == 6:
                cand[7][8] = b
            elif bi == 7:
                cand[8][8] = b
            elif bi == 8:
                cand[8][7] = b
            else:
                cand[8][14 - bi] = b
        sc = _penalty(cand)
        if sc < best_score:
            best_score = sc
            best_mat = cand
    assert best_mat is not None
    return best_mat


def render_qr_pil(text: str, box_size: int = 5, border: int = 3) -> Image.Image:
    """Render crisp PIL RGB QR image with zero external dependencies."""
    mat = make_matrix(text)
    sz = len(mat)
    total = (sz + border * 2) * box_size
    buf = bytearray([255] * (total * total))
    for r, row in enumerate(mat):
        y0 = (r + border) * box_size
        for c, bit in enumerate(row):
            if bit:
                x0 = (c + border) * box_size
                for dy in range(box_size):
                    off = (y0 + dy) * total + x0
                    buf[off : off + box_size] = b"\x00" * box_size
    return Image.frombytes("L", (total, total), bytes(buf)).convert("RGB")

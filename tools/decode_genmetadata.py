#!/usr/bin/env python3
"""Hopper GENMETADATA encoder, decoder and H100/H800 register reference.

GENMETADATA.<func>.<fmt>.<idxsize>.<num>[.SEQ][.SORTIDX] Rd, Ra, Rb, Rc, vecidx6, mdidx
See notes/sm90/instr/genmetadata.md and semu/tests/sparse_metadata.py.
"""

if __package__:
    from .decode_gather import IDXSIZE, NUM, bits, pred, reg
else:
    from decode_gather import IDXSIZE, NUM, bits, pred, reg

FUNC = {0: "MAX", 1: "MAXABS", 2: "MIN", 3: "MINABS"}
FMT = {0: "F16", 1: "E8M7", 2: "U8", 3: "S8", 4: "U4", 5: "S4", 6: "E6M9"}
WIDTH = (16, 16, 8, 8, 4, 4, 16)
INF = {0: 0x7c00, 1: 0x7f80, 6: 0x7e00}


def validate(func, fmt, idxsize, num, seq, sortidx, vecidx6, mdidx):
    if (func not in FUNC or fmt not in FMT or idxsize not in IDXSIZE or num not in NUM
            or seq not in (0, 1) or sortidx not in (0, 1)):
        raise ValueError("invalid GENMETADATA format")
    k, groups = 2 << idxsize, 1 << num
    if 4 * WIDTH[fmt] * groups > 64 or not 0 <= mdidx <= 32 // k - 2 * groups:
        raise ValueError("GENMETADATA group or metadata index out of range")
    if not 0 <= vecidx6 < (1 << k) // (4 * groups if seq else 4):
        raise ValueError("GENMETADATA vector out of range")


def selected(elements, func, fmt, sortidx):
    """Rank four raw elements without converting a NaN to a host float."""
    minimum, absolute = func >= 2, func % 2

    def rank(i):
        raw = elements[i]
        if fmt in INF:
            mag = raw & 0x7fff
            if mag > INF[fmt]:
                # Both extrema prefer NaNs. Ties between NaNs reverse index priority.
                return (-1 if minimum else 1, 0, 0, -i)
            negative = bool(raw & 0x8000) and not absolute
            return (0, -mag if negative else mag, -int(negative), i)
        if FMT[fmt].startswith("S"):
            sign = 1 << (WIDTH[fmt] - 1)
            value = (raw ^ sign) - sign
            return (0, abs(value) if absolute else value, value, i)
        return (0, raw, 0, i)

    order = sorted(range(4), key=rank)
    pair = order[:2] if minimum else order[2:]
    return pair if sortidx else sorted(pair)


def genmetadata(a, b, c, func, fmt, idxsize, num, seq, sortidx, vecidx6, mdidx):
    """Return Rd. All modifiers use their encoded integer values."""
    validate(func, fmt, idxsize, num, seq, sortidx, vecidx6, mdidx)
    width, k, groups = WIDTH[fmt], 2 << idxsize, 1 << num
    data = a | b << 32
    packed = 0
    for group in range(groups):
        elements = [(data >> (i * width)) & ((1 << width) - 1) for i in range(4)]
        data >>= 4 * width
        base = 4 * (vecidx6 * groups + group if seq else vecidx6)
        for slot, index in enumerate(selected(elements, func, fmt, sortidx)):
            packed |= (base + index) << ((2 * group + slot) * k)
    start = (mdidx // 2) * 2 * k
    mask = ((1 << (2 * groups * k)) - 1) << start
    return (c & ~mask) | (packed << start)


def encode(func, fmt, idxsize, num, seq, sortidx, Rd, Ra, Rb, Rc, vecidx6, mdidx, Pg=7, Pg_not=0):
    validate(func, fmt, idxsize, num, seq, sortidx, vecidx6, mdidx)
    lo = (0x242 | Pg << 12 | Pg_not << 15 | Rd << 16 | Ra << 24 | Rb << 32
          | num << 53 | seq << 55 | fmt << 60)
    hi = Rc | func << 8 | sortidx << 10 | idxsize << 11 | mdidx << 14 | vecidx6 << 20
    return lo, hi


def fields(lo, hi):
    v = lo | hi << 64
    if bits(v, 91, 91) or bits(v, 11, 0) != 0x242:
        raise ValueError("expected SM90 GENMETADATA")
    mods = (bits(v, 73, 72), bits(v, 62, 60), bits(v, 76, 75),
            bits(v, 54, 53), bits(v, 55, 55), bits(v, 74, 74))
    regs = (bits(v, 23, 16), bits(v, 31, 24), bits(v, 39, 32), bits(v, 71, 64))
    imm = (bits(v, 89, 84), bits(v, 81, 78))
    validate(*mods, *imm)
    return (*mods, *regs, *imm, bits(v, 14, 12), bits(v, 15, 15))


def render(lo, hi):
    fn, fmt, idx, n, seq, sortidx, d, a, b, c, vec, md, pg, neg = fields(lo, hi)
    guard = pred(pg, neg)
    op = f"GENMETADATA.{FUNC[fn]}.{FMT[fmt]}.{IDXSIZE[idx]}.{NUM[n]}"
    op += (".SEQ" if seq else "") + (".SORTIDX" if sortidx else "")
    args = f"{reg(d)}, {reg(a)}, {reg(b)}, {reg(c)}, {vec:#x}, {md:#x}"
    return (f"@{guard} " if guard else "") + f"{op} {args} ;"


if __name__ == "__main__":
    # First quartet from the H100 HMMA.SP chain, (1, -4, -2, 3).
    word = (0x00000009080e7242, 0x15ff)
    assert encode(*fields(*word)) == word
    assert genmetadata(0xc4003c00, 0x4200c000, 0, 1, 0, 2, 0, 0, 1, 0, 0) == 0x103
    print(render(*word))

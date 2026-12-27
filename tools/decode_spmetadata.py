#!/usr/bin/env python3
"""Hopper SPMETADATA encoder, decoder and H100/H800 register reference.

SPMETADATA.<mode>.<elsize>.<idxsize> Rd, Rb, Rc, vecidx, mask, destidx
See notes/sm90/instr/spmetadata.md and semu/tests/sparse_metadata.py.
"""

if __package__:
    from . import decode_scatter as scatter
else:
    import decode_scatter as scatter

MODE, ELSIZE, IDXSIZE = scatter.MODE, scatter.ELSIZE, scatter.IDXSIZE


def validate(mode, elsize, idxsize, vecidx, mask, destidx):
    scatter.validate(mode, elsize, idxsize, 1, vecidx, mask)
    if not 0 <= destidx < 4 << elsize:
        raise ValueError("SPMETADATA destination field out of range")


def nibble(indices):
    """Measured complete per-group truth table, including collisions."""
    if not indices:
        return 0xc
    if len(indices) == 1:
        return (0xc, 0xd, 0x8, 0xc)[indices[0]]
    i, j = sorted(indices)
    if i == j:
        return (0xc, 0x4, 0xe, 0xc)[i]
    return i | j << 2


def spmetadata(b, c, lane, mode, elsize, idxsize, vecidx, mask, destidx):
    """Return Rd. All modifiers use their encoded integer values."""
    validate(mode, elsize, idxsize, vecidx, mask, destidx)
    hits = scatter.index_hits(b, lane, mode, elsize, idxsize, 1, vecidx, mask)
    groups = 2 >> elsize
    for group in range(groups):
        code = nibble([pos % 4 for pos in hits.values() if pos // 4 == group])
        shift = (destidx * groups + group) * 4
        c = (c & ~(15 << shift)) | (code << shift)
    return c


def encode(mode, elsize, idxsize, Rd, Rb, Rc, vecidx, mask, destidx, Pg=7, Pg_not=0):
    validate(mode, elsize, idxsize, vecidx, mask, destidx)
    lo = 0x20e | Pg << 12 | Pg_not << 15 | Rd << 16 | Rb << 32 | destidx << 61
    hi = Rc | elsize << 8 | idxsize << 9 | mask << 13 | mode << 17 | vecidx << 19
    return lo, hi


def fields(lo, hi):
    bits = scatter.bits
    v = lo | hi << 64
    if bits(v, 91, 91) or bits(v, 11, 0) != 0x20e:
        raise ValueError("expected SM90 SPMETADATA")
    mods = (bits(v, 82, 81), bits(v, 72, 72), bits(v, 76, 73))
    regs = (bits(v, 23, 16), bits(v, 39, 32), bits(v, 71, 64))
    imm = (bits(v, 89, 83), bits(v, 80, 77), bits(v, 63, 61))
    validate(*mods, *imm)
    return (*mods, *regs, *imm, bits(v, 14, 12), bits(v, 15, 15))


def render(lo, hi):
    mode, el, idx, d, b, c, vec, mask, dest, pg, neg = fields(lo, hi)
    guard = scatter.pred(pg, neg)
    op = f"SPMETADATA.{MODE[mode]}.{ELSIZE[el]}.{IDXSIZE[idx]}"
    args = f"{scatter.reg(d)}, {scatter.reg(b)}, {scatter.reg(c)}, {vec:#x}, {mask:#x}, {dest:#x}"
    return (f"@{guard} " if guard else "") + f"{op} {args} ;"


if __name__ == "__main__":
    word = (0x0000000e0010720e, 0x6fff)
    assert encode(*fields(*word)) == word
    assert spmetadata(0x103, 0, 0, 0, 1, 7, 0, 3, 0) == 0xd
    print(render(*word))

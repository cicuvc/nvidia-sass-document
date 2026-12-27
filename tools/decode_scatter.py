#!/usr/bin/env python3
"""SM90 SCATTER encoder, decoder and H100/H800 register reference.

FORMAT: SCATTER.<mode>.<elsize>.<idxsize>[.SP] Rd, Ra, Rb, Rc, vecidx, mask

See notes/sm90/instr/scatter.md and semu/tests/register_permute.py.
"""

MODE = {0: "THREAD", 1: "QUAD", 2: "PAIR"}
ELSIZE = {0: "U8", 1: "U16"}
IDXSIZE = {0: "U4_H0", 1: "U4_H1", 2: "U8", 3: "U4_B0", 4: "U4_B1",
           5: "U4_B2", 6: "U4_B3", 7: "U8_H0", 8: "U8_H1"}
SPARSE = {0: "", 1: "SP"}
LANES = {0: 1, 1: 4, 2: 2}
# (index width, selected subword of Rb)
INDEX = ((4, 0), (4, 1), (8, 0), (4, 0), (4, 1), (4, 2), (4, 3), (8, 0), (8, 1))


def validate(mode, elsize, idxsize, sparse, vecidx, mask):
    if mode not in MODE or elsize not in ELSIZE or idxsize not in IDXSIZE or sparse not in SPARSE:
        raise ValueError("invalid SCATTER format")
    if (idxsize < 3) != (elsize == 0):
        raise ValueError("SCATTER index format incompatible with element size")
    count = 4 >> elsize
    capacity = 1 << INDEX[idxsize][0]
    if not 0 <= vecidx < capacity // (count * LANES[mode] * (1 + sparse)):
        raise ValueError("SCATTER vector out of range")
    if not 0 <= mask < 1 << count or (sparse and mask.bit_count() > 2):
        raise ValueError("invalid SCATTER source mask")


def index_hits(b, lane, mode, elsize, idxsize, sparse, vecidx, mask):
    """Map enabled source positions to local indices for SCATTER and SPMETADATA."""
    count = 4 >> elsize
    stride, part = INDEX[idxsize]
    window = vecidx * LANES[mode] + lane % LANES[mode]
    hits = {}
    for i in range(count):
        index = b >> ((part * count + i) * stride) & ((1 << stride) - 1)
        owner, pos = divmod(index, count * (1 + sparse))
        if mask >> i & 1 and owner == window:
            hits[i] = pos
    return hits


def scatter(a, b, c, lane, mode, elsize, idxsize, sparse, vecidx, mask):
    """Return Rd for one thread. Modifiers use their encoded values."""
    validate(mode, elsize, idxsize, sparse, vecidx, mask)
    width = 8 << elsize
    hits = index_hits(b, lane, mode, elsize, idxsize, sparse, vecidx, mask)
    # Iterate in source order and keep the first hit for each destination.
    writes = {}
    for i, pos in hits.items():
        if sparse:
            group = sorted(x for x in hits.values() if x // 4 == pos // 4)
            if len(group) == 1:
                rank = pos % 4 // 2
            elif group[0] == group[1]:
                rank = pos % 2
            else:
                rank = group.index(pos)
            pos = pos // 4 * 2 + rank
        writes.setdefault(pos, a >> (width * i))
    out = bytearray(c.to_bytes(4, "little"))
    size = width // 8
    for pos, data in writes.items():
        out[pos * size:(pos + 1) * size] = data.to_bytes(4, "little")[:size]
    return int.from_bytes(out, "little")


def bits(v, hi, lo):
    return (v >> lo) & ((1 << (hi - lo + 1)) - 1)

def reg(n):
    return "RZ" if n == 255 else f"R{n}"

def pred(p, notbit):
    if p == 7 and not notbit:
        return None
    return ("!" if notbit else "") + ("PT" if p == 7 else f"P{p}")

def encode(mode, elsize, idxsize, sparse, Rd, Ra, Rb, Rc, vecidx, mask, Pg=7, Pg_not=0):
    validate(mode, elsize, idxsize, sparse, vecidx, mask)
    v = 0
    v |= (0x218 & 0xfff)          # opcode [11:0]; bit[91]=0 for 0x218
    v |= (sparse & 1) << 90
    v |= (vecidx & 0x7f) << 83
    v |= (mode & 3) << 81
    v |= (mask & 0xf) << 77
    v |= (idxsize & 0xf) << 73
    v |= (elsize & 1) << 72
    v |= (Rc & 0xff) << 64
    v |= (Rb & 0xff) << 32
    v |= (Ra & 0xff) << 24
    v |= (Rd & 0xff) << 16
    v |= (Pg_not & 1) << 15
    v |= (Pg & 7) << 12
    return v & ((1 << 64) - 1), v >> 64

def fields(lo64, hi64):
    v = (hi64 << 64) | lo64
    opcode = (bits(v, 91, 91) << 12) | bits(v, 11, 0)
    if opcode != 0x218:
        raise ValueError(f"expected SCATTER, got opcode {opcode:#x}")
    sparse = bits(v, 90, 90)
    vecidx = bits(v, 89, 83)
    mode = bits(v, 82, 81)
    mask = bits(v, 80, 77)
    idxsize = bits(v, 76, 73)
    elsize = bits(v, 72, 72)
    Rc = bits(v, 71, 64)
    Rb = bits(v, 39, 32)
    Ra = bits(v, 31, 24)
    Rd = bits(v, 23, 16)
    Pg = bits(v, 14, 12)
    Pg_not = bits(v, 15, 15)
    validate(mode, elsize, idxsize, sparse, vecidx, mask)
    return mode, elsize, idxsize, sparse, Rd, Ra, Rb, Rc, vecidx, mask, Pg, Pg_not


def render(lo64, hi64):
    mode, elsize, idxsize, sparse, Rd, Ra, Rb, Rc, vecidx, mask, Pg, Pg_not = fields(lo64, hi64)
    mods = [f".{MODE[mode]}", f".{ELSIZE[elsize]}", f".{IDXSIZE[idxsize]}"]
    if SPARSE[sparse]:
        mods.append(".SP")
    ops = f"{reg(Rd)}, {reg(Ra)}, {reg(Rb)}, {reg(Rc)}, {vecidx:#x}, {mask:#x}"
    p = pred(Pg, Pg_not)
    preds = f"@{p} " if p else ""
    return f"{preds}SCATTER{''.join(mods)} {ops} ;"


def decode(lo64, hi64, expect=None):
    asm = render(lo64, hi64)
    ok = (expect is None) or (asm.split(';')[0].split() == expect.split(';')[0].split())
    print(f"{'OK ' if ok else 'BAD'} {asm}")
    if not ok:
        print(f"    expected: {expect}")
    return ok

# Synthetic round-trip cases (spec field map; not from hardware).
CASES = [
    # mode,elsize,idxsize,sparse, Rd,Ra,Rb,Rc, vecidx,mask, asm
    (0, 0, 0, 0, 4, 8, 12, 255, 0, 0xf, "SCATTER.THREAD.U8.U4_H0 R4, R8, R12, RZ, 0x0, 0xf ;"),
    (1, 1, 7, 0, 5, 6, 7, 8,   3, 0x3, "SCATTER.QUAD.U16.U8_H0 R5, R6, R7, R8, 0x3, 0x3 ;"),
    (2, 0, 2, 1, 2, 3, 4, 5,   1, 0x5, "SCATTER.PAIR.U8.U8.SP R2, R3, R4, R5, 0x1, 0x5 ;"),
]

if __name__ == "__main__":
    allok = True
    for mode, el, idx, sp, Rd, Ra, Rb, Rc, vi, mask, exp in CASES:
        lo, hi = encode(mode, el, idx, sp, Rd, Ra, Rb, Rc, vi, mask)
        allok &= decode(lo, hi, exp)
    print("\nALL PASS (synthetic round-trip)" if allok else "\nFAILURES")

"""Optional one-warp memory windows for probe_schedule_fuzz.

R136..R155 hold bounded addresses and markers, R160..R178 hold burst
results, R180..R198 capture their first use, R200..R215 hold readbacks.
The random scalar/tensor pool stops at R135.
"""
import random

LANES = 32
ROW = 4 * LANES
STRIDE = 2 << 20
# The base rotation, case offset and instruction offset add up to less
# than one stripe. The last warp lane therefore stays inside its bank.
ROTATIONS = STRIDE // (2 * ROW)
WINDOW_ROWS = 256
BANK = LANES * STRIDE
ARENA = 2 * BANK
SALT = 0x5a17c0de
BURST = range(160, 179)
CAPTURES = [f"R{i+20}" for i in BURST]
READBACK = [f"R{i}" for i in range(200, 216)]
STORES = [f"{op}.{slot}.{word}" for op in ("STS", "STL", "STG")
          for slot in ("primary", "alternate") for word in range(4)]
NAMES = CAPTURES + STORES
GLOBAL_ROWS = 8


def arena(module, cleanup):
    # Keep both banks within one high address word even if an address
    # overwrite is observed only partially. Contents survive launch rotation.
    raw = module.devmem_alloc(2 * ARENA)
    cleanup.callback(module.devmem_free, raw)
    base = (raw + ARENA - 1) & -ARENA
    for stripe in range(2 * LANES):
        module.devmem_set(base + stripe * STRIDE, 0x41000000 + stripe, STRIDE // 4)
    return base


def params(base, launch):
    # Shift accesses on every launch without changing the expected values.
    return [base + (launch * 7919 % ROTATIONS) * ROW, SALT]


def group(start, width=4):
    return "{" + ",".join(f"R{i}" for i in range(start, start + width)) + "}"


def setup(seed, global_offset):
    # Lane-private slots. The separate shared row at +0x400 is read-only.
    offset = random.Random(seed).randrange(ROTATIONS - WINDOW_ROWS) * ROW
    marker = group(152)
    return [
        "LDC.64 {R136,R137},#param(cold);",
        f"IMAD.WIDE.U32 {{R136,R137}},R4,{STRIDE},{{R136,R137}};",
        f"IMAD.WIDE.U32 {{R136,R137}},R0,{offset},{{R136,R137}};",
        f"IMAD.WIDE.U32 {{R138,R139}},R0,{BANK},{{R136,R137}};",
        "MOV.64 {R140,R141},{R136,R137};",
        "LDC.64 {R142,R143},#param(dst);",
        "IMAD.WIDE.U32 {R142,R143},R4,16,{R142,R143};",
        f"IMAD.WIDE.U32 {{R142,R143}},R0,{global_offset},{{R142,R143}};",
        "IMAD.WIDE.U32 {R144,R145},R0,512,{R142,R143};",
        "IMAD R146,R4,16,RZ;", "IADD3 R146,R146,0x400,RZ;",
        "MOV R147,R146;", "IADD3 R148,R146,512,RZ;",
        "S2R R149,SR_LMEMHIOFF;", "MOV R150,R149;", "IADD3 R151,R149,16,RZ;",
        "ISETP.LT.U32.AND P2,PT,R4,16,PT;",
        *(f"MOV R{i},RZ;" for i in range(152, 156)),
        # Do not let a stale result from the previous case look like a
        # successful load from the same stripe.
        *(f"MOV.64 {group(i, 2)},{{R152,R153}};" for i in BURST[::2]),
        f"STG.E.128 desc[{{UR4,UR5}}][{{R142,R143}}],{marker};",
        f"STG.E.128 desc[{{UR4,UR5}}][{{R144,R145}}],{marker};",
        f"STS.128 [R146],{marker};", f"STS.128 [R148],{marker};",
        f"STL.128 [R149],{marker};", f"STL.128 [R151],{marker};",
        "STS [R146+0x400],R8;",
    ]


def readback():
    return [f"LDS.128 {group(200)},[R146];", f"LDS.128 {group(204)},[R148];",
            f"LDL.128 {group(208)},[R149];", f"LDL.128 {group(212)},[R151];"]


def _guard(rng, rate):
    return rng.choice(("@P2 ", "@!P2 ")) if rng.random() < rate else ""


def burst(rng, regs, guard_rate):
    def load(dest, pair, offset=0):
        return f"LDG.E R{dest},desc[{{UR4,UR5}}][{group(pair, 2)}+{offset:#x}];"

    # A long independent burst, followed by address WAR, cold->hot WAW
    # and a partially predicated WAW. salt is the fourth kernel parameter.
    offsets = [i*ROW for i in rng.sample(range(WINDOW_ROWS), 9)]
    burst = [load(160 + i, 136 + 2*(i % 2), offsets[i]) for i in range(6)]
    burst += [load(166, 2, rng.randrange(regs)*ROW), "LDS R167,[R146+0x400];",
              "LDC R168,c[0x0][0x398];", "MUFU.RCP R169,R9;",
              "SHFL.IDX PT,R170,R10,0x0,0x1f;", "BREV R171,R11;",
              "DMMA.884 {R172,R173,R174,R175},{R8,R9},{R10,R11},{R8,R9,R10,R11};"]
    rng.shuffle(burst)
    burst += [load(176, 140, offsets[6]), _guard(rng, guard_rate) + "MOV.64 {R140,R141},{R138,R139};",
              load(177, 136, offsets[7]), load(177, 2), load(178, 138, offsets[8]), "@P2 " + load(178, 2)]
    return burst


def window(rng, regs, guard_rate):
    lines = burst(rng, regs, guard_rate)
    stores = [
        ("STG.E", "desc[{UR4,UR5}][{R142,R143}]", "MOV.64 {R142,R143},{R144,R145};"),
        ("STS", "[R147]", "MOV R147,R148;"),
        ("STL", "[R150]", "MOV R150,R151;"),
    ]
    rng.shuffle(stores)
    for op, address, overwrite in stores:
        width = rng.choice((2, 4))
        start = 8 + rng.randrange(regs // width) * width
        word = start + rng.randrange(width)
        lines.append(f"{_guard(rng, guard_rate)}{op}.{32*width} {address},{group(start, width)};")
        # Invert one component, never an arbitrary pointer. Vary which WAR
        # edge faces the shortest possible issue distance.
        edits = [_guard(rng, guard_rate) + overwrite,
                 _guard(rng, guard_rate) + f"LOP3.LUT R{word},R{word},RZ,RZ,0x0f,!PT;"]
        rng.shuffle(edits)
        lines.extend(edits)
    captures = [f"MOV R{i+20},R{i};" for i in BURST]
    rng.shuffle(captures)
    return lines + captures

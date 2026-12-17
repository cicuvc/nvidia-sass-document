"""Seeded structured sm120 control flow with observable cross-block dependencies.

R216..R241, P3..P6 and B0/B1 are private. Each label shares its line
with a real instruction, preserving the fuzzer's line-to-PC mapping.
"""
from collections import Counter, deque
from dataclasses import dataclass
import random
import struct

SHAPES = ("diamond", "if", "loop", "nested", "loop-if", "lane-loop")
MASKS = ("none", "all", "first", "last-off", "half", "even", "input")
REGS = ("R216", "R217", "R218", "R219", "R220", "R221", "R222", "R223", "R230", "R231")
NAMES = ("path", "trips", "join", "split", "carry", "exit", "waw", "war", "mma.prev", "mma.exit", "store")
ROWS = tuple("cfg." + name for name in NAMES)
ADDR = "desc[{UR4,UR5}][{R224,R225}]"
UNTOUCHED = 0x1357
THRESHOLDS = dict(zip(MASKS[:5], (0, 32, 1, 31, 16), strict=True))


def scoreboard_counts(function, plan=None):
    """Static may-reach counts for this generator's ordinary claims.

    Carry three bitsets: any live claim, one from a different block or
    iteration, and one spanning a backedge. Count each (PC, SB) only
    once, even when both arms reach the same consumer.
    """
    heads = {block.id for block in function.blocks}
    fields = []
    for inst in function.instructions:
        c = inst.complete_controls()
        claims = sum(1 << sb for sb in {c.wr_sb, c.rd_sb} - {7})
        req = sum(1 << sb for sb in c.req_bits)
        # A predicated wait can be skipped. This corpus has no DEPBAR
        # or special streams. BRA is in CBU_OPS_WITH_REQ, BSSY/BSYNC aren't.
        kill = req if inst.guard is None and inst.mnemonic not in ("BSYNC", "BSSY") else 0
        fields.append((claims, req, kill, c.rd_sb))
    incoming = {0: (0, 0, 0)}
    queue = deque([0])
    while queue:
        pc = queue.popleft()
        claims, _, kill, _ = fields[pc]
        live, cross, back = incoming[pc]
        live = (live & ~kill) | claims
        for edge in function.instructions[pc].edges:
            t = edge.target
            if t is None:
                continue
            a, b, c = incoming.get(t, (0, 0, 0))
            joined = (a | live, b | (live if t in heads else cross & ~kill),
                      c | (live if t <= pc else back & ~kill))
            if joined != incoming.get(t):
                incoming[t] = joined
                queue.append(t)

    counts = Counter()
    for pc, (live, cross, back) in incoming.items():
        claims, req, _, rd = fields[pc]
        free = claims & ~req
        counts["claims"] += claims.bit_count()
        counts["req"] += req.bit_count()
        counts["wait_sites"] += bool(req)
        counts["multiwait"] += req.bit_count() > 1
        counts["dual"] += claims.bit_count() == 2
        counts["reclaim"] += (claims & req).bit_count()
        counts["shared"] += (live & free).bit_count()
        counts["cross_block"] += (cross & free).bit_count()
        counts["backedge"] += (back & free).bit_count()
        if rd != 7:
            counts["rd." + function.instructions[pc].mnemonic] += 1
    if plan and plan.uniform_loop and plan.trips > 1:
        # Identify the particular loop-carried pair separately from the
        # static may-reach counts. Both sites execute on every iteration.
        insts = function.instructions
        producer = next(i for i in insts if ("GPR", 228) in i.writes)
        branch = next(i for i in insts if any(e.target == 0 for e in i.edges))
        sb = insts[0].controls["wr_sb"]
        counts["multi_trip_backedge"] = counts["backedge"]
        counts["latch_to_header"] = int(
            sb != 7 and producer.controls["wr_sb"] == sb and sb not in insts[0].controls["req_bits"]
            and all(sb not in i.controls["req_bits"] for i in insts[producer.id+1:branch.id+1]))
    return counts


@dataclass(frozen=True)
class Plan:
    shape: str
    mask: str
    trips: int
    split: int
    mma: bool
    uniform_loop: bool = False

    def expected(self, inputs, lane):
        """Host oracle for the directed data, independent of instruction layout."""
        def word(row):
            return struct.unpack_from("<I", inputs, 128*row + 4*lane)[0]

        def reverse(x):
            return int(f"{x:032b}"[::-1], 2)

        path = join = split = carry = last = waw = war = prev_mma = final_mma = 0
        store = UNTOUCHED
        if self.trips:
            n = lane % 8 + 1 if self.shape == "lane-loop" else self.trips
            if self.shape == "loop-if":
                path = n * (4 if lane < self.split else 8)
            carry = lane + sum(reverse(i) for i in range(1, n))
            last = reverse(n)
            join = lane + (word(2) if n > 1 else 0) + max(0, n-2) * word(3)
            split = word(2 if n == 1 else 3)
            store = 1  # predicated store at the end of iteration one
            if self.uniform_loop:
                waw = n * word(0)
            if self.mma:
                prev_mma, final_mma = (
                    struct.unpack("<I", struct.pack("<f", 16.0*i))[0] for i in (n-1, n))
        else:
            n = 0
            if self.mask == "input":
                taken = bool(word(0) >> 31)
            elif self.mask == "even":
                taken = lane % 2 == 0
            else:
                taken = lane < THRESHOLDS[self.mask]
            if taken:
                path = 1
                if self.shape == "nested":
                    path += 4 if lane < self.split else 8
                store = lane + 1
            elif self.shape != "if":
                path = 2
            join = word(2) if taken else (lane if self.shape == "if" else word(3))
            split = word(1) + (word(1) if taken else lane)
            waw, war = 77, 88
        return tuple(v & 0xffffffff for v in (path, n, join, split, carry, last, waw, war,
                                              prev_mma, final_mma, store))

    def setup(self, offset):
        lines = [f"MOV {reg},RZ;" for reg in REGS]
        lines += [f"IMAD.WIDE.U32 {{R224,R225}},R0,{offset},{{R6,R7}};",
                  f"MOV R226,{UNTOUCHED};", f"STG.E {ADDR},R226;",
                  "MOV R226,R4;", "MOV R228,R4;", "MOV R240,R8;"]
        if self.mma:
            lines += [f"MOV R{i},RZ;" for i in range(232, 236)]
            lines += [f"MOV32I R{i},0x3f803f80;" for i in range(236, 240)]
        return lines


def generate(seed, shape, mask, regs, tensor_rate, uniform_loop=False):
    rng = random.Random(f"cfg:{seed}")
    if shape == "mixed":
        shape = SHAPES[seed % len(SHAPES)]
    loop = shape in ("loop", "loop-if", "lane-loop")
    if mask is None:
        mask = MASKS[seed % len(MASKS)]
    trips = 8 if shape == "lane-loop" else rng.randint(1, 8) if loop else 0
    mma = loop and shape != "lane-loop" and rng.random() < tensor_rate
    plan = Plan(shape, mask, trips, rng.randint(1, 31), mma,
                uniform_loop and shape in ("loop", "loop-if"))
    prefix = f"c{seed if seed >= 0 else 'm'+str(-seed)}_"
    lines = []
    labels = []

    def label(name):
        labels.append(f"#def_label({prefix}{name}) ")

    def emit(text):
        lines.append("".join(labels) + text + ";")
        labels.clear()

    def noise():
        # Lane-private traffic only. No uniform writes or warp collectives.
        for _ in range(rng.randrange(6)):
            d, a, b = (f"R{rng.randrange(8, 8+regs)}" for _ in range(3))
            emit(rng.choice((f"IADD {d},PT,{a},{b}", f"IMAD {d},{a},{b},{d}",
                             f"BREV {d},{a}", f"@P0 MOV {d},{b}",
                             f"LDG.E {d},desc[{{UR4,UR5}}][{{R2,R3}}+{rng.randrange(regs)*128}]")))

    def split_region(name, barrier, predicate, taken, other=None, before_branch=None):
        emit(f"BSSY B{barrier},#label({prefix}{name}_join)")
        emit(predicate)
        if before_branch:
            emit(before_branch)
        target = name + ("_then" if other else "_sync")
        emit(f"@{'P' if other else '!P'}{3+barrier} BRA #label({prefix}{target})")
        if other:
            other()
            emit(f"BRA #label({prefix}{name}_sync)")
            label(name + "_then")
        taken()
        label(name + "_sync")
        emit(f"BSYNC B{barrier}")
        label(name + "_join")

    def inner():
        def mark(value):
            noise()
            emit(f"IADD3 R216,PT,PT,R216,{value},RZ")
        split_region("inner", 1, f"ISETP.LT.U32.AND P4,PT,R4,{plan.split},PT",
                     lambda: mark(4), lambda: mark(8))

    if not loop:
        def other():
            emit("MOV R216,2")
            noise()
            emit("LDG.E R226,desc[{UR4,UR5}][{R2,R3}+0x180]")

        def taken():
            emit("MOV R219,R227")
            emit("MOV R216,1")
            if shape == "nested":
                inner()
            noise()
            emit("LDG.E R222,desc[{UR4,UR5}][{R2,R3}]")
            emit("LDG.E R226,desc[{UR4,UR5}][{R2,R3}+0x100]")
            emit(f"STG.E {ADDR},R223")

        # Seed an operand-B reuse opportunity on the old R226 before
        # the arms redefine it. The join reads the new value in slot B.
        emit("MOV R219,R226")
        emit("MOV R223,R226")
        emit("IADD3 R223,PT,PT,R223,1,RZ")
        if mask == "even":
            emit("LOP3.LUT R241,R4,1,RZ,0xc0,!PT")
            pred = "ISETP.EQ.U32.AND P3,PT,R241,RZ,PT"
        elif mask == "input":
            pred = "ISETP.LT.AND P3,PT,R240,RZ,PT"
        else:
            pred = f"ISETP.LT.U32.AND P3,PT,R4,{THRESHOLDS[mask]},PT"
        split_region("outer", 0, pred, taken, None if shape == "if" else other,
                     "LDG.E R227,desc[{UR4,UR5}][{R2,R3}+0x80]")
        # No intervening drains. A store's late read, two reaching definitions,
        # a pending WAW and the pre-split load all survive to the join.
        consumers = ["MOV R223,88", "MOV R218,R226", "MOV R222,77", "IADD R219,PT,R219,R227"]
        rng.shuffle(consumers)
        for text in consumers:
            emit(text)
    else:
        varying = shape == "lane-loop"
        if varying:
            emit("LOP3.LUT R241,R4,7,RZ,0xc0,!PT")
            emit("IADD3 R241,PT,PT,R241,1,RZ")
            emit(f"BSSY B0,#label({prefix}exit)")
        label("head")
        if plan.uniform_loop:
            # Independent header claim can share the latch BREV's board
            # before R228 is read. Check the load on every iteration.
            emit("LDG.E R229,desc[{UR4,UR5}][{R2,R3}]")
        if mma:
            emit("MOV R230,R232")
        emit("IADD3 R217,PT,PT,R217,1,RZ")
        emit("IADD R220,PT,R220,R228")
        emit("IADD R218,PT,R218,R226")
        if plan.uniform_loop:
            emit("IADD R222,PT,R222,R229")
        if shape == "loop-if":
            inner()
        noise()
        emit("ISETP.EQ.U32.AND P6,PT,R217,1,PT")
        bound = "R241" if varying else str(trips)
        emit(f"ISETP.LT.U32.AND P5,PT,R217,{bound},PT")
        emit("@P6 LDG.E R226,desc[{UR4,UR5}][{R2,R3}+0x100]")
        emit("@!P6 LDG.E R226,desc[{UR4,UR5}][{R2,R3}+0x180]")
        emit(f"@P6 STG.E {ADDR},R217")
        emit("BREV R228,R217")
        if mma:
            emit("HMMA.16816.F32.BF16 {R232,R233,R234,R235},{R236,R237,R238,R239},"
                 "{R236,R237},{R232,R233,R234,R235}")
        branch = "BRA.U.ANY" if plan.uniform_loop else "BRA"
        emit(f"@P5 {branch} #label({prefix}head)")
        if varying:
            emit("BSYNC B0")
            label("exit")
        if mma:
            emit("MOV R231,R232")
        emit("MOV R221,R228")
        emit("MOV R219,R226")
    return plan, lines

#!/usr/bin/env python3
"""GB202 cmem sharing. Two independent one-thread CTAs per SM, one cooperative grid."""
import argparse
import csv
import ctypes
import random
import struct
import sys
from collections import defaultdict
from pathlib import Path

from probe_constant_cache import CudaModule, assemble, descriptor, module_global, load, PAD, START, PATHS
from assembler.runner import _cuda, _check

SMS = 170
GRID = 2 * SMS
WORDS = tuple(0xab000001 + i for i in range(16384))
DATA = struct.pack("<16384I", *WORDS)
ORDER = Path(__file__).resolve().parents[1] / "GB202_SM_ORDER.csv"


def barrier(i, goal=GRID):
    # Independent one-shot arrival counters. A timeout leaves an empty output
    # record, which rejects the launch. No global-memory payload is exchanged.
    return f"""
    ATOMG.E.ADD.STRONG.GPU PT, R26, desc[{{UR4,UR5}}][{{R2,R3}}+{i*4}], R12;[0:7:{{}}:8:1]
    MOV R27, 0x4000;[7:7:{{0}}:8:1]
#def_label(wait{i})
    LDG.E.STRONG.GPU R26, desc[{{UR4,UR5}}][{{R2,R3}}+{i*4}];[0:7:{{}}:8:1]
    IADD3 R27, R27, -0x1, RZ;[7:7:{{}}:6:1]
    ISETP.EQ.AND P1, PT, R27, RZ, PT;[7:7:{{}}:13:1]
    @P1 EXIT;[7:7:{{}}:6:1]
    ISETP.LT.U32.AND P0, PT, R26, {goal}, PT;[7:7:{{0}}:13:1]
    NANOSLEEP 0x40;[7:7:{{}}:5:1]
    @P0 BRA #label(wait{i});[7:7:{{}}:6:1]
"""


def read(path, idx, timed):
    lines = ([START] if timed else []) + [load(path, 0, idx=idx)]
    if timed:
        lines.append("CS2R {R10,R11}, SR_CLOCKLO;[7:7:{0}:8:0]")
    else:
        lines.append("NOP;[7:7:{0}:8:1]")
    if path.endswith("U"):
        lines += ["UMOV UR18, UR16;[7:7:{}:8:1]",
                  "IADD3 R23, PT, PT, RZ, UR16, RZ;[7:7:{}:8:1]"]
    else:
        lines.append("MOV R23, R16;[7:7:{}:8:1]")
    return "\n".join(lines)


def source(path, gate=""):
    pad = "\n".join(PAD)
    return f"""#fn scope(ctrl<8>, out<8>, handle<8>) {{
    #pragma SHARED(0xa000)
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:1]
    LDCU.64 {{UR6,UR7}}, #param(handle);[1:7:{{}}:1:1]
    LDC.64 {{R2,R3}}, #param(ctrl);[2:7:{{}}:1:1]
    LDC.64 {{R4,R5}}, #param(out);[3:7:{{}}:1:1]
    S2R R20, SR_VIRTUALSMID;[4:7:{{}}:5:1]
    S2R R1, SR_CTAID.X;[5:7:{{}}:5:1]
    UMOV UR12, UR6;[7:7:{{0,1}}:8:1]
    ISETP.GE.U32.AND P0, PT, R20, {SMS}, PT;[7:7:{{4}}:13:1]
    @P0 EXIT;[7:7:{{}}:6:1]
    MOV R12, 0x1;[7:7:{{}}:6:1]
    IMAD.WIDE.U32 {{R6,R7}}, R20, 0x10, {{R2,R3}};[7:7:{{2}}:8:1]
    IMAD.WIDE.U32 {{R24,R25}}, R1, 0x20, {{R4,R5}};[7:7:{{3,5}}:8:1]
    ATOMG.E.ADD.STRONG.GPU PT, R22, desc[{{UR4,UR5}}][{{R6,R7}}+0x100], R12;[0:7:{{}}:8:1]
    LDG.E.64.STRONG.GPU {{R14,R15}}, desc[{{UR4,UR5}}][{{R6,R7}}+0x108];[1:7:{{}}:1:1]
    LDG.E.STRONG.GPU R28, desc[{{UR4,UR5}}][{{R6,R7}}+0x104];[2:7:{{}}:1:1]
    MOV R23, RZ;[7:7:{{0,2}}:8:1]
    R2UR UR14, R14;[7:7:{{1}}:8:1]
    R2UR UR15, R15;[7:7:{{}}:8:1]
    CCTL.C.IVALL;[7:7:{{}}:5:1]
{pad}
{barrier(0)}
    ISETP.NE.AND P0, PT, R22, RZ, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(primed);[7:7:{{}}:6:1]
    ISETP.EQ.AND P0, PT, R28, 2, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(primed);[7:7:{{}}:6:1]
{read(path, 14, False)}
#def_label(primed)
{barrier(1)}{gate}
    ISETP.NE.AND P0, PT, R22, RZ, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(cleared);[7:7:{{}}:6:1]
    ISETP.NE.AND P0, PT, R28, 1, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(cleared);[7:7:{{}}:6:1]
    CCTL.C.IVALL;[7:7:{{}}:5:1]
{pad}
#def_label(cleared)
{barrier(2)}
    ISETP.EQ.AND P0, PT, R22, RZ, PT;[7:7:{{}}:13:1]
    @P0 BRA #label(report);[7:7:{{}}:6:1]
{read(path, 15, True)}
    STG.E.128 desc[{{UR4,UR5}}][{{R24,R25}}+0x10], {{R8,R9,R10,R11}};[7:5:{{}}:8:1]
    NOP;[7:7:{{5}}:8:1]
#def_label(report)
    S2R R21, SR_VIRTUALSMID;[0:7:{{}}:5:1]
    STG.E.128 desc[{{UR4,UR5}}][{{R24,R25}}], {{R20,R21,R22,R23}};[7:7:{{0}}:8:1]
    EXIT;[7:7:{{}}:5:0]
}}"""


def check_device():
    count = ctypes.c_int()
    _check(_cuda().cuDeviceGetAttribute(ctypes.byref(count), 16, 0))
    if count.value != SMS:
        raise RuntimeError(f"expected {SMS} SMs, got {count.value}")


class Probe:
    change = 0

    def __init__(self, path, gate=""):
        constants = {"data": DATA} if path.startswith("B") else {}
        options = {"user_constants": constants} if constants else {}
        self.mod = mod = CudaModule(assemble(source(path, gate), arch="sm120", strict_deps=True, **options))
        check_device()
        self.buffers = []
        if constants:
            data, size = module_global(mod, "data")
            if size != len(DATA):
                raise ValueError(size)
        else:
            data = self.alloc(len(DATA))
            mod.device_write(data, DATA)
        if data % 256:
            raise ValueError("expected 256 B alignment")
        self.data = data
        self.ctrl = self.alloc(0x100 + SMS * 16)
        self.out = self.alloc(GRID * 32)
        self.args = mod._kernel_param_array([self.ctrl, self.out, descriptor(data, len(DATA))])
        self.func = mod.func("scope")

    def alloc(self, size):
        ptr = self.mod.devmem_alloc(size)
        self.buffers.append(ptr)
        return ptr

    def close(self):
        for ptr in self.buffers:
            self.mod.devmem_free(ptr)

    def launch(self, stream=None):
        _check(_cuda().cuLaunchCooperativeKernel(
            self.func, GRID, 1, 1, 1, 1, 1, 0, ctypes.c_void_p(stream), self.args))

    def execute(self):
        self.launch()
        self.mod.synchronize()

    def run(self, offsets, delta=0, extra=0, invalidators=(), cold=False):
        if len(offsets) < SMS or any(x < 0 or x % 256 or x + extra + 4 > len(DATA)
                                     for x in offsets[:SMS]) or extra not in (0, 64):
            raise ValueError("invalid data offsets")
        ctrl = bytearray(0x100 + SMS * 16)
        for s in range(SMS):
            op = 2 if cold else int(s in invalidators)
            struct.pack_into("<4I", ctrl, 0x100+s*16, 0, op, offsets[s],
                             offsets[(s+delta) % SMS] + extra)
        mod = self.mod
        mod.device_write(self.ctrl, bytes(ctrl))
        mod.device_write(self.out, bytes(GRID * 32))
        self.execute()
        raw = mod.device_read(self.out, GRID * 32)
        seen = set()
        cycles = [0] * SMS
        self.fresh = set()
        for sm, end_sm, role, value, t0, _, t1, _ in struct.iter_unpack("<8I", raw):
            if sm != end_sm or sm >= SMS or role > 1 or (sm, role) in seen:
                raise RuntimeError(("residency or barrier failure", sm, end_sm, role, len(seen)))
            seen.add((sm, role))
            offset = offsets[(sm+delta) % SMS] + extra if role else offsets[sm]
            expected = 0 if cold and not role else WORDS[offset//4]
            if role and self.change and value == (expected ^ self.change):
                self.fresh.add(sm)
            elif value != expected:
                raise AssertionError((sm, role, value, expected))
            if role and t0 == t1:
                raise AssertionError((sm, role, value, expected, t0, t1))
            if role:
                cycles[sm] = (t1 - t0) & 0xffffffff
        return cycles


def topology(filename):
    with open(filename) as f:
        rows = list(csv.DictReader(f))
    if [int(row["sm"]) for row in rows] != list(range(SMS)):
        raise ValueError("expected a dense 170-SM order table")
    return [(int(r["gpc"]), int(r["tpc"])) for r in rows]


def relation(order, a, b):
    if a == b:
        return "sm"
    if order[a] == order[b]:
        return "tpc"
    if order[a][0] == order[b][0]:
        return "gpc"
    return "remote"


def band(cycles):
    return "fast" if cycles < 55 else "middle" if cycles < 220 else "cold"


def scan(probe, mode, repeats, rng):
    # Each row corresponds to a source SM and each column to a reader SM.
    # With no source (cold) there is only a single control row.
    count = 1 if mode == "cold" else SMS
    data = [[[] for _ in range(SMS)] for _ in range(count)]
    offsets = [i * 256 for i in range(256)]
    for _ in range(repeats):
        steps = list(range(count))
        rng.shuffle(steps)
        for step in steps:
            rng.shuffle(offsets)
            if mode == "transfer":
                values = probe.run(offsets, delta=step)
                for reader, value in enumerate(values):
                    data[(reader+step) % SMS][reader].append(value)
            else:
                values = probe.run(offsets, extra=64 if mode == "clear64" else 0,
                                   invalidators=(step,), cold=mode == "cold")
                for reader, value in enumerate(values):
                    data[step][reader].append(value)
    return data


def summarize(writer, matrix, order, path, mode, data):
    groups = defaultdict(list)
    for actor, row in enumerate(data):
        medians = []
        for reader, samples in enumerate(row):
            group = "all" if mode == "cold" else relation(order, actor, reader)
            samples.sort()
            groups[group].append(samples)
            medians.append(samples[len(samples)//2])
        if matrix:
            matrix.writerow([path, mode, actor if mode != "cold" else "", *medians])
    for group, cells in groups.items():
        med = sorted(c[len(c)//2] for c in cells)
        all_times = [v for c in cells for v in c]
        counts = [[band(t) for t in seq] for seq in (med, all_times)]
        writer.writerow([path, mode, group, len(cells), len(all_times),
                         *(med[int(q*(len(med)-1))] for q in (0, .1, .5, .9, 1)),
                         *(x.count(k) for x in counts for k in ("fast", "middle", "cold"))])
        sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", type=Path, default=ORDER)
    parser.add_argument("--matrix", type=Path, help="optional per-SM median cycles CSV")
    parser.add_argument("--paths", nargs="+", choices=PATHS, default=PATHS)
    parser.add_argument("--repeat", type=int, default=7)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.repeat < 1 or args.repeat % 2 == 0:
        parser.error("repeat must be positive and odd")
    order = topology(args.order)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("path mode relation pairs samples min p10 p50 p90 max "
                     "fast middle cold raw_fast raw_middle raw_cold").split())
    rng = random.Random(args.seed)
    out = args.matrix.open("w") if args.matrix else None
    try:
        matrix = csv.writer(out, lineterminator="\n") if out else None
        if matrix:
            matrix.writerow(["path", "mode", "actor", *range(SMS)])
        for path in args.paths:
            probe = Probe(path)
            try:
                for mode in ("cold", "transfer", "clear0", "clear64"):
                    data = scan(probe, mode, args.repeat, rng)
                    summarize(writer, matrix, order, path, mode, data)
            finally:
                probe.close()
    finally:
        if out:
            out.close()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Recheck GB202 scalar GPR forwarding with old and distinguishable operands."""
import argparse
from collections import Counter
from dataclasses import dataclass
import gzip
import json
import re
import struct
import tempfile
from pathlib import Path

import probe_alulite_latency as lite
import probe_aluheavy_latency as heavy
import probe_fmalite_latency as fmal
import probe_fmaheavy_latency as fmah
import probe_fmaheavy_wide_latency as wide
import probe_fp16_latency as packed
from probe_fixed_raw_mio_return import native_template, checked_module, load_image
from assembler.runner import reset_context
from probe_alu_to_imad_raw import sample_inputs
from probe_scalar_raw_chain_recheck import body


@dataclass
class Result:
    name: str
    family: str
    op: object
    reg: int
    original: int


def catalog():
    for family, ops in (("AL", lite.GPR_PRODUCERS), ("AH", heavy.GPR_PRODUCERS),
                        ("FL", fmal.PRODUCERS), ("FH", fmah.PRODUCERS),
                        ("packed", packed.PRODUCERS)):
        for name, op in ops.items():
            yield Result(name, family, op, 40, getattr(op, "fresh", lite.FRESH))
    for name, op in wide.PRODUCERS.items():
        if op.hi is None:
            yield Result(name, "wide", op, 40, op.lo)
        else:
            yield Result(name + ".lo", "wide", op, 40, op.lo)
            yield Result(name + ".hi", "wide", op, 41, op.hi)


# Four input words are R24, R27, R28, R29. Choose nontrivial addends, shifts,
# subword selections and carries so that reading Ra early can be detected.
INT = ((0x3e123415, 0x103, 0x208, 0), (0x40326789, 0x205, 0x106, 0))
FP = ((0x3f400000, 0x40000000, 0x3f000000, 0),
      (0x3fa00000, 0x40400000, 0x3e800000, 0))
HALF = ((0x3c003800, 0x40003e00, 0x38003c00, 0),
        (0x40003e00, 0x42004000, 0x3c003800, 0))
WIDE = ((0x32010203, 0x2578a1eb, 0x3f010203, 0x31012345),
        (0xb1012345, 0x21024689, 0x40345678, 0x3f142536))
SPECIAL = {
    "FSET": ((0x3f000000, 0x3f400000, 0, 0), (0x40300000, 0x3f400000, 0, 0)),
    "IABS": ((0xc0123456, 0, 0, 0), (0xbf234567, 0, 0, 0)),
    "P2R": ((0x55, 0, 0, 0), (0xaa, 0, 0, 0)),
    "SHL": ((0x3e123415, 1, 0, 0), (0x40326789, 3, 0, 0)),
    "SHR": ((0x3e123415, 2, 0, 0), (0x40326789, 5, 0, 0)),
    "FFMA32I": ((0x3f400000, 0, 0x3f000000, 0), (0x3fa00000, 0, 0x3f800000, 0)),
    "FMNMX": ((0x3f400000, 0x40000000, 0, 0), (0x40400000, 0x3fa00000, 0, 0)),
    "IMNMX": ((0x2222, 0x1111, 0, 0), (0x3333, 0x4444, 0, 0)),
    "BMSK": ((8, 7, 0, 0), (19, 5, 0, 0)),
    "SHF": ((0x41253624, 3, 0x3d932056, 0), (0x40716521, 5, 0x46386288, 0)),
    "PRMT": ((0x41253624, 0x3c230536, 0x5410, 0), (0x40716521, 0x46943219, 0x6520, 0)),
    "SGXT": ((0x71234567, 0, 0, 0), (0x81325768, 0, 0, 0)),
    "I2I": ((0x01001002, 0, 0, 0), (0x00000031, 0, 0, 0)),
    "I2IP": ((0x10000203, 0, 0, 0), (0x10000419, 0, 0, 0)),
    "F2IP": ((0x41400000, 0, 0, 0), (0x41b80000, 0, 0, 0)),
    "HSET2": ((0x3c004200, 0x40004000, 0, 0), (0x42003c00, 0x40004000, 0, 0)),
    "HMNMX2": ((0x3c004200, 0x40004000, 0, 0), (0x42003800, 0x40004000, 0, 0)),
    "IMUL32I.WIDE": ((0x32010203, 0, 0, 0), (0xb1012345, 0, 0, 0)),
}


def vectors(r):
    name = r.name.removesuffix(".lo").removesuffix(".hi")
    if name in SPECIAL:
        return SPECIAL[name]
    if name.startswith(("FHADD", "FHFMA")):
        a, b = (0x3f40, 0x3fa0) if "BF16" in name else (0x3a00, 0x3d00)
        if name.startswith("FHADD"):
            return ((a, 0x3f000000, 0, 0), (b, 0x3e800000, 0, 0))
        two, three = (0x4000, 0x4040) if "BF16" in name else (0x4000, 0x4200)
        return ((a, two, 0x3f000000, 0), (b, three, 0x3e800000, 0))
    if r.family == "packed":
        return HALF
    if r.family == "wide":
        return WIDE
    if r.family == "FL" or name in ("FSWZADD", "FMNMX", "FSEL", "F2FP"):
        return FP
    return INT


DETECTORS = {**fmal.CONSUMERS, "IMAD.Rb": "IMAD R50, R60, R40, RZ",
             "IMAD.Rc": "IMAD R50, RZ, R60, R40"}
POISON = 0x45404820
SETTLE = "[7:7:{}:8:1]"
ADDR = "desc[{UR4,UR5}][{R6,R7}"


def old_inputs(r):
    regs = dict.fromkeys((24, 27, 28, 29), 0)
    for setup in r.op.setup:
        if r.name == "P2R":
            regs[24] = 1
        else:
            register, value = re.fullmatch(r"MOV32I R(\d+), (0x[\da-f]+|\d+)", setup).groups()
            regs[int(register)] = int(value, 0)
    return tuple(regs.values())


def kernel(r, detector, gap, coarse, variant):
    legacy = variant == "legacy"
    lines = ["LDCU.64 {UR4,UR5}, c[0x0][0x358];[1:7:{}:1:0]",
             "LDC.64 {R6,R7}, c[0x0][0x380];[2:7:{}:1:0]",
             "MOV32I R10, 0;[7:7:{1,2}:8:1]"]
    if legacy:
        # Retain the original producer PC for the old ALU MOV/IADD3/FADD rows.
        if r.family not in ("AL", "AH") or detector.startswith(("fmaheavy", "IMAD.")):
            lines.append("MOV32I R60, 1;" + SETTLE)
        lines.extend(x + ";" + SETTLE for x in r.op.setup)
    else:
        lines += ["MOV32I R60, 1;" + SETTLE,
                  f"LDG.E.128 {{R24,R25,R26,R27}}, {ADDR}+0x20];[3:7:{{}}:1:1]",
                  f"LDG.E.64 {{R28,R29}}, {ADDR}+0x30];[4:7:{{}}:1:1]",
                  "NOP;[7:7:{3,4}:15:1]"]
        if r.name == "P2R":
            lines.append("R2P PR, R24, 0x1;[7:7:{}:13:1]")
        if variant == "select":
            lines.append("R2P PR, R29, 0x1;[7:7:{}:13:1]")
    poison = lite.POISON if legacy else POISON
    lines.append(f"MOV32I R40, {poison:#x};[7:7:{{}}:15:1]")
    if r.family == "wide":
        lines.append(f"MOV32I R41, {poison:#x};[7:7:{{}}:15:1]")
    inst = r.op.inst
    if variant == "select":
        inst = inst.removesuffix("PT") + "P0"
    if variant == "imm2":
        # The 32I packed forms take the low halfword of each literal.
        inst = inst.replace("0f3f800000", "0f00004000")
    lines += ["NOP;[7:7:{}:15:1]", inst + ";[7:7:{}:1:1]"]
    lines.extend(lite.filler(gap, coarse))
    obs = DETECTORS[detector].replace("R40", f"R{r.reg}")
    lines += [obs + ";" + SETTLE, "NOP;[7:7:{}:15:1]", "NOP;[7:7:{}:15:1]",
              obs.replace("R50", "R51") + ";" + SETTLE]
    for i, reg in enumerate((50, r.reg, 51)):
        lines.append(f"STG.E {ADDR}+{4*i}], R{reg};{SETTLE}")
    return lines


def measure(template, lines, inputs, reps):
    mod = checked_module(load_image(template, lines))
    buf = mod.devmem_alloc(64)
    hist = [Counter() for v in inputs]
    try:
        for rep in range(reps+1):
            order = range(len(inputs))
            for i in (order if rep % 2 else reversed(order)):
                a,b,c,d = inputs[i]
                mod.device_write(buf, b'\xa5' * 32 + struct.pack("<6I", a,0,0,b,c,d))
                mod.launch("rfprobe", grid=(1,), block=(1,), args=[buf, 0])
                mod.synchronize()
                v = struct.unpack("<3I", mod.device_read(buf, 12))
                if rep:
                    hist[i][v] += 1
    finally:
        mod.devmem_free(buf)
    return [[[a,b,c,n] for (a,b,c),n in sorted(h.items())] for h in hist]


def focus_cases(template, reps):
    # For selectors the GPR inputs stay fixed; only P0 changes. For mixed
    # precision the low bits of Ra stay fixed while independently varying
    # its upper bits and the other arithmetic input.
    results = []
    for r in catalog():
        if r.name in ("SEL", "FSEL"):
            variant = "select"
            inputs = [(0x3f123456, 0x40654321, 0, pred) for pred in (0, 1)]
        elif r.name.startswith(("FHADD", "FHFMA")):
            variant = "upper"
            bf = "BF16" in r.name
            low = 0x3f40 if bf else 0x3a00
            b = 0x4000  # 2.0 in both FP16 and BF16
            if r.name.startswith("FHADD"):
                b = 0x3f000000
            inputs = [(upper << 16 | low, b if r.name.startswith("FHFMA") else bias,
                       bias, 0) for upper in (0x3555,0x4210)
                      for bias in (0x3f000000,0x3e800000)]
        else:
            continue
        for obs in ("aluheavy", "fmalite"):
            for gap in (1,2,3,4,5,8,12):
                for coarse in (False, True):
                    hist = measure(template, kernel(r, obs, gap, coarse, variant), inputs, reps)
                    for (a,b,c,d), h in zip(inputs,hist):
                        if variant == "select":
                            expected = a if d else b
                        elif r.name.startswith("FHFMA"):
                            expected = 0x40000000 if c == 0x3f000000 else 0x3fe00000
                        else:
                            expected = 0x3fa00000 if b == 0x3f000000 else 0x3f800000
                        if any(raw != expected or late != expected or
                               (gap >= 8 and early != expected) for early,raw,late,_ in h):
                            raise ValueError((r.name, obs, gap, expected, h))
                    results.append(dict(name=r.name, family=r.family, variant=variant,
                                        observer=obs, gap=gap, coarse=coarse, inputs=inputs, hist=hist))
    return results


def original_cases(template, reps):
    # Replay even the old consumer's scheduling word and the following sample
    # sequence. Only the parameter relocations and final EXIT use the native ABI.
    data = []
    saved = lite.GAPS
    try:
        for r in catalog():
            reset_context()
            builders = {"AL": lite.gpr_source, "AH": heavy.gpr_source, "FL": fmal.source,
                        "FH": fmah.source, "packed": packed.source}
            observers = lite.GPR_CONSUMERS if r.family in ("AL", "AH") else fmal.CONSUMERS
            for obs in observers:
                for gap in range(1, 9):
                    lite.GAPS = [gap]
                    for coarse in (False, True):
                        if r.family == "wide":
                            name = r.name.removesuffix(".lo").removesuffix(".hi")
                            src = wide.source(name, "hi" if r.reg == 41 else "lo", obs, coarse)
                        else:
                            src = builders[r.family](r.name, obs, coarse)
                        hist = sample_inputs(template, body(src), 1, reps, (0,))[0]
                        if gap == 8 and any(word != r.original for word, _ in hist):
                            raise ValueError((r.name, obs, gap, r.original, hist))
                        data.append(dict(name=r.name, observer=obs, gap=gap, coarse=coarse,
                                         expected=r.original, hist=hist))
            print(r.name, flush=True)
    finally:
        lite.GAPS = saved
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    p.add_argument("--reps", type=int, default=6)
    p.add_argument("--calibrate", action="store_true")
    p.add_argument("--original", action="store_true", help="run original probe bodies")
    p.add_argument("--focus", action="store_true", help="distinguish Ra and predicate selection")
    args = p.parse_args()
    if args.reps < 1:
        p.error("--reps must be positive")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    if args.original:
        data = dict(gpu="RTX 5090", reps=args.reps, columns=["sample","launches"],
                    cases=original_cases(template,args.reps))
        args.output.write_bytes(gzip.compress(json.dumps(data).encode(),mtime=0))
        return
    if args.focus:
        data = dict(gpu="RTX 5090", reps=args.reps, columns=["sample","settled GPR",
                    "settled observer","launches"], cases=focus_cases(template,args.reps))
        args.output.write_bytes(gzip.compress(json.dumps(data).encode(),mtime=0))
        return
    results = []
    for r in catalog():
        reset_context()
        print(r.name, flush=True)
        observers = list(fmal.CONSUMERS)
        if r.family in ("AL","AH"):
            observers += ["IMAD.Rb","IMAD.Rc"]
        variants = ["legacy","runtime"]
        if "_32I" in r.name:
            variants.append("imm2")
        for variant in variants:
            inputs = ([old_inputs(r)] if variant == "legacy" else
                      [old_inputs(r), *vectors(r)] if variant == "runtime" else list(vectors(r)))
            gaps = [12] if args.calibrate else [12, *range(1, 9)]
            for obs in observers:
                long_gap = None
                for gap in gaps:
                    for coarse in ((True,) if gap == 12 else (False, True)):
                        lines = kernel(r, obs, gap, coarse, variant)
                        hist = measure(template, lines, inputs, args.reps)
                        references = []
                        for i,h in enumerate(hist):
                            late = {(v[1], v[2]) for v in h}
                            if len(late) != 1:
                                raise ValueError((r.name, obs, gap, i, late))
                            raw, observed = late.pop()
                            if variant != "imm2" and i == 0 and raw != r.original:
                                raise ValueError((r.name, obs, raw, r.original))
                            if gap == 12 and any(v[0] != observed for v in h):
                                raise ValueError((r.name, obs, inputs[i], h))
                            references.append((raw, observed))
                        if long_gap is None:
                            long_gap = references
                        if long_gap != references:
                            raise ValueError((r.name, obs, gap, references, long_gap))
                        results.append(dict(name=r.name, family=r.family, variant=variant,
                                            observer=obs, gap=gap, coarse=coarse, inputs=inputs,
                                            hist=hist))
    data = dict(gpu="RTX 5090", reps=args.reps, columns=["sample","settled GPR",
                "settled observer","launches"], cases=results)
    args.output.write_bytes(gzip.compress(json.dumps(data,separators=(",",":")).encode(),mtime=0))


if __name__ == "__main__":
    main()

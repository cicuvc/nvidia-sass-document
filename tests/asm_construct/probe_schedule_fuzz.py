#!/usr/bin/env python3
"""Differentially test sm120 schedules on seeded, straight-line, one-warp programs.

Run with --help for options. Each batch produces one DRAIN reference kernel
and one kernel per scheduler mode, with identical PCs and data instructions.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
import json
from pathlib import Path
import random
import shlex
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.runner import reset_context
from assembler.sass_schedule import _bracket

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "assembler/latencies/sm120.raw-gap-rules.json"
LANES = 32
ROW = LANES * 4
# R0..7 and UR4..7 are reserved. Only the harness can write an address.
SRC = "desc[{UR4,UR5}][{R2,R3}"
DST = "desc[{UR4,UR5}][{R6,R7}"
UNIFORM = ("UR8", "UR9", "UR10", "UR11")
PRED = ("P0", "P1")
MODES = ("scheduled", "reuse", "experimental")
MMA_TAILS = ("mma-mov", "mov-mma", "mma-mma")
TAILS = ("iadd-fadd", "iadd3-iadd3", "ffma-ffma", "imad-imad", *MMA_TAILS)
CONTROL_MASK = ((1 << 20) - 1) << (105 - 64)  # scheduling + opex reuse [124:105]


@dataclass(frozen=True)
class TensorOp:
    opcode: str
    a_words: int = 4
    b_words: int = 2

    def emit(self, d, a, b, c, e, h):
        if self.opcode.startswith("IMMA."):
            # !UPT discards C even with an explicit live register group.
            return f"{self.opcode} {d},{a}.ROW,{b}.COL,{c},UPT;"
        # Keep the scale byte selector at zero, legal for all three SF families.
        scales = f",{e},{h},URZ" if ".SF." in self.opcode else ""
        return f"{self.opcode} {d},{a},{b},{c}{scales};"


# Dense forms with four-word accumulators. A/B sizes are in physical GPRs.
TENSORS = {
    "hmma": TensorOp("HMMA.16816.F32.BF16"),
    "hmma-f16": TensorOp("HMMA.16816.F32"),
    "hmma-tf32": TensorOp("HMMA.1688.F32.TF32"),
    "imma": TensorOp("IMMA.16832.S8.S8.SAT"),
    "imma-u8": TensorOp("IMMA.16816.U8.U8", 2, 1),
    "qmma": TensorOp("QMMA.16832.F32.E4M3.E4M3"),
    "qmma-sf": TensorOp("QMMA.SF.16832.F32.E4M3.E5M2.E8"),
    "mxqmma": TensorOp("MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X"),
    "omma": TensorOp("OMMA.SF.16864.F32.E2M1.E2M1.E8"),
    "dmma": TensorOp("DMMA.884", 2, 2),
}


def tensor(rng, ops, gprs, recent=(), raw_rate=0, tail=None):
    op = TENSORS[rng.choice(ops)]

    def group(words):
        return "{" + ",".join(words) + "}" if len(words) > 1 else words[0]

    def pick(width):
        start = rng.randrange(len(gprs) // width) * width
        return gprs[start:start + width]

    dest = pick(4)
    acc = dest if tail or rng.randrange(2) else pick(4)
    if recent and rng.random() < raw_rate:
        start = gprs.index(rng.choice(recent[-4:])) // 4 * 4
        if start + 4 <= len(gprs):
            acc = gprs[start:start + 4]
    mma = op.emit(group(dest), group(pick(op.a_words)), group(pick(op.b_words)),
                  group(acc), rng.choice(gprs), rng.choice(gprs))
    # No divergent execution predicates on warp-wide MMA instructions.
    if tail == "mma-mma":
        return [mma, mma], dest
    if tail in ("mma-mov", "mov-mma"):
        word = rng.choice(dest)
        other = rng.choice([r for r in gprs if r not in dest] or [r for r in dest if r != word])
        if tail == "mma-mov":
            return [mma, f"MOV {other},{word};"], dest
        return [f"MOV {word},{other};", mma], dest
    return [mma], dest


@dataclass
class Case:
    seed: int
    inputs: bytes
    init: list[str]
    body: list[str]


def generate(seed, regs, length, mio_rate, guard_rate, raw_rate, tail=None,
             tensor_rate=0, tensor_ops=tuple(TENSORS)):
    rng = random.Random(seed)
    gprs = [f"R{i}" for i in range(8, 8 + regs)]
    pairs = [f"{{{a},{b}}}" for a, b in zip(gprs[::2], gprs[1::2])]
    # Mix ordinary FP32 values and unrestricted bit patterns, per word and lane.
    words = [rng.getrandbits(32) if rng.random() < .3 else
             rng.choice((0x3e800000, 0x3f800000, 0xbf800000)) | rng.getrandbits(23)
             for _ in range(regs * LANES)]
    inputs = struct.pack(f"<{len(words)}I", *words)
    init = [f"UMOV {u},{rng.getrandbits(31):#x};" for u in UNIFORM]
    init += ["ISETP.LT.U32.AND P0,PT,R8,R9,PT;",
             "ISETP.LT.U32.AND P1,PT,R10,R11,PT;",
             "UISETP.LT.U32.AND UP0,UPT,UR8,UR9,UPT;"]
    recent = []
    body = []
    for _ in range(length - (2 if tail else 0)):
        if tensor_rate and rng.random() < tensor_rate:
            fragment, dest = tensor(rng, tensor_ops, gprs, recent, raw_rate)
            body.extend(fragment)
            recent.extend(dest)
            continue
        d, a, b, c = rng.choices(gprs, k=4)
        if recent and rng.random() < raw_rate:
            a = rng.choice(recent[-4:])
        p = rng.choice(PRED)
        if rng.random() < mio_rate:
            op = rng.choice(("BREV", "MUFU", "SHFL", "LDG", "LDG"))
            if op == "LDG":
                text = f"LDG.E {d},{SRC}+{rng.randrange(regs)*ROW:#x}]"
            elif op == "SHFL":
                text = f"SHFL.IDX PT,{d},{a},{rng.randrange(LANES):#x},0x1f"
            elif op == "MUFU":
                text = f"MUFU.RCP {d},{a}"
            else:
                text = f"BREV {d},{a}"
        else:
            op = rng.choice(("IADD", "IADD3", "IMAD", "LOP3", "MOV.64", "IMAD.WIDE",
                             "FFMA", "FADD", "FMUL", "HFMA2", "HADD2", "ISETP",
                             "SEL", "MOV", "uniform", "uniform"))
            if op == "uniform":
                u, x, y, z = rng.choices(UNIFORM, k=4)
                body.append(rng.choice((f"UIADD3 {u},{x},{y},{z};", f"UIMAD {u},{x},{y},{z};",
                                        f"UISETP.LT.U32.AND UP0,UPT,{x},{y},UPT;",
                                        f"USEL {u},{x},{y},UP0;")))
                continue
            if op == "ISETP":
                body.append(f"ISETP.LT.U32.AND {p},PT,{a},{b},PT;")
                continue
            if op in ("MOV.64", "IMAD.WIDE"):
                d = rng.choice(pairs)
                pair = rng.choice(pairs)
                text = (f"MOV.64 {d},{pair}" if op == "MOV.64" else
                        f"IMAD.WIDE.U32 {d},{a},{b},{pair}")
            elif op == "MOV":
                text = f"MOV {d},{rng.choice(UNIFORM)}"
            elif op == "SEL":
                text = f"SEL {d},{a},{b},{p}"
            elif op == "LOP3":
                text = f"LOP3.LUT {d},{a},{b},{c},0x96,!PT"
            elif op == "IADD":
                text = f"IADD {d},PT,{a},{b}"
            elif op == "IADD3":
                text = f"IADD3 {d},PT,PT,{a},{b},{c}"
            elif op in ("FADD", "FMUL", "HADD2"):
                text = f"{op} {d},{a},{b}"
            else:
                text = f"{op} {d},{a},{b},{c}"
        if op != "SHFL" and rng.random() < guard_rate:
            text = rng.choice(("@", "@!")) + p + " " + text
        body.append(text + ";")
        recent.extend(d.strip("{}").split(","))
    if tail in MMA_TAILS:
        fragment, _ = tensor(rng, tensor_ops, gprs, tail=tail)
        body.extend(fragment)
    elif tail:
        # Make the consumer observable even if the prefix happens to be long.
        d, a, b, c = rng.sample(gprs, 4)
        body.extend({
            "iadd-fadd": (f"IADD {d},PT,{a},{b};", f"FADD {c},{d},{b};"),
            "iadd3-iadd3": (f"IADD3 {d},PT,PT,{a},{b},{c};", f"IADD3 {c},PT,PT,{a},{d},{b};"),
            "ffma-ffma": (f"FFMA {d},{a},{b},{c};", f"FFMA {c},{d},{a},{b};"),
            "imad-imad": (f"IMAD {d},{a},{b},{c};", f"IMAD {c},{a},{b},{d};"),
        }[tail])
    return Case(seed, inputs, init, body)


def outputs(regs):
    return [*(f"R{i}" for i in range(8, 8 + regs)), *UNIFORM, *PRED, "UP0"]


def padded_body(body):
    """Leave room for long tensor RAW/WAW gaps before scheduling any version."""
    if not any("MMA." in text for text in body):
        return body

    def conflict(inst, other):
        return (inst.mnemonic.endswith("MMA") and inst.mnemonic != "DMMA"
                and not inst.writes.keys().isdisjoint(other.reads.keys() | other.writes.keys()))

    # A fixed MMA can require 29 cycles. Keep independent neighbors in the
    # window, and leave the scoreboarded DMMA to the normal allocator.
    insts = import_sass("\n".join(body)).instructions
    spaced = []
    for i, inst in enumerate(insts):
        spaced.append(body[i])
        if i+1 < len(insts) and conflict(inst, insts[i+1]):
            spaced.append("NOP;")

    # Plan after separation: replacing the immediate successor with a NOP
    # can itself make a reuse mark eligible. Two stalls with reuse supply
    # only 22 or 26 cycles. Keep identical PCs even when running one mode.
    planned = import_sass("\n".join(spaced)).plan_reuse().function.instructions
    padded = []
    for i, inst in enumerate(planned):
        padded.append(spaced[i])
        if (i+2 < len(planned) and conflict(inst, planned[i+2])
                and (inst.reuse_mask or planned[i+1].reuse_mask)):
            padded.append("NOP;")
    return padded


def layout(cases, regs):
    """One contiguous 128-byte row per register. No stores within the fuzz window."""
    lines = ["LDC.64 {R2,R3},#param(src);", "LDC.64 {R6,R7},#param(dst);",
             "LDCU.64 {UR4,UR5},#spec_const(SLOT_DEFAULT_CDESC);", "S2R R4,SR_TID.X;",
             "IMAD.WIDE.U32 {R2,R3},R4,4,{R2,R3};", "IMAD.WIDE.U32 {R6,R7},R4,4,{R6,R7};",
             "MOV R0,1;", "UMOV UR6,1;"]
    spans = []
    for index, case in enumerate(cases):
        if index:
            lines.append(f"IMAD.WIDE.U32 {{R2,R3}},R0,{regs*ROW},{{R2,R3}};")
        lines.extend(f"LDG.E R{8+i},{SRC}+{i*ROW:#x}];" for i in range(regs))
        lines.extend(case.init)
        lines.append("NOP;")
        start = len(lines)
        lines.extend(padded_body(case.body))
        spans.append((start, len(lines)))
        # Don't req an immediately preceding W1 claim. First drain fixed issue,
        # then wait all six physical SBs, including claims with no later user.
        lines.extend(("NOP;", "NOP;"))
        names = outputs(regs)
        for row, name in enumerate(names):
            src = name
            if name in UNIFORM:
                lines.append(f"MOV R1,{name};")
                src = "R1"
            elif name in PRED:
                lines.append(f"SEL R1,R0,RZ,{name};")
                src = "R1"
            elif name == "UP0":
                lines.extend(("USEL UR7,UR6,URZ,UP0;", "MOV R1,UR7;"))
                src = "R1"
            lines.append(f"STG.E {DST}+{(index*len(names)+row)*ROW:#x}],{src};")
    return lines + ["EXIT;"], spans


def kernel(lines):
    return "#fn fuzz(src<8>, dst<8>) {\n" + "\n".join(lines) + "\n}\n"


def reference(lines):
    # Independent of hazard detection, event liveness, and scoreboard allocation.
    ref = []
    controls = []
    for text, inst in zip(lines, import_sass(kernel(lines)).instructions, strict=True):
        claims = inst.description["controls"]["claims"]
        wr = 0 if "domain" in claims["dst_wr_sb"] else 7
        rd = 1 if "domain" in claims["src_rel_sb"] else 7
        ref.append(f"{text}[{wr}:{rd}:{{0,1}}:0:1]")
        controls.append((wr << 46) | (rd << 49) | (3 << 52))
    baseline = compile_image(ref)
    for pc, (_, hi) in enumerate(baseline.encoded):
        if hi & CONTROL_MASK != controls[pc]:
            raise ValueError(f"i{pc} did not encode the requested DRAIN controls")
    return ref, baseline


@dataclass
class Image:
    source: str
    code: bytes
    encoded: list


def compile_image(lines):
    source = kernel(lines)
    result = assemble_kernel(source, arch="sm120", check_deps=False)
    if len(result.encoded) != len(lines):
        raise ValueError("instruction count changed during assembly")
    return Image(source, result.code, result.encoded)


def build(cases, regs, modes):
    lines, spans = layout(cases, regs)
    ref, baseline = reference(lines)
    images = {"reference": baseline}
    bodies = [import_sass("\n".join(lines[a:b])) for a, b in spans]
    stats = Counter(i.mnemonic for body in bodies for i in body.instructions)
    for mode in modes:
        candidate = ref.copy()
        profile = PROFILE if mode == "experimental" else None
        for (a, b), body in zip(spans, bodies, strict=True):
            scheduled = body.schedule(reuse=mode == "reuse", latency_profile=profile)
            scheduled.verify_schedule(latency_profile=profile)
            for pc, inst in enumerate(scheduled.instructions, a):
                candidate[pc] = lines[pc] + _bracket(inst.complete_controls())
                if inst.reuse_mask:
                    stats["reuse_bits"] += inst.reuse_mask.bit_count()
            if b-a >= 2:
                stall = scheduled.instructions[-2].controls["stall"]
                stats[f"{mode}.penultimate.W{stall}"] += 1
                producer = b-2
                while producer > a and lines[producer] == "NOP;":
                    producer -= 1
                if "MMA." in lines[producer] or "MMA." in lines[b-1]:
                    gap = sum(i.controls["stall"] for i in scheduled.instructions[producer-a:-1])
                    stats[f"{mode}.tail_gap.{gap}"] += 1
            candidate[b] = "NOP;[7:7:{}:0:1]"
            candidate[b+1] = "NOP;[7:7:{0,1,2,3,4,5}:0:1]"
        image = compile_image(candidate)
        for pc, ((lo, hi), (lo2, hi2)) in enumerate(zip(baseline.encoded, image.encoded, strict=True)):
            if lo != lo2 or (hi ^ hi2) & ~CONTROL_MASK:
                raise ValueError(f"{mode} i{pc}: non-control bits changed")
        images[mode] = image
    return images, spans, stats


def difference(expected, actual, cases, regs):
    if len(expected) != len(actual) or len(actual) != len(cases) * len(outputs(regs)) * ROW:
        raise ValueError("unexpected snapshot size")
    if expected == actual:
        return None
    names = outputs(regs)
    for word, (x, y) in enumerate(zip(struct.iter_unpack("<I", expected), struct.iter_unpack("<I", actual))):
        if x != y:
            row, lane = divmod(word, LANES)
            index, pos = divmod(row, len(names))
            return dict(seed=cases[index].seed, case=index, register=names[pos], lane=lane,
                        expected=hex(x[0]), actual=hex(y[0]))


def compare(images, cases, regs, reps, inputs, snapshots):
    size = len(cases) * len(outputs(regs)) * ROW
    module = CudaModule(images["reference"].code)
    with ExitStack() as cleanup:
        src = module.devmem_alloc(len(inputs))
        cleanup.callback(module.devmem_free, src)
        dst = module.devmem_alloc(size)
        cleanup.callback(module.devmem_free, dst)
        module.device_write(src, inputs)
        for mode, image in images.items():
            if mode != "reference":
                module = CudaModule(image.code)
            # Two independent reference launches also detect unwritten rows.
            for rep in range(2 if mode == "reference" else reps):
                module.devmem_set(dst, 0xaaaaaaaa if not snapshots else 0x55555555, size // 4)
                module.launch("fuzz", grid=(1,), block=(LANES,), args=[src, dst])
                module.synchronize()
                data = module.device_read(dst, size)
                if not snapshots:
                    snapshots["reference"] = data
                    continue
                diff = difference(snapshots["reference"], data, cases, regs)
                if diff:
                    snapshots["actual"] = data
                    return dict(mode=mode, repetition=rep, gpu=module.device_name, **diff)


def save_failure(directory, images, inputs, snapshots, report):
    directory.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=f"seed-{report['seed']}-", dir=directory))
    # Reproduce the complete batch: trimming earlier cases would move the PCs.
    cmd = ["python3", str(Path(__file__).resolve().relative_to(ROOT))]
    for key, value in report["options"].items():
        if value is None or value is False or key == "artifacts":
            continue
        cmd.append("--" + key.replace("_", "-"))
        if value is not True:
            cmd.extend(value if isinstance(value, list) else [str(value)])
    report["reproduce"] = shlex.join(cmd)
    (path / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (path / "input.bin").write_bytes(inputs)
    for name, image in images.items():
        (path / f"{name}.sass").write_text(image.source)
        (path / f"{name}.cubin").write_bytes(image.code)
    for name, data in snapshots.items():
        (path / f"{name}.bin").write_bytes(data)
    return path


def run(args):
    totals = Counter()
    launches = 0
    for first in range(0, args.cases, args.batch_size):
        seeds = range(args.seed + first, args.seed + min(first + args.batch_size, args.cases))
        cases = [generate(seed, args.regs, args.length, args.mio_rate, args.guard_rate, args.raw_rate,
                          args.tail, args.tensor_rate, args.tensor_ops)
                 for seed in seeds]
        inputs = b"".join(c.inputs for c in cases)
        snapshots = {}
        images = {}
        spans = []
        report = dict(seed=seeds.start, options={**vars(args), "artifacts": str(args.artifacts),
                                                "seed": seeds.start, "cases": len(cases)})
        try:
            images, spans, stats = build(cases, args.regs, args.modes)
            totals.update(stats)
            if not args.cpu_only:
                diff = compare(images, cases, args.regs, args.reps, inputs, snapshots)
                if diff:
                    report.update(diff, spans=spans)
                    path = save_failure(args.artifacts, images, inputs, snapshots, report)
                    print(f"FAIL {diff}  artifacts={path}", file=sys.stderr)
                    return 1
                launches += 2 + len(args.modes) * args.reps
                # CudaModule shares a process-wide context and does not unload modules.
                if (first // args.batch_size + 1) % 32 == 0:
                    reset_context()
        except Exception as exc:
            report.update(error=repr(exc), spans=spans)
            path = save_failure(args.artifacts, images, inputs, snapshots, report)
            (path / "unscheduled.sass").write_text(kernel(layout(cases, args.regs)[0]))
            print(f"ERROR batch seed={seeds.start}  artifacts={path}", file=sys.stderr)
            raise
        print(f"seeds {seeds.start}..{seeds.stop-1} OK", flush=True)
    print(json.dumps(dict(cases=args.cases, launches=launches, counts=totals), sort_keys=True))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0, help="first of consecutive case seeds")
    parser.add_argument("--cases", type=int, default=16)
    parser.add_argument("--batch-size", type=int, default=8, help="cases packed in one kernel")
    parser.add_argument("--length", type=int, default=64, help="instructions per case")
    parser.add_argument("--regs", type=int, default=16, help="even GPR pool size, 4..128")
    parser.add_argument("--tensor-rate", type=float, default=0, help="MMA probability (default 0 keeps scalar seeds)")
    parser.add_argument("--tensor-ops", nargs="+", choices=TENSORS, default=list(TENSORS),
                        help="forms sampled for random MMA and directed MMA tails")
    parser.add_argument("--mio-rate", type=float, default=.25, help="LDG/BREV/SHFL/MUFU probability among non-MMA ops")
    parser.add_argument("--guard-rate", type=float, default=.15, help="predicate eligible operations")
    parser.add_argument("--raw-rate", type=float, default=.65, help="bias source A toward recent writes")
    parser.add_argument("--tail", choices=TAILS, help="force the last two instructions to form this RAW edge")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=["scheduled", "reuse"])
    parser.add_argument("--reps", type=int, default=4, help="launches per candidate")
    parser.add_argument("--cpu-only", action="store_true", help="generate, schedule and encode only")
    parser.add_argument("--artifacts", type=Path, default=Path("schedule-fuzz-failures"))
    args = parser.parse_args()
    if min(args.cases, args.batch_size, args.length, args.reps) < 1:
        parser.error("counts must be positive")
    if args.tail and args.length < 2:
        parser.error("--tail requires --length >= 2")
    if args.regs % 2 or not 4 <= args.regs <= 128:
        parser.error("--regs must be even and in 4..128")
    if not all(0 <= rate <= 1 for rate in (args.tensor_rate, args.mio_rate, args.guard_rate, args.raw_rate)):
        parser.error("rates must be in [0,1]")
    if min(args.cases, args.batch_size) * len(outputs(args.regs)) * ROW > 1 << 23:
        parser.error("batch too large for load/store displacements")
    args.modes = list(dict.fromkeys(args.modes))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())

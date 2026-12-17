#!/usr/bin/env python3
"""Differentially test sm120 schedules on seeded one-warp programs.

Run with --help for options. Each batch produces one DRAIN reference kernel
and one kernel per scheduler mode, with identical PCs and data instructions.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cache
from itertools import chain, combinations, product
import json
import multiprocessing
from pathlib import Path
import random
import shlex
import struct
import sys
import tempfile
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import schedule_fuzz_cfg as flow
import schedule_fuzz_memory as mem
from assembler import CudaModule, assemble_kernel, import_sass
from assembler.runner import reset_context
from assembler.sass_schedule import _bracket
from assembler.scheduling_profile import PROFILE as SM120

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
BODY_DRAINS = ("NOP;[7:7:{}:0:1]", "NOP;[7:7:{0,1,2,3,4,5}:0:1]")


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
    memory: bool = False
    cfg: flow.Plan | None = None


def generate(seed, regs, length, mio_rate, guard_rate, raw_rate, tail=None,
             tensor_rate=0, tensor_ops=tuple(TENSORS), memory=False, cfg=None, cfg_mask=None,
             cfg_uniform_loop=False):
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
    if memory:
        body = mem.window(rng, regs, guard_rate) + body
    plan = None
    if cfg:
        plan, prefix = flow.generate(seed, cfg, cfg_mask, regs, tensor_rate if "hmma" in tensor_ops else 0,
                                     cfg_uniform_loop)
        body = prefix + body
    return Case(seed, inputs, init, body, memory, plan)


def outputs(regs, memory=False, cfg=False):
    return [*(f"R{i}" for i in range(8, 8 + regs)), *UNIFORM, *PRED, "UP0",
            *(flow.ROWS if cfg else ()), *(mem.NAMES if memory else ())]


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
    """Register-major snapshots followed by two optional lane-major STG slots."""
    memory = cases[0].memory
    cfg = bool(cases[0].cfg)
    if any(case.memory != memory or bool(case.cfg) != cfg for case in cases):
        raise ValueError("mixed snapshot layouts")
    rows = len(outputs(regs, memory, cfg))
    names = outputs(regs)
    if cfg:
        names.extend((*flow.REGS, None))  # cfg.store is written inside the body.
    if memory:
        names.extend(mem.CAPTURES + mem.READBACK)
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
        if case.cfg:
            lines.extend(case.cfg.setup((index*rows + names.index(None))*ROW))
        if memory:
            lines.extend(mem.setup(case.seed, (index*rows + len(names))*ROW))
        lines.append("NOP;")
        start = len(lines)
        lines.extend(padded_body(case.body))
        spans.append((start, len(lines)))
        # Don't req an immediately preceding W1 claim. First drain fixed issue,
        # then wait all six physical SBs, including claims with no later user.
        lines.extend(("NOP;", "NOP;"))
        if memory:
            lines.extend(mem.readback())
        for row, name in enumerate(names):
            if name is None:
                continue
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
            lines.append(f"STG.E {DST}+{(index*rows+row)*ROW:#x}],{src};")
    return lines + ["EXIT;"], spans


def kernel(lines, memory=False):
    extra = ", cold<8>, salt<4>" if memory else ""
    header = "#fn fuzz(src<8>, dst<8>" + extra + ") {\n"
    if memory:
        header += "    #pragma SHARED(4096)\n"
    return header + "\n".join(lines) + "\n}\n"


def reference(lines, memory=False):
    # Independent of hazard detection, event liveness, and scoreboard allocation.
    ref = []
    controls = []
    for text, inst in zip(lines, import_sass(kernel(lines, memory)).instructions, strict=True):
        claims = inst.description["controls"]["claims"]
        wr = 0 if "domain" in claims["dst_wr_sb"] else 7
        rd = 1 if "domain" in claims["src_rel_sb"] else 7
        ref.append(f"{text}[{wr}:{rd}:{{0,1}}:0:1]")
        controls.append((wr << 46) | (rd << 49) | (3 << 52))
    baseline = compile_image(ref, memory)
    for pc, (_, hi) in enumerate(baseline.encoded):
        if hi & CONTROL_MASK != controls[pc]:
            raise ValueError(f"i{pc} did not encode the requested DRAIN controls")
    return ref, baseline


@dataclass
class Image:
    source: str
    code: bytes
    encoded: list


def compile_image(lines, memory=False):
    source = kernel(lines, memory)
    result = assemble_kernel(source, arch="sm120", check_deps=False)
    if len(result.encoded) != len(lines):
        raise ValueError("instruction count changed during assembly")
    return Image(source, result.code, result.encoded)


def count_scoreboards(function, stats, bucket):
    live = set()
    for inst in function.instructions:
        c = inst.complete_controls()
        claims = {c.wr_sb, c.rd_sb} - {7}
        stats[bucket + ".dual"] += len(claims) == 2
        stats[bucket + ".multiwait"] += len(c.req_bits) > 1
        stats[bucket + ".reclaim"] += len(c.req_bits & claims)
        live.difference_update(c.req_bits)
        stats[bucket + ".shared"] += len(live & claims)
        live.update(claims)
        if c.rd_sb != 7:
            stats[bucket + ".rd." + inst.mnemonic] += 1


@cache
def scoreboard_pools(count):
    sizes = range(2, 7) if count == "mixed" else (count,)
    pools = [pool for size in sizes for pool in combinations(SM120.boards, size)]
    random.Random("sm120 scoreboard pools").shuffle(pools)
    return tuple(pools)


def scoreboard_sample(case_seed, schedule_seed, count):
    # Seven is coprime to each cycle length (1, 6, 15, 20, 57). Moving
    # either seed by one sweeps the cycle without depending on batch layout.
    pools = scoreboard_pools(count)
    pool = pools[(case_seed + 7 * schedule_seed) % len(pools)]
    rng = random.Random(f"sm120 sb:{case_seed}:{schedule_seed}")
    return rng.getrandbits(64), pool


def count_encoded_boards(words, stats):
    # Only the randomized body contributes. The harness drains all six SBs.
    used = set()
    for _, hi in words:
        wr, rd, req = (hi >> 46) & 7, (hi >> 49) & 7, (hi >> 52) & 63
        used.update((wr, rd))
        if wr != 7 and rd != 7:
            stats[f"sb.dual.{wr}{rd}"] += 1
        if req.bit_count() > 1:
            stats["sb.multiwait." + "".join(str(i) for i in SM120.boards if req & (1 << i))] += 1
    stats["sb.used." + ("".join(map(str, sorted(used - {7}))) or "none")] += 1


def scoreboard_coverage(stats):
    """Distinct nonempty sets and ordered dual claims across all batches."""
    coverage = Counter()
    for key in stats:
        if key.startswith("sb.") and not key.endswith(".none"):
            _, kind, ids = key.split(".")
            coverage[kind if kind == "dual" else f"{kind}.{len(ids)}"] += 1
    return coverage


def build(cases, regs, modes, *, randomize=0, schedule_seed=0, randomize_fields="both", sb_count=6,
          shared_sb_seed=False, cfg_scoreboards="conservative"):
    lines, spans = layout(cases, regs)
    ref, baseline = reference(lines, cases[0].memory)
    images = {"reference": baseline}
    bodies = [import_sass("\n".join(lines[a:b])) for a, b in spans]
    stats = Counter(i.mnemonic for body in bodies for i in body.instructions)
    for case, body in zip(cases, bodies, strict=True):
        if case.cfg:
            stats["cfg." + case.cfg.shape] += 1
            stats["cfg.blocks"] += len(body.blocks)
            if case.cfg.trips:
                stats["cfg.mma"] += case.cfg.mma
                stats["cfg.uniform_loop"] += case.cfg.uniform_loop
            else:
                stats["cfg.mask." + case.cfg.mask] += 1
    boards = randomize_fields in ("scoreboards", "all")
    stalls = randomize_fields != "end-groups"
    end_groups = randomize_fields != "stalls"
    timing_mask = ((15 if stalls else 0) | (16 if end_groups else 0)) << 41
    policies = ("conservative", "bounded") if cfg_scoreboards == "both" else (cfg_scoreboards,)
    cross_cases = {policy: set() for policy in policies}
    for mode, policy in product(modes, policies):
        base = mode if policy == "conservative" else f"{mode}.{policy}"
        profile = PROFILE if mode == "experimental" else None
        options = dict(reuse=mode == "reuse", latency_profile=profile, cfg_scoreboards=policy)
        originals = [body.schedule(**options) for body in bodies]
        for seed in chain([None], range(schedule_seed, schedule_seed + randomize)):
            suffix = "" if seed is None else f".seed-{seed}"
            name = base + suffix
            bucket = base if seed is None else f"{base}.random"
            candidate = ref.copy()
            for case, (a, b), body, original in zip(cases, spans, bodies, originals, strict=True):
                scheduled = original
                if seed is not None and boards:
                    sb_seed, pool = seed, None
                    if not shared_sb_seed:
                        sb_seed, pool = scoreboard_sample(case.seed, seed, sb_count)
                        stats["sb.pool." + "".join(map(str, pool))] += 1
                    scheduled = body.schedule(**options, scoreboard_seed=sb_seed, scoreboard_pool=pool,
                                              scoreboard_count=sb_count if pool is None else len(pool))
                    if not case.cfg:
                        count_scoreboards(scheduled, stats, bucket)
                if seed is None or randomize_fields == "scoreboards":
                    scheduled.verify_schedule(latency_profile=profile)
                else:
                    scheduled = scheduled.randomize_schedule(
                        seed=seed, latency_profile=profile, stalls=stalls, end_groups=end_groups)
                if case.cfg:
                    counts = flow.scoreboard_counts(scheduled, case.cfg)
                    for key, value in counts.items():
                        stats[f"cfgsb.{policy}.{key}"] += value
                        if seed is not None and boards:
                            stats[f"{bucket}.{key}"] += value
                    stats[f"cfgsb.{policy}.{case.cfg.shape}.cross_block"] += counts["cross_block"]
                    if counts["cross_block"]:
                        cross_cases[policy].add(case.seed)
                        stats[f"cfgsb.{policy}.cross_block_schedules"] += 1
                for pc, inst in enumerate(scheduled.instructions, a):
                    candidate[pc] = lines[pc] + _bracket(inst.complete_controls())
                    if seed is None and inst.reuse_mask and policy == policies[0]:
                        stats["reuse_bits"] += inst.reuse_mask.bit_count()
                if b-a >= 2:
                    stall = scheduled.instructions[-2].controls["stall"]
                    stats[f"{bucket}.penultimate.W{stall}"] += 1
                    producer = b-2
                    while producer > a and lines[producer] == "NOP;":
                        producer -= 1
                    if "MMA." in lines[producer] or "MMA." in lines[b-1]:
                        gap = sum(i.controls["stall"] for i in scheduled.instructions[producer-a:-1])
                        stats[f"{bucket}.tail_gap.{gap}"] += 1
                candidate[b:b+2] = BODY_DRAINS
            image = compile_image(candidate, cases[0].memory)
            parent = baseline if seed is None else images[base]
            mask = CONTROL_MASK if seed is None else timing_mask
            if seed is not None and boards:
                mask |= 0xfff << 46  # wr, rd, req. Keep reuse identical.
                for a, b in spans:
                    count_encoded_boards(image.encoded[a:b], stats)
            for pc, ((lo, hi), (lo2, hi2)) in enumerate(zip(parent.encoded, image.encoded, strict=True)):
                if lo != lo2 or (hi ^ hi2) & ~mask:
                    raise ValueError(f"{name} i{pc}: unexpected change outside allowed controls")
                if policy == "bounded" and cfg_scoreboards == "both":
                    # Same physical coloring and reuse plan. Only the waits
                    # and consequent timing decisions may differ.
                    old_lo, old_hi = images[mode + suffix].encoded[pc]
                    if old_lo != lo2 or (old_hi ^ hi2) & ~((31 << 41) | (63 << 52)):
                        raise ValueError(f"{name} i{pc}: unpaired CFG schedule")
                    stats["cfgsb.req_removed"] += ((old_hi & ~hi2) >> 52 & 63).bit_count()
                    stats["cfgsb.req_added"] += ((hi2 & ~old_hi) >> 52 & 63).bit_count()
                if seed is not None:
                    if boards:
                        stats["changed_claims"] += bool((hi ^ hi2) & (63 << 46))
                        stats["changed_waits"] += bool((hi ^ hi2) & (63 << 52))
                    stats["changed_stalls"] += bool((hi ^ hi2) & (15 << 41))
                    stats["changed_end_groups"] += bool((hi ^ hi2) & (1 << 45))
            images[name] = image
    if cases[0].cfg:
        for policy, seeds in cross_cases.items():
            stats[f"cfgsb.{policy}.cross_block_cases"] = len(seeds)
    return images, spans, stats


def difference(expected, actual, cases, regs):
    names = outputs(regs, cases[0].memory, cases[0].cfg)
    if len(expected) != len(actual) or len(actual) != len(cases) * len(names) * ROW:
        raise ValueError("unexpected snapshot size")
    if expected == actual:
        return None
    for word, (x, y) in enumerate(zip(struct.iter_unpack("<I", expected), struct.iter_unpack("<I", actual))):
        if x != y:
            row, lane = divmod(word, LANES)
            index, pos = divmod(row, len(names))
            base = len(names) - mem.GLOBAL_ROWS
            if cases[index].memory and pos >= base:
                lane, component = divmod(((pos-base) % 4)*LANES + lane, 4)
                pos = base + (pos-base)//4*4 + component
            return dict(seed=cases[index].seed, case=index, register=names[pos], lane=lane,
                        expected=hex(x[0]), actual=hex(y[0]))


def check_cfg_reference(data, cases, regs):
    """Check lane paths and directed hazard results before trusting DRAIN."""
    if not cases[0].cfg:
        return
    rows = len(outputs(regs, cases[0].memory, True))
    for index, case in enumerate(cases):
        start = index * rows + len(outputs(regs))
        for lane in range(LANES):
            for j, expected in enumerate(case.cfg.expected(case.inputs, lane)):
                got, = struct.unpack_from("<I", data, (start+j)*ROW + lane*4)
                if got != expected:
                    return dict(seed=case.seed, case=index, register=flow.ROWS[j], lane=lane,
                                expected=hex(expected), actual=hex(got), oracle="host")


def compare(images, cases, regs, reps, inputs, snapshots):
    memory = cases[0].memory
    size = len(cases) * len(outputs(regs, memory, cases[0].cfg)) * ROW
    module = CudaModule(images["reference"].code)
    with ExitStack() as cleanup:
        src = module.devmem_alloc(len(inputs))
        cleanup.callback(module.devmem_free, src)
        # Keep the primary and alternate STG addresses in the same high
        # word even if only half of a MOV.64 overwrite becomes visible.
        alignment = 1 << (size-1).bit_length() if memory else 1
        raw = module.devmem_alloc(size + alignment - 1)
        cleanup.callback(module.devmem_free, raw)
        dst = (raw + alignment - 1) & -alignment
        module.device_write(src, inputs)
        base = mem.arena(module, cleanup) if memory else None
        launch = 0
        for mode, image in images.items():
            if mode != "reference":
                module = CudaModule(image.code)
            # Two independent reference launches also detect unwritten rows.
            for rep in range(2 if mode == "reference" else reps):
                module.devmem_set(dst, 0xaaaaaaaa if not snapshots else 0x55555555, size // 4)
                extra = mem.params(base, launch) if memory else []
                module.launch("fuzz", grid=(1,), block=(LANES,), args=[src, dst, *extra])
                launch += 1
                module.synchronize()
                data = module.device_read(dst, size)
                if not snapshots:
                    snapshots["reference"] = data
                    diff = check_cfg_reference(data, cases, regs)
                    if diff:
                        return dict(mode=mode, repetition=rep, gpu=module.device_name, **diff)
                    continue
                diff = difference(snapshots["reference"], data, cases, regs)
                if diff:
                    snapshots["actual"] = data
                    return dict(mode=mode, repetition=rep, gpu=module.device_name, **diff)


def _cfg_worker(sender, images, cases, regs, reps, inputs):
    snapshots = {}
    with sender:
        try:
            diff = compare(images, cases, regs, reps, inputs, snapshots)
        except Exception:
            sender.send((traceback.format_exc(), None, snapshots))
        else:
            sender.send((None, diff, snapshots))


def compare_cfg(images, cases, regs, reps, inputs, snapshots, timeout):
    """Keep the reproducer in the parent if a bad backedge or BSYNC hangs."""
    ctx = multiprocessing.get_context("spawn")
    reader, sender = ctx.Pipe(duplex=False)
    code = {name: Image("", image.code, []) for name, image in images.items()}
    worker = ctx.Process(target=_cfg_worker, args=(sender, code, cases, regs, reps, inputs))
    with reader, sender:
        worker.start()
        sender.close()
        try:
            if not reader.poll(timeout):
                raise TimeoutError(f"CFG GPU batch exceeded {timeout}s")
            error, diff, data = reader.recv()
            snapshots.update(data)
            if error:
                raise RuntimeError(error)
            return diff
        finally:
            worker.join(1)
            if worker.is_alive():
                worker.kill()
                worker.join()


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
                          args.tail, args.tensor_rate, args.tensor_ops, args.memory, args.cfg, args.cfg_mask,
                          args.cfg_uniform_loop)
                 for seed in seeds]
        inputs = b"".join(c.inputs for c in cases)
        snapshots = {}
        images = {}
        spans = []
        report = dict(seed=seeds.start, options={**vars(args), "artifacts": str(args.artifacts),
                                                "seed": seeds.start, "cases": len(cases)})
        if args.cfg:
            report["cfg"] = [vars(c.cfg) for c in cases]
        try:
            images, spans, stats = build(cases, args.regs, args.modes, randomize=args.randomize,
                                         schedule_seed=args.schedule_seed, randomize_fields=args.randomize_fields,
                                         sb_count=args.sb_count, shared_sb_seed=args.shared_sb_seed,
                                         cfg_scoreboards=args.cfg_scoreboards)
            totals.update(stats)
            if not args.cpu_only:
                if args.cfg:
                    diff = compare_cfg(images, cases, args.regs, args.reps, inputs, snapshots, args.cfg_timeout)
                else:
                    diff = compare(images, cases, args.regs, args.reps, inputs, snapshots)
                if diff:
                    report.update(diff, spans=spans)
                    path = save_failure(args.artifacts, images, inputs, snapshots, report)
                    print(f"FAIL {diff}  artifacts={path}", file=sys.stderr)
                    return 1
                launches += 2 + (len(images) - 1) * args.reps
                # CudaModule shares a process-wide context and does not unload modules.
                if not args.cfg and (first // args.batch_size + 1) % 32 == 0:
                    reset_context()
        except Exception as exc:
            report.update(error=repr(exc), spans=spans)
            path = save_failure(args.artifacts, images, inputs, snapshots, report)
            (path / "unscheduled.sass").write_text(kernel(layout(cases, args.regs)[0], args.memory))
            print(f"ERROR batch seed={seeds.start}  artifacts={path}", file=sys.stderr)
            raise
        print(f"seeds {seeds.start}..{seeds.stop-1} OK", flush=True)
    summary = dict(cases=args.cases, launches=launches, counts=totals)
    if args.randomize and args.randomize_fields in ("scoreboards", "all"):
        summary["sb_coverage"] = scoreboard_coverage(totals)
    print(json.dumps(summary, sort_keys=True))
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
    parser.add_argument("--randomize", type=int, default=0, metavar="N",
                        help="test N additional schedules per mode")
    parser.add_argument("--schedule-seed", type=int, default=0, help="first schedule seed, independent of --seed")
    parser.add_argument("--randomize-fields", choices=("both", "stalls", "end-groups", "scoreboards", "all"),
                        default="both", help="both = timing only, all = scoreboard allocation plus timing")
    parser.add_argument("--sb-count", choices=("1", "2", "3", "4", "5", "6", "mixed"), default="6",
                        help="cycle through physical pools of this size, or all sizes 2..6 with mixed")
    parser.add_argument("--shared-sb-seed", action="store_true",
                        help="replay the original fixed-count allocator seed shared across cases")
    parser.add_argument("--cfg", nargs="?", const="mixed", choices=("mixed", *flow.SHAPES),
                        help="prepend a structured control-flow region with directed hazards")
    parser.add_argument("--cfg-mask", choices=flow.MASKS, help="outer branch mask (default cycles by case)")
    parser.add_argument("--cfg-scoreboards", choices=("conservative", "bounded", "both"), default="conservative",
                        help="compare CFG pre-claim wait policies with the same physical counters")
    parser.add_argument("--cfg-uniform-loop", action="store_true",
                        help="use BRA.U.ANY and a header load in fixed-trip loops")
    parser.add_argument("--cfg-timeout", type=int, default=60, help="GPU timeout per CFG batch in seconds")
    parser.add_argument("--memory", action="store_true",
                        help="prepend mixed MIO bursts, LDG WAR/WAW and checked STG/STS/STL overwrites")
    parser.add_argument("--reps", type=int, default=4, help="launches per candidate")
    parser.add_argument("--cpu-only", action="store_true", help="generate, schedule and encode only")
    parser.add_argument("--artifacts", type=Path, default=Path("schedule-fuzz-failures"))
    args = parser.parse_args()
    if args.sb_count != "mixed":
        args.sb_count = int(args.sb_count)
    elif args.shared_sb_seed:
        parser.error("--shared-sb-seed requires a fixed --sb-count")
    if (args.sb_count != 6 or args.shared_sb_seed) and (
            not args.randomize or args.randomize_fields not in ("scoreboards", "all")):
        parser.error("scoreboard options require --randomize N --randomize-fields scoreboards or all")
    if args.cfg_mask and args.cfg not in ("mixed", "diamond", "if", "nested"):
        parser.error("--cfg-mask requires a CFG with an outer branch")
    if args.cfg_scoreboards != "conservative" and not args.cfg:
        parser.error("--cfg-scoreboards requires --cfg")
    if args.cfg_uniform_loop and args.cfg not in ("mixed", "loop", "loop-if"):
        parser.error("--cfg-uniform-loop requires a CFG with a fixed-trip loop")
    if args.cfg and args.sb_count == 1:
        parser.error("--cfg requires at least two counters for dual claims")
    if args.memory and args.sb_count == 1:
        parser.error("--memory requires at least two scoreboards for LDG address WAR and result RAW")
    if args.randomize < 0:
        parser.error("--randomize must be nonnegative")
    if min(args.cases, args.batch_size, args.length, args.reps, args.cfg_timeout) < 1:
        parser.error("counts must be positive")
    if args.tail and args.length < 2:
        parser.error("--tail requires --length >= 2")
    if args.regs % 2 or not 4 <= args.regs <= 128:
        parser.error("--regs must be even and in 4..128")
    if not all(0 <= rate <= 1 for rate in (args.tensor_rate, args.mio_rate, args.guard_rate, args.raw_rate)):
        parser.error("rates must be in [0,1]")
    if min(args.cases, args.batch_size) * len(outputs(args.regs, args.memory, args.cfg)) * ROW > 1 << 23:
        parser.error("batch too large for load/store displacements")
    args.modes = list(dict.fromkeys(args.modes))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())

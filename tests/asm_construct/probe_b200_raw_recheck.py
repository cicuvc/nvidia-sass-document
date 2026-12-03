#!/usr/bin/env python3
"""B200/H100 arithmetic RAW matrices and B200 changed-value isolated forwarding probes."""
import argparse
import base64
import ctypes
import faulthandler
import gzip
import json
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from functools import cache
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler.arch import current
from probe_fixed_raw_mio_return import native_template, load_image
from assembler.runner import _check, _cuda
from probe_alu_to_imad_raw import PROLOGUE, SETTLE, STORE, loop_program
from probe_scalar_raw_chain_recheck import MIXED


@cache
def driver():
    lib = _cuda()
    ptr, size, handle = ctypes.c_uint64, ctypes.c_size_t, ctypes.c_void_p
    lib.cuCtxCreate_v2.argtypes = [ctypes.POINTER(handle), ctypes.c_uint, ctypes.c_int]
    lib.cuCtxDestroy_v2.argtypes = [handle]
    lib.cuModuleLoadData.argtypes = [ctypes.POINTER(handle), ctypes.c_void_p]
    lib.cuModuleUnload.argtypes = [handle]
    lib.cuModuleGetFunction.argtypes = [ctypes.POINTER(handle), handle, ctypes.c_char_p]
    lib.cuLaunchKernel.argtypes = [handle, *([ctypes.c_uint] * 7), handle,
                                   ctypes.POINTER(handle), ctypes.POINTER(handle)]
    lib.cuMemAlloc_v2.argtypes = [ctypes.POINTER(ptr), size]
    lib.cuMemFree_v2.argtypes = [ptr]
    lib.cuMemcpyDtoH_v2.argtypes = [ctypes.c_void_p, ptr, size]
    lib.cuMemcpyHtoD_v2.argtypes = [ptr, ctypes.c_void_p, size]
    return lib


@contextmanager
def context():
    lib = driver()
    _check(lib.cuInit(0))
    dev, ctx = ctypes.c_int(), ctypes.c_void_p()
    _check(lib.cuDeviceGet(ctypes.byref(dev), 0))
    _check(lib.cuCtxCreate_v2(ctypes.byref(ctx), 0, dev))
    try:
        yield
    finally:
        _check(lib.cuCtxDestroy_v2(ctx))


def target_lines(lines):
    if current().name != "sm90":
        return lines
    # The measurement loop is identical. GH100 uses synchronous ULDC and a
    # different parameter area; its variable-latency LDC.64 needs stall >= 2.
    if lines[:len(PROLOGUE)] != PROLOGUE:
        raise ValueError("unexpected probe prologue")
    return ["ULDC.64 {UR4,UR5}, c[0x0][0x208];[7:7:{}:2:1]",
            "LDC.64 {R6,R7}, c[0x0][0x210];[2:7:{}:2:1]",
            "MOV32I R11, 0x7;[7:7:{2}:8:1]", *lines[3:]]


@contextmanager
def module(template, lines):
    lib = driver()
    mod, fn = ctypes.c_void_p(), ctypes.c_void_p()
    _check(lib.cuModuleLoadData(ctypes.byref(mod), load_image(template, target_lines(lines))))
    try:
        _check(lib.cuModuleGetFunction(ctypes.byref(fn), mod, b"rfprobe"))
        yield fn
    finally:
        _check(lib.cuModuleUnload(mod))


def per_lane_store(lines):
    first = next(i for i, line in enumerate(lines) if line.startswith("STG."))
    return lines[:first] + ["S2R R70, SR_TID.X;[5:7:{}:1:1]",
                            "IMAD.WIDE.U32 {R72,R73}, R70, 0x10, {R6,R7};[7:7:{5}:8:1]"] + [
        line.replace("{R6,R7}", "{R72,R73}") for line in lines[first:]]


def sample(mod, lanes, reps, clock, count_lanes=False):
    size = max(512, 16 * lanes)
    api = driver()
    buf = ctypes.c_uint64()
    _check(api.cuMemAlloc_v2(ctypes.byref(buf), size))
    host = (ctypes.c_ubyte * size)()
    hist = Counter()
    try:
        for rep in range(reps + 1):
            fill = bytes([0xa5 if rep % 2 else 0x5a]) * size
            _check(api.cuMemcpyHtoD_v2(buf, fill, size))
            if rep == 0:
                _check(api.cuMemcpyDtoH_v2(host, buf, size))
                if bytes(host) != fill:
                    raise ValueError(("host/device copy control", bytes(host[:16]).hex()))
            arg2 = ctypes.c_uint32(0)
            params = (ctypes.c_void_p * 2)(ctypes.addressof(buf), ctypes.addressof(arg2))
            _check(api.cuLaunchKernel(mod, 1, 1, 1, lanes, 1, 1, 0, None, params, None))
            _check(api.cuCtxSynchronize())
            _check(api.cuMemcpyDtoH_v2(host, buf, size))
            samples = [struct.unpack_from("<3I", host, 16*i) for i in range(lanes)]
            for i in range(lanes):
                if bytes(host[16*i+12:16*i+16]) != fill[:4]:
                    raise ValueError(("guard word overwritten", i, bytes(host[:16]).hex()))
            if count_lanes:
                if rep:
                    hist.update(samples)
                continue
            if len(set(samples)) != 1:
                raise ValueError(("lanes disagree", samples))
            val, a, b = samples.pop()
            if clock and (not (0 < ((b-a) & 0xffffffff) < 10000000) or val == int.from_bytes(fill[:4], "little")):
                raise ValueError(("invalid value or clock window", lanes, rep, hex(val), a, b))
            if rep:
                hist[(val, (b-a) & 0xffffffff) if clock else (val, a, b)] += 1
    finally:
        _check(api.cuMemFree_v2(buf))
    return [[*k, n] for k, n in sorted(hist.items())]


def matrix(template, reps, smoke=False):
    setup = [f"MOV32I R{r}, {v:#x};{SETTLE}" for r, v in
             ((25, 0x34000000), (26, 0x3f800000), (27, 0x1400))]
    for p, q in product(MIXED, repeat=2):
        if smoke and (p, q) != ("FFMA", "IADD"):
            continue
        rows = []
        for gap, pad, independent in product((8, *range(1, 8)), range(4), (False, True)):
            seed = (0x3f803c00, 0x3fa03c40)[pad % 2]
            prod = MIXED[p].format(src="R50", dst="R40")
            cons = MIXED[q].format(src="R42" if independent else "R40", dst="R50")
            lines = loop_program(prod, cons, gap, seed, setup, pad, loops=16)
            for y in ((1, 0) if gap in (3, 4, 5) and pad < 2 else (1,)):
                sched = f"[7:7:{{}}:{gap}:{y}]"
                body = [f"{prod};{sched}" if l.startswith(prod+";") else l for l in lines]
                with module(template, per_lane_store(body)) as mod:
                    expected = seed + (1 if independent else 512)
                    for lanes in (1, 32):
                        hist = sample(mod, lanes, reps, True)
                        if (independent or gap == 8) and any(v != expected for v, t, n in hist):
                            raise ValueError((p, q, gap, pad, independent, lanes, hist))
                        rows.append(dict(p=p, q=q, gap=gap, pc_pad=pad, seed=seed, y=y,
                                         independent=independent, lanes=lanes, expected=expected, hist=hist))
        yield rows


def fpword(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def isolated_producers():
    from probe_aluheavy_latency import GPR_PRODUCERS
    from probe_sm100_fp32x2_latency import PRODUCERS as x2
    ints = ((0x3e123415, 3, 0x208), (0x40326789, 5, 0x106))
    scalar_ops = {
        "IADD3": (GPR_PRODUCERS["IADD3"].inst, lambda a,b,c: a+b+c),
        "LOP3": (GPR_PRODUCERS["LOP3"].inst, lambda a,b,c: a^b^c),
        "SHL": (GPR_PRODUCERS["SHL"].inst, lambda a,b,c: a<<b),
        "IADD": ("IADD R40, PT, R24, R27", lambda a,b,c: a+b),
        "IMAD": ("IMAD R40, R24, R27, R28", lambda a,b,c: a*b+c),
    }
    for name, (inst, op) in scalar_ops.items():
        for vector,(a,b,c) in enumerate(ints):
            yield name, inst, vector, {24:a, 27:b, 28:c}, [(40, op(a,b,c) & 0xffffffff, a)]
    for name in ("FADD", "FFMA", "FADD2", "FMUL2", "FFMA2"):
        for vector, values in enumerate(((0.75, 1.25, 2., 3., 0.5, 0.25),
                                         (1.25, 2.0, 3., 1.5, 0.25, 0.5))):
            a, ah, b, bh, c, ch = values
            regs = {24+i:fpword(v) for i,v in enumerate(values)}
            if name in x2:
                op = {"FADD2":lambda x,y,z:x+y, "FMUL2":lambda x,y,z:x*y,
                      "FFMA2":lambda x,y,z:x*y+z}[name]
                yield name, x2[name].inst, vector, regs, [
                    (40, fpword(op(a,b,c)), fpword(a)),
                    (41, fpword(op(ah,bh,ch)), fpword(ah))]
            else:
                inst = "FADD R40, R24, R26" if name == "FADD" else "FFMA R40, R24, R26, R28"
                yield name, inst, vector, regs, [(40, fpword(a+b if name == "FADD" else a*b+c), fpword(a))]
    for vector,(a,b,expected) in enumerate(((0x3c003800,0x40003e00,0x42004000),
                                            (0x40003e00,0x42004000,0x45004300))):
        yield "HADD2", "HADD2 R40, R24, R27", vector, {24:a,27:b}, [(40,expected,a)]


def isolated(template, reps):
    from probe_alu_to_imad_raw import PROLOGUE, STORE
    from probe_alulite_latency import filler
    from probe_fmalite_latency import CONSUMERS
    rows = []
    observers = dict(CONSUMERS, iadd_plus1="IADD R50, PT, R40, R60")
    for name, inst, vector, regs, halves in isolated_producers():
        setup = PROLOGUE + [f"MOV32I R{reg}, {val:#x};{SETTLE}" for reg,val in regs.items()]
        setup += [f"MOV32I R{reg}, 0x45404820;{SETTLE}" for reg in (40,41)]
        for reg, expected, ra in halves:
            assert expected != ra and expected != 0x45404820
            for q, obs in observers.items():
                use = obs.replace("R40", f"R{reg}")
                reference = None
                for gap in (12, 1, 2, 3, 4, 5, 6, 8):
                    for layout in (("direct",) if gap == 12 else ("direct", "fine", "coarse")):
                        stall = gap if layout == "direct" else 1
                        lines = setup + ["NOP;[7:7:{}:15:1]", f"{inst};[7:7:{{}}:{stall}:1]"]
                        if layout != "direct":
                            lines += filler(gap, layout == "coarse")
                        lines += [f"{use};{SETTLE}", "NOP;[7:7:{}:15:1]",
                                  f"{use.replace('R50', 'R51')};{SETTLE}"]
                        for i, r in enumerate((50,reg,51)):
                            lines.append(f"{STORE}+{4*i}], R{r};{SETTLE}")
                        with module(template, per_lane_store(lines)) as mod:
                            hist = sample(mod, 32, reps, False)
                        late = {c for _,_,c,_ in hist}
                        if len(late) != 1 or any(b != expected for a,b,c,n in hist):
                            raise ValueError((name,vector,reg,q,gap,layout,expected,hist))
                        if reference is None:
                            reference = late.pop()
                            if any(a != reference for a,b,c,n in hist):
                                raise ValueError(("long gap",name,q,hist))
                        elif late != {reference}:
                            raise ValueError(("unstable reference",name,q,hist))
                        rows.append(dict(p=name,q=q,reg=reg,vector=vector,inputs=regs,ra=ra,
                                         settled=expected,expected=reference,layout=layout,gap=gap,hist=hist))
    return rows


def preflight(shell):
    checks = []
    for tag in (0x13579bdf, 0x6248ace0):
        regs = (40, 42, 44)
        values = (tag, tag+1, tag+2)
        lines = PROLOGUE + [f"MOV32I R{r}, {v:#x};{SETTLE}" for r,v in zip(regs, values)]
        lines += [f"{STORE}+{4*i}], R{r};{SETTLE}" for i,r in enumerate(regs)]
        with module(shell, per_lane_store(lines)) as mod:
            for lanes in (1, 32):
                hist = sample(mod, lanes, 1, False)
                if hist != [[*values, 1]]:
                    raise ValueError(("signature", lanes, values, hist))
        checks.append(tag)
    lines = loop_program(MIXED["IADD"].format(src="R50",dst="R40"),
                         MIXED["IADD"].format(src="R40",dst="R50"), 8, 0x3f803c00, [], 0, loops=16)
    with module(shell, per_lane_store(lines)) as mod:
        for lanes in (1,32):
            h = sample(mod, lanes, 2, True)
            if any(v != 0x3f803e00 for v,t,n in h):
                raise ValueError(("IADD safe chain", lanes, h))
    return checks


def pack(data):
    return base64.b64encode(gzip.compress(data, mtime=0)).decode()


def unpack(text):
    return gzip.decompress(base64.b64decode(text, validate=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("smoke", "matrix", "isolated", "fp64"))
    parser.add_argument("--reps", type=int, default=4)
    parser.add_argument("--modal-output", type=Path, help="run on Modal and save gzip JSON locally")
    parser.add_argument("--gpu", choices=("B200", "H100"), default="B200")
    parser.add_argument("--shell", help=argparse.SUPPRESS)
    parser.add_argument("--ptxas", default="/usr/local/cuda/bin/ptxas")
    args = parser.parse_args()
    if args.reps < 1:
        parser.error("positive reps required")
    if args.gpu == "H100" and args.suite == "isolated":
        parser.error("the FP32x2 isolated suite requires B200")
    target, arch = ("sm_90", "sm90") if args.gpu == "H100" else ("sm_100a", "sm100a")
    if args.modal_output:
        from tools.modal_b200_probe import app, run_b200, run_h100
        from tools.strip_cubin_sections import strip_sections
        with tempfile.TemporaryDirectory() as tmp:
            native = native_template(Path(tmp), args.ptxas, target=target)
        stripped = strip_sections(native, [".nv.capmerc.*"], zero_payload=True)
        with app.run():
            print("Modal app", app.app_id, flush=True)
            run = run_h100 if args.gpu == "H100" else run_b200
            result = run.remote(Path(__file__).name,
                                f"{args.suite} --gpu {args.gpu} --reps {args.reps} --shell {pack(stripped)}")
        metadata = {}
        chunks = []
        for line in result.splitlines():
            if line.startswith("PREFLIGHT "):
                metadata = json.loads(line[10:])
            if line.startswith("CHUNK "):
                chunks.append(json.loads(gzip.decompress(base64.b64decode(line[6:], validate=True))))
        rows = [row for part in chunks for row in part["rows"]]
        complete = result.rstrip().endswith("COMPLETE")
        if chunks:
            data = dict(gpu=chunks[0]["gpu"], suite=args.suite, reps=args.reps, rows=rows,
                        complete=complete, preflight=metadata)
            path = args.modal_output if complete else args.modal_output.with_name(
                "partial_" + args.modal_output.name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
            print(data["gpu"], len(rows), "configurations", path)
        if not chunks or not complete:
            diagnostics = [line for line in result.splitlines() if not line.startswith("CHUNK ")]
            raise RuntimeError("\n".join(diagnostics)[-5000:])
        return
    faulthandler.enable()
    gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,driver_version",
                                   "--format=csv,noheader"], text=True).strip()
    if args.gpu not in gpu:
        raise RuntimeError(gpu)
    if current().name != arch:
        raise ValueError(f"expected ASSEMBLER_ARCH={arch}")
    with tempfile.TemporaryDirectory() as tmp:
        remote = native_template(Path(tmp), "/usr/local/cuda/bin/ptxas", target=target)
    candidates = ([("host ptxas, stripped capsule", unpack(args.shell))] if args.shell else [])
    candidates.append(("remote ptxas", remote))
    with context():
        errors = []
        for name, shell in candidates:
            try:
                tags = preflight(shell)
                print("PREFLIGHT", json.dumps(dict(shell=name, tags=tags, prior_failures=errors)), flush=True)
                break
            except (ValueError, RuntimeError) as exc:
                errors.append((name, str(exc)))
        else:
            raise RuntimeError(("shell validation failed", errors))
        if args.suite == "fp64":
            import probe_fp64_raw_chain
            parts = probe_fp64_raw_chain.matrix(shell, args.reps, module, per_lane_store, sample)
        elif args.suite == "isolated":
            parts = [isolated(shell, args.reps)]
        else:
            parts = matrix(shell, args.reps, args.suite == "smoke")
        for rows in parts:
            archive = gzip.compress(json.dumps(dict(gpu=gpu, rows=rows), separators=(",", ":")).encode(), mtime=0)
            print("CHUNK", base64.b64encode(archive).decode(), flush=True)
        print("COMPLETE", flush=True)


if __name__ == "__main__":
    main()

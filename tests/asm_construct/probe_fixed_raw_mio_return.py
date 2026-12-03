#!/usr/bin/env python3
"""GB202 reverse-bank probe. Measure a fixed RAW and a competing MIO wait."""

import argparse
import collections
import csv
import json
import statistics
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble_flat  # noqa: E402
from sassdbg.cubin import _sections  # noqa: E402

FRESH = 0x40200000  # (0.5 * 2 + 0.5) + 1
STALE = 0x40A00000  # 4 + 1
NOP = "NOP;[7:7:{}:1:0]"


def native_template(directory, ptxas, barrier_id=0, padding_stores=0, live_regs=90,
                    target="sm_120"):
    # Keep independent registers live across a CTA barrier. The template
    # supplies a native container, including its register/barrier metadata.
    ptx = f""".version 8.7
.target {target}
.address_size 64
.visible .entry rfprobe(.param .u64 out, .param .u32 contender) {{
.reg .b32 r<{live_regs}>;
.reg .b64 p;
ld.param.u64 p,[out];
"""
    ptx += "\n".join(f"ld.volatile.global.u32 r{i},[p+{4 * i}];" for i in range(live_regs))
    ptx += f"\nbar.sync {barrier_id};\n"
    ptx += "\n".join(f"st.volatile.global.u32 [p+{4 * i}],r{i};" for i in range(live_regs))
    src = directory / "shell.ptx"
    ptx += "\nst.volatile.global.u32 [p],r0;" * padding_stores
    src.write_text(ptx + "\nret;\n}")
    out = directory / "shell.cubin"
    subprocess.run([ptxas, f"-arch={target}", str(src), "-o", str(out)], check=True)
    return out.read_bytes()


def kernel(template, phase, gap, victim, contender, count):
    rd = 40 + (victim == "O")
    dsts = [60 + (contender == "O") + 2 * (i % 14) for i in range(count)]
    guard = "@P6 " if contender == "off" else ""
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:1:0]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:1:0]",
        "LDC R12, c[0x0][0x388];[1:7:{}:1:0]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "SHR R5, R4, 0x5;[7:7:{2}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{0}:8:0]",
        "MOV32I R24, 0x3f000000;[7:7:{}:5:1]",
        "MOV32I R25, 0x40000000;[7:7:{}:5:1]",
        "MOV32I R26, 0x3f000000;[7:7:{}:5:1]",
        f"MOV32I R{rd}, 0x40800000;[7:7:{{}}:5:1]",
        f"MOV32I R{dsts[-1]}, 0;[7:7:{{}}:5:1]",
        "ISETP.NE.AND P6, PT, RZ, RZ, PT;[7:7:{}:13:1]",
        "ISETP.EQ.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
        "ISETP.EQ.AND P1, PT, R5, R12, PT;[7:7:{1}:13:1]",
        "BAR.SYNC 0;[7:7:{}:5:1]",
        "@P0 BRA #label(victim);[7:7:{}:5:1]",
        "@!P1 BRA #label(join);[7:7:{}:5:1]",
    ]
    lines += [NOP] * max(0, -phase)
    lines += ["CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]"]
    for dest in dsts:
        lines.append(f"{guard}SHFL.IDX PT, R{dest}, R24, RZ, 0x1f;[2:7:{{}}:1:0]")
    lines += [
        "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{2}:5:0]",
        f"MOV R35, R{dsts[-1]};[7:7:{{}}:5:1]",
        "BRA #label(join);[7:7:{}:5:1]",
        "#def_label(victim)",
    ]
    lines += [NOP] * max(0, phase)
    lines += [
        "CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
        f"FFMA R{rd}, R24, R25, R26;[7:7:{{}}:{gap}:0]",
        f"FADD R35, R{rd}, 0f3f800000;[7:7:{{}}:5:0]",
        "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:5:0]",
        "#def_label(join)",
        "BAR.SYNC 0;[7:7:{}:5:1]",
        "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}], {R20,R21};[7:7:{3}:8:0]",
        "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+8], {R22,R23};[7:7:{}:8:0]",
        "STG.E.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+0x10], R35;[7:7:{}:8:0]",
        f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+0x14], R{rd};[7:7:{{}}:8:0]",
    ]
    return load_image(template, lines)


def load_image(template, lines):
    # Fall through NOPs after the timings and stores to the original native
    # EXIT. Keep both that PC and the original .nv.info exit record intact.
    encoded = assemble_flat("\n".join(lines))
    sec = next(s for s in _sections(template) if s.name == ".text.rfprobe")
    (exit_pc,) = [
        off
        for off in range(sec.off, sec.off + sec.size, 16)
        if struct.unpack_from("<H", template, off)[0] == 0x794D
    ]
    if sec.off + len(encoded) * 16 > exit_pc:
        raise ValueError("probe exceeds native template")
    (nop,) = assemble_flat(NOP)
    encoded += [nop] * ((exit_pc - sec.off) // 16 - len(encoded))
    image = bytearray(template)
    image[sec.off : exit_pc] = b"".join(struct.pack("<QQ", *w) for w in encoded)
    return bytes(image)


def run(module, warp, reps, off):
    size = 32 * 160
    out = module.devmem_alloc(size)
    samples = collections.Counter()
    mask = (1 << 32) - 1
    try:
        for i in range(reps + 1):
            module.device_write(out, bytes(size))
            module.launch("rfprobe", grid=(1,), block=(160,), args=[out, warp])
            module.synchronize()
            buf = module.device_read(out, size)

            def record(w):
                rows = {
                    struct.unpack_from("<QQII", buf, 32 * (32 * w + lane))
                    for lane in range(32)
                }
                if len(rows) != 1:
                    raise ValueError(f"mixed lanes: {rows}")
                return rows.pop()

            v0, v1, value, final = record(0)
            c0, c1, payload, _ = record(warp)
            if value not in (FRESH, STALE):
                raise ValueError(f"unexpected fixed consumer result {value:#x}")
            if final != 0x3FC00000 or payload != (0 if off else 0x3F000000):
                raise ValueError(f"bad final payloads {final:x}, {payload:x}")
            if i:
                delta = ((v0 - c0 + (1 << 31)) & mask) - (1 << 31)
                samples[(delta, (v1 - v0) & mask, (c1 - c0) & mask, value)] += 1
    finally:
        module.devmem_free(out)
    return samples


def ordered_lines(count, gap, victim, load, prefix_bank, independent):
    """Time an actual SB4 wait after sampling the last fixed result."""
    rd = 40 + (victim == "O")
    operand = 24 if independent else rd
    ld = 54 + (load == "O")
    guard = "@P6 " if load == "off" else ""
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{0,2}:8:0]",
        "LDG.E R12, desc[{UR4,UR5}][{R2,R3}+0x1c];[4:7:{3}:5:1]",
        "ISETP.NE.AND P6, PT, R12, R12, PT;[7:7:{4}:13:1]",
        "MOV32I R24, 0x3f000000;[7:7:{}:5:1]",
        "MOV32I R25, 0x40000000;[7:7:{}:5:1]",
        "MOV32I R26, 0x3f000000;[7:7:{}:5:1]",
        f"MOV32I R{rd}, 0x40800000;[7:7:{{}}:5:1]",
        f"MOV32I R{ld}, 0;[7:7:{{}}:5:1]",
        "CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]",
        f"{guard}LDG.E R{ld}, desc[{{UR4,UR5}}][{{R2,R3}}+0x1c];[4:7:{{}}:1:1]",
    ]
    for i in range(count):
        dest = 60 + (prefix_bank == "O") + 2 * (i % 14)
        lines.append(f"FFMA R{dest}, R24, R25, R26;[7:7:{{}}:1:0:7]")
    lines.extend(
        [
            f"FFMA R{rd}, R24, R25, R26;[7:7:{{}}:{gap}:0:7]",
            f"FADD R35, R{operand}, 0f3f800000;[7:7:{{}}:1:0]",
            "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:1:0]",
            "CS2R {R30,R31}, SR_CLOCKLO;[7:7:{4}:5:0]",
            "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}], {R20,R21};[7:7:{}:8:0]",
            "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+8], {R22,R23};[7:7:{}:8:0]",
            "STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+16], {R30,R31};[7:7:{}:8:0]",
            "STG.E.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+24], R35;[7:7:{}:8:0]",
            f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+28], R{ld};[7:7:{{}}:8:0]",
        ]
    )
    return lines


def ordered_scan(template, args, writer):
    writer.writerow(
        [
            "prefix_ffmas",
            "gap",
            "victim",
            "load",
            "reps",
            "fresh",
            "fixed_median",
            "wait_median",
            "hist_fixed_wait_value_n",
            "prefix_bank",
            "independent",
        ]
    )
    for count in args.prefix:
        for gap in args.gaps:
            for victim in args.victims:
                for load in args.contenders:
                    prefix_bank = victim
                    if args.flip_final:
                        prefix_bank = "O" if victim == "E" else "E"
                    lines = ordered_lines(
                        count, gap, victim, load, prefix_bank, args.independent
                    )
                    module = checked_module(load_image(template, lines))
                    buf = module.devmem_alloc(1024)
                    hist = collections.Counter()
                    seed = 0x12345678
                    try:
                        for rep in range(args.reps + 1):
                            module.device_write(
                                buf, bytes(28) + struct.pack("<I", seed) + bytes(992)
                            )
                            module.launch(
                                "rfprobe", grid=(1,), block=(32,), args=[buf, 0]
                            )
                            module.synchronize()
                            data = module.device_read(buf, 1024)
                            rows = set(struct.iter_unpack("<QQQII", data))
                            if len(rows) != 1:
                                raise ValueError("lane records disagree")
                            start, sampled, waited, value, payload = rows.pop()
                            allowed = (
                                (0x3FC00000,) if args.independent else (FRESH, STALE)
                            )
                            if value not in allowed:
                                raise ValueError(
                                    f"unexpected arithmetic result {value:#x}"
                                )
                            if payload != (0 if load == "off" else seed):
                                raise ValueError(f"bad load result {payload:#x}")
                            if rep:
                                hist[
                                    (
                                        (sampled - start) & 0xFFFFFFFF,
                                        (waited - start) & 0xFFFFFFFF,
                                        value,
                                    )
                                ] += 1
                    finally:
                        module.devmem_free(buf)
                    fixed, waited = (
                        statistics.median(k[i] for k in hist.elements()) for i in (0, 1)
                    )
                    expected = 0x3FC00000 if args.independent else FRESH
                    fresh = sum(
                        n for (_, _, value), n in hist.items() if value == expected
                    )
                    writer.writerow(
                        [
                            count,
                            gap,
                            victim,
                            load,
                            args.reps,
                            fresh,
                            fixed,
                            waited,
                            json.dumps(
                                [list(k) + [v] for k, v in sorted(hist.items())],
                                separators=(",", ":"),
                            ),
                            prefix_bank,
                            args.independent,
                        ]
                    )
                    sys.stdout.flush()


def checked_module(image):
    module = CudaModule(image)
    if "5090" not in module.device_name:
        raise RuntimeError(f"expected RTX 5090, got {module.device_name}")
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    parser.add_argument(
        "--ordered", action="store_true", help="single-warp hot LDG and fixed RAW"
    )
    parser.add_argument(
        "--independent", action="store_true", help="keep FADD source fixed at R24"
    )
    parser.add_argument(
        "--flip-final", action="store_true", help="prefix writes opposite to final FFMA"
    )
    parser.add_argument(
        "--prefix", type=int, nargs="+", default=[0, 12, 20, 24, 28, 32, 36, 40]
    )
    parser.add_argument("--phases", type=int, nargs="+", default=list(range(0, 33, 4)))
    parser.add_argument("--gaps", type=int, nargs="+", default=[3, 4, 5])
    parser.add_argument("--victims", nargs="+", choices=["E", "O"], default=["E", "O"])
    parser.add_argument(
        "--contenders", nargs="+", choices=["E", "O", "off"], default=["E", "O", "off"]
    )
    parser.add_argument("--warps", nargs="+", type=int, choices=[1, 4], default=[4, 1])
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--reps", type=int, default=100)
    args = parser.parse_args()
    if args.reps < 1 or args.count < 1 or any(g not in range(1, 8) for g in args.gaps):
        parser.error("positive reps/count and gaps 1..7 required")
    if (args.independent or args.flip_final) and not args.ordered:
        parser.error("--independent and --flip-final apply to --ordered")
    with tempfile.TemporaryDirectory() as tmp:
        template = native_template(Path(tmp), args.ptxas)
    writer = csv.writer(sys.stdout)
    if args.ordered:
        if min(args.prefix) < 0:
            parser.error("prefix lengths must be nonnegative")
        return ordered_scan(template, args, writer)
    writer.writerow(
        [
            "count",
            "phase",
            "gap",
            "victim",
            "contender",
            "warp",
            "reps",
            "fresh",
            "victim_median",
            "contender_median",
            "hist_delta_vtime_ctime_value_n",
        ]
    )
    for phase in args.phases:
        for gap in args.gaps:
            for victim in args.victims:
                for cont in args.contenders:
                    module = checked_module(
                        kernel(template, phase, gap, victim, cont, args.count)
                    )
                    for warp in args.warps:
                        counts = run(module, warp, args.reps, cont == "off")
                        fresh = sum(
                            n for (*_, value), n in counts.items() if value == FRESH
                        )
                        vt, ct = (
                            statistics.median(k[idx] for k in counts.elements())
                            for idx in (1, 2)
                        )
                        hist = [list(key) + [n] for key, n in sorted(counts.items())]
                        writer.writerow(
                            [
                                args.count,
                                phase,
                                gap,
                                victim,
                                cont,
                                warp,
                                args.reps,
                                fresh,
                                vt,
                                ct,
                                json.dumps(hist, separators=(",", ":")),
                            ]
                        )
                        sys.stdout.flush()


if __name__ == "__main__":
    main()

"""Check HMMA C-tail WAR for a warp competing for RF reads on GB202."""
import argparse
import collections
import gzip
import json
from pathlib import Path
import struct
import tempfile

from probe_fixed_reader_war import TENSOR, ONE, PACKED_ONE, TWO
from probe_fixed_raw_mio_return import checked_module, load_image, native_template


def program(target, gap, warp, traffic, phase, alias):
    dest = target if alias else 48 + target % 2
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "SHR R5, R4, 0x5;[7:7:{2}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{1}:8:0]",
        "ISETP.EQ.AND P0, PT, R5, RZ, PT;[7:7:{}:13:1]",
        f"ISETP.EQ.AND P1, PT, R5, {warp}, PT;[7:7:{{}}:13:1]",
    ]
    for r in [16,17,18,19,20,21,24,25,26,27,48,49,60,61,62,63]:
        val = PACKED_ONE if r < 24 else ONE
        lines.append(f"MOV32I R{r}, {0 if r == target else val:#x};[7:7:{{}}:8:1]")
    lines += [
        "BAR.SYNC 0;[7:7:{0}:5:1]",
        "@P0 BRA #label(victim);[7:7:{}:5:1]",
        "@!P1 BRA #label(join);[7:7:{}:5:1]",
        "CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:5:0]",
    ]
    parity = target % 2 if traffic == "same" else 1 - target % 2
    sources = "RZ, RZ" if traffic == "rz" else f"R{60+parity}, R{62+parity}"
    markers = list(range(68, 84, 2))
    for r in markers:
        lines += [f"FADD RZ, {sources};[7:7:{{}}:1:1:0]"] * 6
        lines.append(f"CS2R {{R{r},R{r+1}}}, SR_CLOCKLO;[7:7:{{}}:1:1]")
    clock_end = "CS2R {R12,R13}, SR_CLOCKLO;[7:7:{}:8:0]"
    save_clock = [
        "STG.E.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+24], R10;[7:7:{}:8:0]",
        "STG.E.STRONG.GPU desc[{UR4,UR5}][{R8,R9}+28], R12;[7:7:{}:8:0]",
    ]
    lines += [clock_end, *save_clock]
    for i, r in enumerate(markers):
        lines.append(f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+{5120+4*i}], R{r};[7:7:{{}}:8:0]")
    lines += ["BRA #label(join);[7:7:{}:5:1]", "#def_label(victim)"]
    lines += ["NOP;[7:7:{}:8:0]"] * phase
    lines += [
        "CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:5:0]",
        TENSOR + f";[7:7:{{}}:{gap}:0]",
        f"MOV32I R{dest}, {TWO:#x};[7:7:{{}}:5:1]",
        clock_end,
        *save_clock,
    ]
    lines += ["NOP;[7:7:{}:8:0]"] * 20
    lines += [
        "STG.E.128.STRONG.GPU desc[{UR4,UR5}][{R8,R9}], {R40,R41,R42,R43};[7:7:{}:8:0]",
        f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+16], R{target};[7:7:{{}}:8:0]",
        f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+20], R{dest};[7:7:{{}}:8:0]",
        "#def_label(join)", "BAR.SYNC 0;[7:7:{}:5:1]",
    ]
    return lines


def run(template, target, gap, warp, traffic, phase, alias, reps):
    mod = checked_module(load_image(template, program(target, gap, warp, traffic, phase, alias)))
    size = 2 * 160 * 32
    buf = mod.devmem_alloc(size)
    hist = collections.Counter()
    try:
        for _ in range(reps):
            mod.device_write(buf, b'\xa5' * size)
            mod.launch("rfprobe", grid=(1,), block=(160,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, size)
            victims = set(struct.iter_unpack("<4f4I", data[:1024]))
            clocks = {struct.unpack_from("<II", data, (32*warp+i)*32+24) for i in range(32)}
            if len(victims) != 1 or len(clocks) != 1:
                raise ValueError((victims, clocks))
            *fragment, src, dst, start, end = victims.pop()
            x = fragment.pop(target-24)
            if fragment != [17.0]*3 or x not in (16.0,18.0) or src != (TWO if alias else 0) or dst != TWO:
                raise ValueError((fragment, x, src, dst))
            if not alias and x != 16:
                raise ValueError("distinct destination changed HMMA")
            begin, finish = clocks.pop()
            delta = (start - begin + 2**31) % 2**32 - 2**31
            vspan = (end-start) % 2**32
            marks = struct.unpack_from("<8I", data, 5120 + 1024 * warp)
            inside = sum((m-start) % 2**32 <= vspan for m in marks)
            hist[(int(x), delta, vspan, (finish-begin)%2**32, inside)] += 1
    finally:
        mod.devmem_free(buf)
    return [list(key) + [n] for key, n in sorted(hist.items())]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reps", type=int, default=60)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas")
    cases = []
    for w in (4, 1):
        for traffic in ("same", "opposite", "rz"):
            for t in (26, 27):
                for g in (7, 8):
                    for ph in (2, 4, 6):
                        for alias in (True, False):
                            hist = run(shell, t, g, w, traffic, ph, alias, args.reps)
                            cases.append(dict(warp=w, traffic=traffic, target=t, gap=g, phase=ph, alias=alias, hist=hist))
    data = dict(hist_columns=["HMMA_C_result", "victim_start_minus_contender_start", "victim_span", "contender_span", "contender_markers_inside_victim", "launches"], cases=cases)
    args.output.write_bytes(gzip.compress(json.dumps(data,separators=(",",":")).encode(),mtime=0))


if __name__ == "__main__":
    main()

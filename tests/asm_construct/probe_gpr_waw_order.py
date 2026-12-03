#!/usr/bin/env python3
"""GB202 GPR WAW: observe the settled destination after two independent writes."""

import argparse
import collections
import csv
import json
import struct
import sys
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template

OLD = 0x41000000  # 8.0
YOUNG = 0x41800000  # 16.0
POISON = 0x40800000
MIO = {"ldg", "shfl", "mufu"}
OLD_OP = {
    "ffma": "FFMA R{rd}, R24, R24, R25",  # 2*2 + 4
    "iadd3": "IADD3 R{rd}, R26, 1, RZ",
    "hmma": "HMMA.16816.F32.BF16 {{R40,R41,R42,R43}}, RZ, RZ, {{R32,R33,R34,R35}}",
    "ldg": "LDG.E R{rd}, desc[{{UR4,UR5}}][{{R10,R11}}]",
    "mufu": "MUFU.RCP R{rd}, R28",
    "shfl": "SHFL.IDX PT, R{rd}, R27, RZ, 0x1f",
}
NEW_OP = {
    "ffma": "FFMA R{rd}, R25, R25, RZ",  # 4*4 + 0
    "iadd3": "IADD3 R{rd}, R30, RZ, RZ",
    "ldg": "LDG.E R{rd}, desc[{{UR4,UR5}}][{{R2,R3}}+0x400]",
    "mufu": "MUFU.RCP R{rd}, R29",
    "shfl": "SHFL.IDX PT, R{rd}, R30, RZ, 0x1f",
}


def source(old, young, mode, alias, parity, gap, pressure, warm_old, old_yield):
    rd = 40 + (parity == "O")
    yd = rd if alias else rd + 4  # same parity, outside HMMA's four-word destination
    old_sb = 4 if old in MIO else 7
    new_sb = 7
    young_wait = ""
    young_stall = 8  # leave room for a fixed-to-MOV RAW before the early snapshot
    if young in MIO:
        new_sb = 4 if mode in ("shared", "reclaim") else 5
        young_wait = str(new_sb)
        young_stall = 4
    req = "4" if mode in ("ordered", "reclaim") else ""
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[3:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[0:7:{}:5:1]",
        "LDC R13, c[0x0][0x388];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{0,2}:8:0]",
        "IMAD.WIDE.U32 {R10,R11}, R13, 1, {R2,R3};[7:7:{1}:8:0]",
        "LDG.E R16, desc[{UR4,UR5}][{R2,R3}+0x400];[0:7:{3}:5:1]",
    ]
    if warm_old:
        lines.append("LDG.E R17, desc[{UR4,UR5}][{R10,R11}];[1:7:{}:5:1]")
    lines.append("NOP;[7:7:{0,1}:5:0]")
    for reg, val in [
        (24, 0x40000000),
        (25, POISON),
        (26, OLD - 1),
        (27, OLD),
        (28, 0x3E000000),
        (29, 0x3D800000),
        (30, YOUNG),
        *((i, OLD) for i in range(32, 36)),
        (rd, POISON),
        (rd + 4, POISON),
    ]:
        lines.append(f"MOV32I R{reg}, {val:#x};[7:7:{{}}:5:1]")

    writes = []
    bank = (parity == "O") ^ pressure.endswith("opposite")
    if pressure.startswith("shfl_"):
        # Distinct SHFL destinations. One real counter tracks the burst.
        for i in range(12):
            lines.append(
                f"SHFL.IDX PT, R{60 + 2 * i + bank}, R27, RZ, 0x1f;[3:7:{{}}:1:0]"
            )
    elif pressure != "none":
        writes = [
            f"FFMA R{60 + 2 * (i % 14) + bank}, R24, R25, R24;[7:7:{{}}:1:0:7]"
            for i in range(32)
        ]
        lines.append(
            f"LDG.E R{52 + int(bank)}, desc[{{UR4,UR5}}][{{R2,R3}}+0x400];[3:7:{{}}:1:1]"
        )
        lines.extend(writes)
    lines.append("CS2R {R20,R21}, SR_CLOCKLO;[7:7:{}:5:0]")
    lines.append(
        OLD_OP[old].format(rd=rd) + f";[{old_sb}:7:{{}}:{min(7, gap)}:{old_yield}]"
    )
    remaining = max(0, gap - 7)
    while remaining:
        step = min(7, remaining)
        lines.append(f"NOP;[7:7:{{}}:{step}:0]")
        remaining -= step
    lines.append(NEW_OP[young].format(rd=yd) + f";[{new_sb}:7:{{{req}}}:{young_stall}:1]")
    lines.extend(writes)
    if old in MIO:
        lines.append(f"MOV R18, R{yd};[7:7:{{{young_wait}}}:5:1]")
    else:
        # Keep the earliest GPR observation away from an outstanding tensor op.
        lines.append(f"MOV R18, RZ;[7:7:{{{young_wait}}}:5:1]")
    lines += [
        "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{}:1:0]",
        "CS2R {R36,R37}, SR_CLOCKLO;[7:7:{3,4,5}:5:0]",
    ]
    lines += ["NOP;[7:7:{}:8:0]"] * 24
    outputs = [(0, 20), (4, 22), (8, 36), (12, 18), (16, rd), (20, yd)]
    if young not in MIO:
        lines.append(f"MOV R19, R{yd};[7:7:{{}}:8:1]")
        outputs.append((24, 19))
    for off, reg in outputs:
        lines.append(
            f"STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R8,R9}}+{off}], R{reg};[7:7:{{}}:8:0]"
        )
    return lines


def measure(mod, alias, reps, fixed_young):
    # Rotate the unprimed old load across separate 4 KiB regions. Check the
    # relative SB endpoints rather than assuming a particular cache residency.
    size = (reps + 3) * 4096
    buf = mod.devmem_alloc(size)
    hist = collections.Counter()
    try:
        mod.devmem_set(buf, OLD, size // 4)
        mod.device_write(buf + 0x400, struct.pack("<I", YOUNG))
        for i in range(reps + 1):
            mod.device_write(buf, bytes(1024))
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, (i + 1) * 4096])
            mod.synchronize()
            rows = set()
            result = mod.device_read(buf, 1024)
            for lane in range(32):
                rows.add(struct.unpack_from("<7I" if fixed_young else "<6I", result, lane * 32))
            if len(rows) != 1:
                raise RuntimeError(f"lane disagreement: {rows}")
            start, newer, both, early, old_dst, new_dst, *late = rows.pop()
            if fixed_young and late[0] != new_dst:
                raise RuntimeError(f"late MOV {late[0]:#x} disagrees with STG {new_dst:#x}")
            if alias:
                if old_dst != new_dst or new_dst not in (OLD, YOUNG):
                    raise RuntimeError(
                        f"unexpected aliased data {old_dst:#x}/{new_dst:#x}"
                    )
            elif (old_dst, new_dst) != (OLD, YOUNG):
                raise RuntimeError(f"distinct destinations {old_dst:#x}/{new_dst:#x}")
            if fixed_young and not alias and early != YOUNG:
                raise RuntimeError(f"fixed-to-MOV control returned {early:#x}")
            if i:
                hist[
                    (
                        early,
                        new_dst,
                        (newer - start) & 0xFFFFFFFF,
                        (both - start) & 0xFFFFFFFF,
                    )
                ] += 1
    finally:
        mod.devmem_free(buf)
    return hist


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--old", choices=OLD_OP, nargs="+", required=True)
    p.add_argument("--young", choices=NEW_OP, nargs="+", default=["ldg", "mufu", "shfl"])
    p.add_argument(
        "--modes",
        choices=["free", "ordered", "shared", "reclaim"],
        nargs="+",
        default=["free"],
    )
    p.add_argument(
        "--pressure",
        choices=["none", "same", "opposite", "shfl_same", "shfl_opposite"],
        nargs="+",
        default=["none"],
    )
    p.add_argument("--parities", choices=["E", "O"], nargs="+", default=["E", "O"])
    p.add_argument("--gaps", type=int, nargs="+", default=[1, 4])
    p.add_argument("--old-yield", type=int, choices=[0, 1], default=0)
    p.add_argument("--warm-old", action="store_true")
    p.add_argument("--reps", type=int, default=100)
    p.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    args = p.parse_args()
    if min(args.gaps) < 1 or args.reps < 1:
        p.error("gaps and reps must be positive")
    if set(args.old) - MIO and set(args.modes) - {"free"}:
        p.error("a fixed producer has no scoreboard to wait or share")
    if set(args.young) - MIO and set(args.modes) & {"shared", "reclaim"}:
        p.error("a fixed overwriter cannot claim a write scoreboard")
    with tempfile.TemporaryDirectory() as temp:
        shell = native_template(Path(temp), args.ptxas)
    writer = csv.writer(sys.stdout)
    writer.writerow(
        "older younger mode pressure parity gap alias warm reps old_wins new_wins hist_early_final_ty_tb_n old_yield".split()
    )
    for old in args.old:
        for young in args.young:
            for mode in args.modes:
                for pressure in args.pressure:
                    for gap in args.gaps:
                        for parity in args.parities:
                            for alias in (False, True):
                                lines = source(
                                    old,
                                    young,
                                    mode,
                                    alias,
                                    parity,
                                    gap,
                                    pressure,
                                    args.warm_old,
                                    args.old_yield,
                                )
                                hist = measure(
                                    checked_module(load_image(shell, lines)),
                                    alias,
                                    args.reps,
                                    young not in MIO,
                                )
                                ow = sum(
                                    v
                                    for (_, out, _, _), v in hist.items()
                                    if out == OLD
                                )
                                writer.writerow(
                                    [
                                        old,
                                        young,
                                        mode,
                                        pressure,
                                        parity,
                                        gap,
                                        int(alias),
                                        int(args.warm_old),
                                        args.reps,
                                        ow,
                                        args.reps - ow,
                                        json.dumps(
                                            [
                                                list(k) + [v]
                                                for k, v in sorted(hist.items())
                                            ],
                                            separators=(",", ":"),
                                        ),
                                        args.old_yield,
                                    ]
                                )
                                sys.stdout.flush()


if __name__ == "__main__":
    main()

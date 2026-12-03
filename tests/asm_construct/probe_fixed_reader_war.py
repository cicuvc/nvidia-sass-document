#!/usr/bin/env python3
"""GB202 GPR WAR: does a fixed reader consume a later overwrite of its source?"""

import argparse
import collections
import gzip
import json
import struct
import tempfile
from pathlib import Path

from probe_fixed_raw_mio_return import checked_module, load_image, native_template

ONE = 0x3f800000
TWO = 0x40000000
PACKED_ONE = 0x3f803f80
WRITERS = {
    "ffma": "FFMA R{}, R52, R53, RZ",
    "iadd3": "IADD3 R{}, R53, RZ, RZ",
    "mov32i": "MOV32I R{}, 0x40000000",
    "mufu": "MUFU.RCP R{}, R54",
    "shfl": "SHFL.IDX PT, R{}, R53, RZ, 0x1f",
    "s2r": "S2R R{}, SR_TID.Y",  # zero for every lane of the 1-D CTA
    "ldg": "LDG.E R{}, desc[{{UR4,UR5}}][{{R2,R3}}+0x400]",
    "hmma": "HMMA.16816.F32.BF16 {}, RZ, RZ, {{R32,R33,R34,R35}}",
}
MIO = {"mufu", "shfl", "ldg", "s2r"}
TENSOR = "HMMA.16816.F32.BF16 {R40,R41,R42,R43}, {R16,R17,R18,R19}, {R20,R21}, {R24,R25,R26,R27}"
POSITIONS = {
    "ffma": [16, 18, 20, 17, 19, 21],
    "iadd3": [16, 18, 20, 17, 19, 21],
    "hmma": [16, 17, 18, 19, 20, 21, 24, 25, 26, 27],
}
STORE = "STG.E.STRONG.GPU desc[{UR4,UR5}][{R8,R9}"


def kernel(reader, target, writer, gap, prefix, mode):
    # Both snapshot controls overwrite an independent register of identical parity.
    # The positive control changes the selected word well before the old reader.
    wide = writer == "hmma"
    distinct = 48 + target % (4 if wide else 2)
    dest = target if mode == "alias" else distinct
    if reader == "hmma":
        op = TENSOR
        inputs = {r: PACKED_ONE if r < 24 else ONE for r in POSITIONS[reader]}
    else:
        regs = [r + target % 2 for r in (16, 18, 20)]
        op = reader.upper() + " R40, " + ", ".join(f"R{r}" for r in regs)
        inputs = dict.fromkeys(regs, ONE)
    old_word, new_word = (TWO, 0) if writer == "s2r" else (0, TWO)
    inputs[target] = new_word if mode == "preload" else old_word
    if wide and mode == "preload":
        for r in inputs:
            if r // 4 == target // 4:
                inputs[r] = TWO
    init = {**inputs, distinct: old_word, 52: ONE, 53: TWO, 54: 0x3f000000}
    # Zero all four output words, including the three unused by scalar readers.
    init.update(dict.fromkeys(range(40, 44), 0))
    if wide:
        init.update(dict.fromkeys(range(32, 36), TWO))
    lines = [
        "LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:5:1]",
        "LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:5:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R8,R9}, R4, 0x20, {R2,R3};[7:7:{1,2}:8:0]",
        "LDG.E R12, desc[{UR4,UR5}][{R2,R3}+0x400];[3:7:{0}:5:1]",
        "NOP;[7:7:{3}:8:0]",
    ]
    lines.extend(f"MOV32I R{r}, {v:#x};[7:7:{{}}:8:1]" for r, v in init.items())
    for i in range(prefix):
        base = 60 + i * 4
        lines.append(f"HMMA.16816.F32.BF16 {{R{base},R{base+1},R{base+2},R{base+3}}}, RZ, RZ, RZ;[7:7:{{}}:1:0]")
    lines.append(op + f";[7:7:{{}}:{gap}:0]")
    sb = 5 if writer in MIO else 7
    operand = dest
    if wide:
        base = dest & ~3
        operand = "{" + ",".join(f"R{r}" for r in range(base, base + 4)) + "}"
    lines.append(WRITERS[writer].format(operand) + f";[{sb}:7:{{}}:5:1]")
    if writer in MIO:
        lines.append("NOP;[7:7:{5}:8:0]")
    lines.extend(["NOP;[7:7:{}:8:0]"] * 32)
    lines.append("STG.E.128.STRONG.GPU desc[{UR4,UR5}][{R8,R9}], {R40,R41,R42,R43};[7:7:{}:8:0]")
    lines.append(STORE + f"+16], R{target};[7:7:{{}}:8:0]")
    lines.append(STORE + f"+20], R{dest};[7:7:{{}}:8:0]")
    return lines


def measure(shell, reader, target, writer, gap, prefix, mode, reps):
    lines = kernel(reader, target, writer, gap, prefix, mode)
    mod = checked_module(load_image(shell, lines))
    buf = mod.devmem_alloc(1028)
    hist = collections.Counter()
    old_word, new_word = (TWO, 0) if writer == "s2r" else (0, TWO)
    try:
        mod.device_write(buf + 1024, struct.pack("<I", TWO))
        for _ in range(reps):
            mod.device_write(buf, bytes([0xa5]) * 1024)
            mod.launch("rfprobe", grid=(1,), block=(32,), args=[buf, 0])
            mod.synchronize()
            data = mod.device_read(buf, 1024)
            snapshot = bytearray()
            for lane in range(32):
                offset = lane * 32
                src, dst = struct.unpack_from("<II", data, offset + 16)
                if src != (old_word if mode == "distinct" else new_word) or dst != new_word:
                    raise ValueError(f"{mode} lane {lane}: final source/writer {src:#x}/{dst:#x}")
                snapshot.extend(data[offset:offset+16])
            hist[bytes(snapshot)] += 1
    finally:
        mod.devmem_free(buf)
    return hist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readers", nargs="+", choices=POSITIONS, default=list(POSITIONS))
    parser.add_argument("--writers", nargs="+", choices=WRITERS, default=list(WRITERS))
    parser.add_argument("--gaps", nargs="+", type=int, default=[1, 2, 4, 8])
    parser.add_argument("--prefixes", nargs="+", type=int, choices=[0, 6], default=[0])
    parser.add_argument("--reps", type=int, default=30)
    parser.add_argument("--ptxas", default="/usr/local/cuda-13.4/bin/ptxas")
    parser.add_argument("--output", type=Path, required=True, help="compressed JSON")
    args = parser.parse_args()
    if args.reps < 1 or any(g not in range(1, 9) for g in args.gaps):
        parser.error("reps must be positive and gaps in 1..8")
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), args.ptxas)
    records, refs, patterns = [], {}, {}
    for reader in args.readers:
        for target in POSITIONS[reader]:
            references = {}
            for writer in args.writers:
                width = 4 if writer == "hmma" else 1
                key = f"{reader}.R{target}.w{width}" + (".zero" if writer == "s2r" else "")
                if key not in references:
                    ref = {}
                    calibration_writer = writer if writer in ("hmma", "s2r") else "mov32i"
                    for mode, label in [("distinct", "old"), ("preload", "new")]:
                        counts = measure(shell, reader, target, calibration_writer, 8, 0, mode, 3)
                        if len(counts) != 1:
                            raise ValueError(f"unstable reference: {reader} R{target} {mode}")
                        ref[counts.popitem()[0]] = label
                    if len(ref) != 2:
                        raise ValueError(f"insensitive operand: {reader} R{target}")
                    references[key] = ref
                    refs[key] = {label: snap.hex() for snap, label in ref.items()}
                ref = references[key]
                for prefix in args.prefixes:
                    for gap in args.gaps:
                        for mode in ("distinct", "alias"):
                            hist = measure(shell, reader, target, writer, gap, prefix, mode, args.reps)
                            result = {}
                            for snap, n in hist.items():
                                label = ref.get(snap)
                                if label is None:
                                    label = patterns.setdefault(snap.hex(), f"partial{len(patterns)}")
                                result[label] = n
                            if mode == "distinct" and result != {"old": args.reps}:
                                raise ValueError(f"unstable distinct control: {reader} R{target} {result}")
                            records.append(dict(reader=reader, target=target, writer=writer, gap=gap,
                                                prefix=prefix, mode=mode, outcomes=result))
        print(f"{reader}: measured", flush=True)
    data = dict(gpu="RTX 5090", reference_lane_order="lane 0..31, R40..43 little-endian",
                references=refs, other_patterns={v: k for k, v in patterns.items()}, cases=records)
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()

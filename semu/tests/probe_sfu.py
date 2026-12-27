"""Raw MUFU edge probes. One 320-thread CTA, assembled only by default.

Use --measure for a native launch or --cli PATH to dump semu results in
the same format. Each row begins with the raw input word, shared by F32,
the high-word F64 seeds, F16 (.H0) and BF16 (.H1).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import random
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402

OPS = "COS SIN EX2 LG2 RCP RSQ RCP64H RSQ64H SQRT TANH".split()
TESTS = [(op, "") for op in OPS] + [
    (op + fmt, lane) for fmt, lane in [(".F16", ".H0"), (".BF16", ".H1")]
    for op in OPS if not op.endswith("64H")
]
STRIDE = 4096


def inputs():
    def cases(fraction):
        # Subnormal/normal crossover, quarter turns, infinities and NaNs.
        unit = 1 << fraction
        inf = 0x8000 - unit
        one = 0x4000 - unit
        return [0, 1, 2, unit // 2, unit - 1, unit, unit + 1, 2 * unit,
                one - 3 * unit, one - 2 * unit, one - unit, one - unit // 2,
                one - 1, one, one + 1, one + unit, one + 2 * unit, inf - 1,
                inf, inf + 1, inf + unit // 2, 0x7fff]

    words = [x | (y << 16) | sign for sign in (0, 0x80008000)
             for x, y in zip(cases(10), cases(7))]
    words += [0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000,
              0x7f7fffff, 0x7f800000, 0xff800000, 0x7fc01234,
              0x7ff00000, 0x3ff00000, 0x40000000, 0x40100000, 0x3fe00000]
    words += [struct.unpack("<I", struct.pack("<f", x))[0] for x in
              (0.125, 0.25, 0.5, 0.75, 1, -0.25, -0.5, -0.75, -1, 2,
               4, 8, 16, 3, 5, 6, 9, 0.1, 0.3, 1048576)]
    words += [(127 - e) << 23 | sign for e in range(1, 44) for sign in (0, 1 << 31)]
    rng = random.Random(73)
    words += [rng.getrandbits(32) for _ in range(320 - len(words))]
    return words


def kernel(arch=120):
    lines = [
        "#fn sfu(p<8>) {", "#pragma MAXREG_COUNT(48)",
        "LDC.64 {R2,R3}, #param(p);[0:7:{}:3:1]",
        "LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:3:1]",
        "S2R R4, SR_TID.X;[2:7:{}:5:1]",
        "IMAD.WIDE.U32 {R6,R7}, R4, 0x4, {R2,R3};[7:7:{0,1,2}:5:1]",
        "LDG.E R8, desc[{UR4,UR5}][{R6,R7}];[0:7:{}:5:1]",
    ]
    for i, (op, lane) in enumerate(TESTS):
        lines.append(f"MUFU.{op} R{10+i}, R8{lane};[0:7:{{0}}:5:1]")
        lines.append(f"STG.E desc[{{UR4,UR5}}][{{R6,R7}}+{STRIDE*(i+1)}], R{10+i};[7:7:{{0}}:5:1]")
    return assemble("\n".join(lines + ["EXIT;[7:7:{}:5:0]", "}"]), arch=f"sm{arch}")


def input_image(words):
    image = bytearray(STRIDE * (len(TESTS) + 1))
    struct.pack_into(f"<{len(words)}I", image, 0, *words)
    return image


def prepare_case(arch, directory):
    """Assemble locally, using the independent GB202 capture as reference."""
    data = Path(__file__).with_name("data") / "mufu_gb202.txt"
    header, *rows = data.read_text().splitlines()
    words = inputs()
    if header.split() != ["input", *(op for op, _ in TESTS)]:
        raise ValueError("unexpected MUFU columns")
    initial = input_image(words)
    reference = initial.copy()
    for i, (line, word) in enumerate(zip(rows, words, strict=True)):
        x, *outputs = (int(cell, 16) for cell in line.split())
        if x != word or len(outputs) != len(TESTS):
            raise ValueError(f"unexpected MUFU row {i}")
        for j, value in enumerate(outputs):
            struct.pack_into("<I", reference, STRIDE * (j + 1) + 4 * i, value)
    arena = Arena()
    ptr = arena.buffer(initial, reference)
    arg = struct.pack("<Q", ptr.offset)
    launch = Launch(arch, "_Z3sfu", (1, 1, 1), (len(words), 1, 1), (1, 1, 1),
                    0, arg.hex(), arena.segments, len(arena.before))
    cubin = kernel(arch)
    launch.save(directory, cubin, arena)
    return (cubin, launch.kernel, launch.grid, launch.block, 0,
            [(True, arg)], bytes(arena.before))


def h100_samples(root):
    case = root / "mufu"
    yield case, prepare_case(90, case)


def run(arch, cubin, words, cli):
    image = input_image(words)
    if cli:
        with tempfile.TemporaryDirectory(prefix="semu-sfu-") as tmp:
            c, m = Path(tmp) / "sfu.cubin", Path(tmp) / "input.bin"
            c.write_bytes(cubin)
            base = 256
            m.write_bytes(bytes(base) + image)
            launch = Launch(arch, "_Z3sfu", (1, 1, 1), (len(words), 1, 1), (1, 1, 1),
                            0, struct.pack("<Q", base).hex(), [], base + len(image))
            result, _ = execute(cli, launch, c, m)
            return result[base:]
    mod = CudaModule(cubin)
    ptr = mod.devmem_alloc(len(image))
    try:
        mod.device_write(ptr, bytes(image))
        mod.launch("sfu", grid=(1,), block=(len(words),), args=[ptr])
        mod.synchronize()
        return mod.device_read(ptr, len(image))
    finally:
        mod.devmem_free(ptr)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arch", choices=(90, 100, 120), type=int, default=120)
    target = p.add_mutually_exclusive_group()
    target.add_argument("--measure", action="store_true")
    target.add_argument("--cli", type=Path)
    args = p.parse_args()
    cubin = kernel(args.arch)
    if args.cli or args.measure:
        words = inputs()
        image = run(args.arch, cubin, words, args.cli)
        print("input", *(op for op, _ in TESTS))
        for i, word in enumerate(words):
            row = [struct.unpack_from("<I", image, STRIDE * (j + 1) + 4 * i)[0]
                   for j in range(len(TESTS))]
            print(f"{word:08x}", *(f"{x:08x}" for x in row))


if __name__ == "__main__":
    main()

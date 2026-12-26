#!/usr/bin/env python3
"""Compile dependent MMA pairs and print static SASS issue gaps.

This reads ptxas scheduling choices. It never loads a cubin or runs a GPU,
and does not measure the minimum safe hardware latency. CUDA 13.1 is the
reference toolchain for the initial model. Run with --keep to inspect
individual cubins, PTX sources and cuobjdump output.
"""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

ARCHES = ("sm_90a", "sm_100a", "sm_120a")
MMA_TYPES = {
    "HMMA": "m16n8k16.row.col.f32.f16.f16.f32",
    "IMMA": "m16n8k32.row.col.s32.s8.s8.s32",
}
# Reference the result via b32 registers so the consumer tests the register
# dependency independently of the interpretation of the accumulator bits.
CONSUMERS = {
    "FADD": "add.f32 %d{i}, %c{i}, %a0;",
    "FFMA": "fma.rn.f32 %d{i}, %c{i}, %a0, %a1;",
    "FSEL": "selp.f32 %d{i}, %c{i}, %a0, %p;",
    "STG": "mov.b32 %d{i}, %c{i};",
    "ACC": None,
}


def kernel(op, consumer):
    mma = "mma.sync.aligned." + MMA_TYPES[op]
    zero = "0" if op == "IMMA" else "0f00000000"
    if consumer == "ACC":
        body = (mma + " {%d0,%d1,%d2,%d3}, {%a3,%a2,%a1,%a0}, "
                "{%b0,%b1}, {%c0,%c1,%c2,%c3};")
    else:
        body = "\n    ".join(CONSUMERS[consumer].format(i=i) for i in range(4))
    return f"""
.visible .entry {op}_{consumer}(.param .u64 out, .param .u64 src, .param .u32 flag) {{
    .reg .b32 %a<4>, %b<2>, %c<4>, %d<4>, %x;
    .reg .u64 %dst, %src;
    .reg .pred %p;
    ld.param.u64 %src, [src];
    ld.param.u64 %dst, [out];
    ld.param.u32 %x, [flag];
    setp.eq.u32 %p, %x, 0;
    ld.global.v4.b32 {{%a0,%a1,%a2,%a3}}, [%src];
    ld.global.v2.b32 {{%b0,%b1}}, [%src+16];
    {mma} {{%c0,%c1,%c2,%c3}}, {{%a0,%a1,%a2,%a3}}, {{%b0,%b1}},
        {{{zero},{zero},{zero},{zero}}};
    {body}
    st.global.v4.b32 [%dst], {{%d0,%d1,%d2,%d3}};
    ret;
}}
"""


def gaps(sass):
    # The 128-bit word is printed as two 64-bit comments. Stall is [108:105].
    word = re.compile(
        r"/\*[0-9a-fA-F]+\*/\s*(?:@\S+\s+)?(\w+)[^;]*?;\s*"
        r"/\*\s*0x[0-9a-fA-F]+\s*\*/\s*/\*\s*0x([0-9a-fA-F]+)\s*\*/"
    )
    results = {}
    for block in re.split(r"Function\s*:\s*", sass)[1:]:
        label = block.split()[0]
        op, consumer = label.split("_", 1)
        target = op if consumer == "ACC" else consumer
        delay = None
        for name, hi in word.findall(block):
            if delay is None:
                if name != op:
                    continue
                delay = 0
            elif name == target:
                results[op, consumer] = delay
                break
            delay += (int(hi, 16) >> 41) & 15
    missing = [(op, c) for op in MMA_TYPES for c in CONSUMERS if (op, c) not in results]
    if missing:
        raise ValueError(f"could not identify scheduled producer/consumer pairs {missing}")
    return results


def probe(directory, arch):
    ptx = directory / f"{arch}.ptx"
    cubin = ptx.with_suffix(".cubin")
    source = f".version 8.8\n.target {arch}\n.address_size 64\n"
    ptx.write_text(source + "".join(kernel(op, c) for op in MMA_TYPES for c in CONSUMERS))
    subprocess.run(["ptxas", "-O3", "-arch=" + arch, ptx, "-o", cubin], check=True)
    sass = subprocess.check_output(["cuobjdump", "-sass", cubin], text=True)
    ptx.with_suffix(".sass").write_text(sass)
    results = gaps(sass)
    for op in MMA_TYPES:
        print(arch, op, *(results[op, c] for c in CONSUMERS), sep="\t")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", action="append", choices=ARCHES)
    parser.add_argument("--keep", type=Path, help="new directory for probe artifacts")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-mma-") as tmp:
        if args.keep:
            args.keep.mkdir(parents=True)
        print("target", "producer", *CONSUMERS, sep="\t")
        for arch in args.arch or ARCHES:
            probe(args.keep or Path(tmp), arch)


if __name__ == "__main__":
    main()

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
from dataclasses import dataclass
from pathlib import Path

ARCHES = ("sm_90a", "sm_100a", "sm_120a")


@dataclass(frozen=True)
class Mma:
    sass: str
    ptx: str
    a_words: int
    b_words: int
    d_words: int = 4


MMA_TYPES = {
    "HMMA": Mma("HMMA.16816", "m16n8k16.row.col.f32.f16.f16.f32", 4, 2),
    "IMMA": Mma("IMMA.16832", "m16n8k32.row.col.s32.s8.s8.s32", 4, 2),
}
SHORT_TYPES = {
    "HMMA1688": Mma("HMMA.1688", "m16n8k8.row.col.f32.f16.f16.f32", 2, 1),
    "IMMA16816": Mma("IMMA.16816", "m16n8k16.row.col.s32.s8.s8.s32", 2, 1),
    "IMMASP16832": Mma("IMMA.SP.16832", "m16n8k32.row.col.s32.s8.s8.s32", 2, 2),
}
# Blackwell ptxas widens this PTX operation into IMMA.16816.
HOPPER_8X8 = Mma("IMMA.8816", "m8n8k16.row.col.s32.s8.s8.s32", 1, 1, 2)
# Reference the result via b32 registers so the consumer tests the register
# dependency independently of the interpretation of the accumulator bits.
CONSUMERS = {
    "FADD": "add.f32 %d{i}, %c{i}, %a0;",
    "FFMA": "fma.rn.f32 %d{i}, %c{i}, %a0, %a1;",
    "FSEL": "selp.f32 %d{i}, %c{i}, %a0, %p;",
    "STG": "mov.b32 %d{i}, %c{i};",
    "ACC": None,
}


def registers(name, count, reverse=False):
    words = [f"%{name}{i}" for i in range(count)]
    return "{" + ",".join(reversed(words) if reverse else words) + "}"


def kernel(op, form, consumer):
    sparse = ".SP." in form.sass
    # Ordered metadata avoids a call to a permutation helper between
    # consecutive sparse operations on Blackwell.
    prefix = "mma.sp::ordered_metadata" if sparse else "mma"
    mma = f"{prefix}.sync.aligned.{form.ptx}"
    suffix = ", %x, 0" if sparse else ""
    a = registers("a", form.a_words)
    b = registers("b", form.b_words)
    c = registers("c", form.d_words)
    d = registers("d", form.d_words)
    zero = "0" if form.sass.startswith("IMMA") else "0f00000000"
    acc = "{" + ",".join([zero] * form.d_words) + "}"
    if consumer == "ACC":
        reverse_a = registers("a", form.a_words, reverse=True)
        body = f"{mma} {d}, {reverse_a}, {b}, {c}{suffix};"
    else:
        body = "\n    ".join(CONSUMERS[consumer].format(i=i) for i in range(form.d_words))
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
    {mma} {c}, {a}, {b}, {acc}{suffix};
    {body}
    st.global.v{form.d_words}.b32 [%dst], {d};
    ret;
}}
"""


def gaps(sass, forms):
    # The 128-bit word is printed as two 64-bit comments. Stall is [108:105].
    word = re.compile(
        r"/\*[0-9a-fA-F]+\*/\s*(?:@\S+\s+)?([\w.]+)[^;]*?;\s*"
        r"/\*\s*0x[0-9a-fA-F]+\s*\*/\s*/\*\s*0x([0-9a-fA-F]+)\s*\*/"
    )
    results = {}
    for block in re.split(r"Function\s*:\s*", sass)[1:]:
        label = block.split()[0]
        op, consumer = label.split("_", 1)
        producer = forms[op].sass
        target = producer if consumer == "ACC" else consumer
        delay = None
        for name, hi in word.findall(block):
            if delay is None:
                if not name.startswith(producer + "."):
                    continue
                delay = 0
            elif name == target or name.startswith(target + "."):
                results[op, consumer] = delay
                break
            elif name.partition(".")[0] in {"CALL", "BRA", "JMP", "RET", "EXIT"}:
                raise ValueError(f"nonlinear schedule in {label} at {name}")
            delay += (int(hi, 16) >> 41) & 15
    missing = [(op, c) for op in forms for c in CONSUMERS if (op, c) not in results]
    if missing:
        raise ValueError(f"could not identify scheduled producer/consumer pairs {missing}")
    return results


def probe(directory, arch, short):
    forms = MMA_TYPES.copy()
    if short:
        forms.update(SHORT_TYPES)
        if arch == "sm_90a":
            forms["IMMA8816"] = HOPPER_8X8
    ptx = directory / f"{arch}.ptx"
    cubin = ptx.with_suffix(".cubin")
    source = f".version 8.8\n.target {arch}\n.address_size 64\n"
    ptx.write_text(source + "".join(kernel(op, form, c)
                                    for op, form in forms.items() for c in CONSUMERS))
    subprocess.run(["ptxas", "-O3", "-arch=" + arch, ptx, "-o", cubin], check=True)
    sass = subprocess.check_output(["cuobjdump", "-sass", cubin], text=True)
    ptx.with_suffix(".sass").write_text(sass)
    results = gaps(sass, forms)
    for op, form in forms.items():
        print(arch, form.sass if short else op, *(results[op, c] for c in CONSUMERS), sep="\t")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", action="append", choices=ARCHES)
    parser.add_argument("--short", action="store_true", help="include shorter and sparse MMA forms")
    parser.add_argument("--keep", type=Path, help="new directory for probe artifacts")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-mma-") as tmp:
        if args.keep:
            args.keep.mkdir(parents=True)
        print("target", "producer", *CONSUMERS, sep="\t")
        for arch in args.arch or ARCHES:
            probe(args.keep or Path(tmp), arch, args.short)


if __name__ == "__main__":
    main()

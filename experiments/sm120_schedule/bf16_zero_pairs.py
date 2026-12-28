"""Compare CS2R zero tuples with stock LLVM and fixed-allocation MOV controls."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from .bf16_4warp import gemm, shape, summarize, versions
from .bf16_ldsm import bare, schedule


SIZES = [(4096, 4096, k) for k in (32, 64, 96, 128, 256)] + [
    (1024,)*3, (2048,)*3, (3840, 4352, 4096), (4096,)*3]
PAIR = re.compile(r"    CS2R \{(R\d+),(R\d+)\}, SRZ;")


def control(sass, wide):
    """Keep all physical assignments, including the LDGSTS address pairs."""
    def mov(match):
        a, b = match.groups()
        if wide:
            return f"    MOV.64 {{{a},{b}}}, RZ;"
        return f"    MOV {a}, RZ;\n    MOV {b}, RZ;"

    source, count = PAIR.subn(mov, bare(sass))
    if count != 64:
        raise ValueError(f"expected 64 CS2R pairs, found {count}")
    text, code = schedule(source)
    if text.split("#def_label")[2:] != sass.split("#def_label")[2:]:
        raise ValueError("MOV control changed the loop or store schedule")
    return dict(sass=text, cubin_sha256=sha256(code).hexdigest(),
                blocks=[b.count(";[") for b in text.split("#def_label")[1:]]), code


def build(dest):
    dest.mkdir(parents=True, exist_ok=True)
    images, cubins, ir_hash = {}, {}, {}

    def save(name, row, code):
        images[name], cubins[name] = row, code
        (dest / f"{name}.sass").write_text(row["sass"])
        (dest / f"{name}.cubin").write_bytes(code)
        print(f"{name:24} {row['blocks']}  {row['sass'].count(' CS2R ')} pairs")

    for stages, late in ((1, False), (2, False), (3, False), (3, True)):
        label = f"stage{stages}" + (".late" if late else "")
        ir = gemm.source(stages, late_ldsm=late)
        ir_hash[label] = sha256(ir.encode()).hexdigest()
        (dest / f"{label}.ll").write_text(ir)
        for enabled in (False, True):
            name = label + (".cs2r" if enabled else ".base")
            original, pinned, patch = versions(stages, "tuned", late_ldsm=late, zero_pairs=enabled)
            for tag, image in ((name, original), (name + ".pinned", pinned)):
                row = summarize(image)
                if row["spills"] or row["frame_bytes"] or len(PAIR.findall(image.sass)) != 64 * enabled:
                    raise ValueError(f"unexpected allocation or accumulator setup in {tag}")
                if image is pinned:
                    row["patch"] = patch
                save(tag, row, image.cubin)
            if name == "stage3.cs2r":
                for bits in (32, 64):
                    save(f"stage3.mov{bits}", *control(original.sass, bits == 64))
    return dict(ir_sha256=ir_hash, images=images), cubins


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("build/bf16-zero-pairs"))
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--sizes", nargs="+", type=shape, default=SIZES, metavar="MxNxK")
    parser.add_argument("--pairs", type=int, default=17)
    parser.add_argument("--seeds", nargs="+", type=int, default=[47, 131, 983])
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be positive")
    archive, cubins = build(args.out_dir)
    if args.gpu:
        from .bf16_4warp_gpu import benchmark
        archive["gpu"] = benchmark(cubins, args.sizes, args.pairs, args.seeds, False)
    with gzip.open(args.out_dir / "results.json.gz", "wt") as f:
        json.dump(archive, f, separators=(",", ":"))


if __name__ == "__main__":
    main()

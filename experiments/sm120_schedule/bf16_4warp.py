"""Build, edit and optionally benchmark the explicit four-warp BF16 pipeline."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

from assembler import assemble_kernel
from sassllvm import compile_ir, select_ir
from sassllvm.editor import Session

gemm = import_module("llvm-sass.examples.bf16_gemm_4warp")
PROBES = {
    "regs216": dict(max_regs=216),
    "no-bank": dict(bank_aware=False),
    "no-reuse": dict(reuse=False),
    "bounded": dict(scoreboards="bounded"),
    "conservative": dict(scoreboards="conservative"),
}


def pin_tiles(kernel):
    """Derive aligned register groups from the actual PHIs, independent of vreg IDs."""
    entry, loop, _ = kernel.blocks
    seed = {v: inst for inst in entry.instructions for v in inst.defs}
    defs = {v: inst for inst in loop.instructions for v in inst.defs}
    accumulators, loads = [], []
    for phi in loop.instructions:
        if not phi.copy or phi.origin != "PHI" or kernel.regs[phi.defs[0]].width != 4:
            continue
        old, snapshot = phi.defs[0], phi.uses[0]
        if snapshot not in seed:
            continue  # The other half of the PHI transfer is on the backedge.
        latch = defs[snapshot]
        last = defs[latch.uses[0]]
        if last.origin == "MMA":
            first = defs[last.uses[-1]]
            if first.origin != "MMA" or first.uses[-1] != old:
                raise ValueError("expected two reductions per accumulator")
            accumulators.append((old, first.defs[0], last.defs[0], snapshot))
        elif last.origin == "MATRIX_LOAD4":
            initial = seed[snapshot].uses[0]
            if seed[initial].origin != "MATRIX_LOAD4":
                raise ValueError("expected an initial x4 matrix load")
            loads.append((initial, old, last.defs[0], snapshot))
    if len(accumulators) != 32 or len(loads) not in (0, 8):
        raise ValueError("unexpected 64x64 warp tile layout")
    # Accumulators live in R0..R127. The first-half operands, if carried
    # across the loop, live in R128..R159. Leave all other decisions free.
    return [dict(op="pin", reg=reg, base=4 * index)
            for index, group in enumerate(accumulators + loads) for reg in group]


def versions(stages, schedule, *, late_ldsm=False, zero_pairs=False):
    """Return the original image and an edit on exactly the same selected order."""
    selected = select_ir(gemm.source(stages, late_ldsm=late_ldsm), zero_pairs=zero_pairs)
    session = Session(selected, order_strategy="default", schedule_mode=schedule)
    original = session.compiled
    edits = pin_tiles(session.kernel)
    result = session.dispatch(dict(op="apply", base=session.revision, edits=edits, compact=True))
    if not result["ok"]:
        raise ValueError(result)
    patch = session.dispatch(dict(op="patch", checked=True))["patch"]
    return original, session.compiled, patch


def summarize(image):
    image.machine.verify_schedule(latency_profile=image.latency_profile)
    if assemble_kernel(image.sass, arch="sm120", strict_deps=True).code != image.cubin:
        raise ValueError("re-assembled cubin differs from the compiler output")
    a = image.allocation
    blocks = image.sass.split("#def_label")[1:]
    loop = blocks[1]
    physical = image.machine.instructions
    reuse = Counter(slot for i in physical if i.mnemonic == "HMMA" for slot in i.reuse_slots)
    return dict(cubin_sha256=sha256(image.cubin).hexdigest(), sass=image.sass,
                blocks=[b.count(";[") for b in blocks], loop_mov=loop.count(" MOV "),
                hmma_reuse=dict(reuse), usage=a.usage, pressure=a.pressure,
                frame_bytes=a.frame_size, spills=len(a.spills),
                hot_conflicts=a.banks.hot_conflicts if a.banks else None)


def build(dest, schedules, *, probe=False, late_ldsm=False):
    dest.mkdir(parents=True, exist_ok=True)
    archive = dict(ir_sha256={}, images={})
    cubins = {}
    for stages in ((3,) if probe else (1, 2, 3)):
        ir = gemm.source(stages, late_ldsm=late_ldsm)
        stem = f"stage{stages}"
        (dest / f"{stem}.ll").write_text(ir)
        archive["ir_sha256"][stem] = sha256(ir.encode()).hexdigest()
        for schedule in schedules:
            original, edited, patch = versions(stages, schedule, late_ldsm=late_ldsm)
            variants = {"": original, ".pinned": edited}
            if probe:
                for label, options in PROBES.items():
                    variants[f".{label}"] = compile_ir(ir, schedule_mode=schedule, **options)
            for suffix, image in variants.items():
                name = f"{stem}.{schedule}{suffix}"
                stats = summarize(image)
                if suffix == ".pinned":
                    (dest / f"{name}.patch.json").write_text(json.dumps(patch, indent=2) + "\n")
                    stats["patch"] = patch
                elif suffix:
                    stats["options"] = PROBES[suffix[1:]]
                archive["images"][name] = stats
                cubins[name] = image.cubin
                (dest / f"{name}.sass").write_text(image.sass)
                (dest / f"{name}.cubin").write_bytes(image.cubin)
                print(f"{name:24} {stats['blocks'][1]:3} loop instructions  "
                      f"{stats['loop_mov']:2} MOV  {stats['usage']['R']} GPR  "
                      f"{stats['spills']} spills")
    return archive, cubins


def add_originals(dest, archive, cubins):
    """Pair each build with the original generated SASS, including its allocation."""
    path = Path(__file__).with_name("bf16-4warp-5090.json.gz")
    with gzip.open(path, "rt") as f:
        previous = json.load(f)["images"]
    hashes = {}
    for name in list(cubins):
        image = previous[name]
        code = assemble_kernel(image["sass"], arch="sm120", strict_deps=True).code
        tag = f"original.{name}"
        hashes[tag] = sha256(code).hexdigest()
        if hashes[tag] != image["cubin_sha256"]:
            raise ValueError(f"{tag} no longer matches the archived cubin")
        (dest / f"{tag}.sass").write_text(image["sass"])
        (dest / f"{tag}.cubin").write_bytes(code)
        cubins[tag] = code
    archive["originals"] = dict(archive=path.name, cubin_sha256=hashes)


def shape(text):
    m, n, k = map(int, text.lower().split("x"))
    gemm.grid(m, n, k)
    return m, n, k


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("build/bf16-4warp"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--schedule", choices=("default", "tuned", "both"), default="tuned")
    mode.add_argument("--probe", action="store_true",
                      help="compare register, reuse and scoreboard options on stage3.tuned")
    parser.add_argument("--compare-original", action="store_true",
                        help="reassemble the first 4-warp SASS archive for a paired comparison")
    parser.add_argument("--late-ldsm", action="store_true",
                        help="place next-tile LDSM after each four-HMMA column in multistage IR")
    parser.add_argument("--gpu", action="store_true", help="check and time using NumPy and sm_120")
    parser.add_argument("--cublas", action="store_true", help="run on GPU and include cuBLAS")
    parser.add_argument("--sizes", nargs="+", type=shape, metavar="MxNxK")
    parser.add_argument("--pairs", type=int, default=17)
    parser.add_argument("--seeds", nargs="+", type=int, default=[47, 131, 983])
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be positive")
    if args.probe and args.compare_original:
        parser.error("the original archive does not contain --probe variants")
    schedules = ("default", "tuned") if args.schedule == "both" else (args.schedule,)
    archive, cubins = build(args.out_dir, schedules, probe=args.probe, late_ldsm=args.late_ldsm)
    if args.compare_original:
        add_originals(args.out_dir, archive, cubins)
    if args.gpu or args.cublas:
        from .bf16_4warp_gpu import benchmark
        archive["gpu"] = benchmark(cubins, args.sizes, args.pairs, args.seeds, args.cublas)
    with gzip.open(args.out_dir / "results.json.gz", "wt") as f:
        json.dump(archive, f, separators=(",", ":"))


if __name__ == "__main__":
    main()

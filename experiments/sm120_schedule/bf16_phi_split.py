"""Compare loop PHI save positions in the four-warp BF16 pipeline."""
from argparse import ArgumentParser
from dataclasses import asdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.uniform import select_uniforms

from .bf16_4warp import gemm, pin_tiles, shape, summarize
from .bf16_zero_pairs import SIZES as LARGE

SIZES = [(128, 128, 32), (256, 384, 224), *LARGE]
VARIANTS = {
    "main": {}, "pinned": {}, "late": {}, "prep": {}, "legacy": {}, "uniform": {},
    "source": dict(order_strategy="source"), "default": dict(schedule_mode="default"),
    "nobank": dict(bank_aware=False), "noreuse": dict(reuse=False),
    "reserved": dict(reserved={"R": [0, 1, 62]}), "writeback": dict(writeback_aware=True),
    "stage1": {}, "stage2": {},
}


def edit(session, edits):
    result = session.dispatch(dict(op="apply", edits=edits, base=session.revision,
                                   compact=True, ids=[]))
    if not result["ok"]:
        raise ValueError(result["error"])
    return session.dispatch(dict(op="patch", checked=True))["patch"]


def build(dest):
    dest.mkdir(parents=True, exist_ok=True)
    images, cubins, inputs = {}, {}, {}

    def save(name, image, patch=None):
        a = image.allocation
        row = summarize(image)
        first, last = [image.machine.labels[b.id] for b in a.kernel.blocks[1:]]
        ops = image.machine.instructions[first:last]
        row.update(loop_stalls=sum(i.controls["stall"] for i in ops),
                   splits=[asdict(s) for s in a.phi_splits])
        if a.banks:
            row.update(loop_hot=sum(x.hot_conflicts for x in a.banks.instructions[first:last]))
        if patch:
            row["patch"] = patch
        if a.frame_size or a.spills:
            raise ValueError(f"{name}: unexpected spill")
        images[name], cubins[name] = row, image.cubin
        (dest / f"{name}.sass").write_text(row["sass"])
        (dest / f"{name}.cubin").write_bytes(image.cubin)
        print(f"{name:24} {row['blocks']} MOV {row['loop_mov']} stall {row['loop_stalls']}")

    for tag, changes in VARIANTS.items():
        stages = int(tag[-1]) if tag.startswith("stage") else 3
        ir = gemm.source(stages, late_ldsm=tag == "late")
        source = f"stage{stages}" + (".late" if tag == "late" else "")
        inputs[source] = sha256(ir.encode()).hexdigest()
        (dest / f"{source}.ll").write_text(ir)
        k = select_ir(ir, prepare=tag == "prep", zero_pairs=tag != "legacy")
        if tag == "uniform":
            k = select_uniforms(k)
        options = dict(order_strategy="default", schedule_mode="tuned") | changes
        s = Session(k, **options)
        base_patch = edit(s, pin_tiles(s.kernel)) if tag == "pinned" else None
        save(f"{tag}.base", s.compiled, base_patch)
        patch = edit(s, [dict(op="options", phi_split=True)])
        save(f"{tag}.split", s.compiled, patch)
        if stages < 3:
            if cubins[f"{tag}.base"] != cubins[f"{tag}.split"]:
                raise ValueError(f"{tag}: unexpected change without a slot rotation")
            continue
        if tag != "main":
            continue
        split, = s.compiled.allocation.phi_splits
        replay = Session(k, **options)
        result = replay.dispatch(patch)
        if not result["ok"] or replay.compiled.cubin != s.compiled.cubin:
            raise ValueError("automatic split replay mismatch")
        trials = s.dispatch(dict(op="tune", id=split.header, objective="stalls", compact=True, ids=[]))
        for trial in trials["candidates"]:
            action, *rest = trial["edits"]
            if action["op"] != "place_phi_save" or rest:
                continue
            fixed = Session(k, **options)
            patch = edit(fixed, [action])
            save(f"before.{action['before']}", fixed.compiled, patch)
            if action["before"] == split.before and s.compiled.cubin != fixed.compiled.cubin:
                raise ValueError("fixed and automatic placements differ")
    return dict(ir_sha256=inputs, images=images), cubins


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", type=Path, default=Path("build/bf16-phi-split"))
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--sizes", nargs="+", type=shape, default=SIZES)
    p.add_argument("--pairs", type=int, default=17)
    p.add_argument("--seeds", nargs="+", type=int, default=[47, 131, 983])
    args = p.parse_args()
    if args.pairs <= 0:
        p.error("--pairs must be positive")
    archive, cubins = build(args.out_dir)
    if args.gpu:
        from .bf16_4warp_gpu import benchmark
        inputs = (args.sizes, args.pairs, args.seeds, False)
        archive["gpu"] = benchmark({k: v for k, v in cubins.items() if k.startswith("main.")}, *inputs)
        controls = {k: v for k, v in cubins.items() if k.startswith(("main.", "before.", "pinned."))}
        archive["positions"] = benchmark(controls, *inputs)
    with gzip.open(args.out_dir / "results.json.gz", "wt") as f:
        json.dump(archive, f, separators=(",", ":"))


if __name__ == "__main__":
    main()

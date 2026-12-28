"""Replay a short_mix scoreboard change through the public compiler session."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.sm120_schedule import packed
from sassllvm import select_ir
from sassllvm.editor import Session


def short_case(ctas, seed):
    n = ctas * 128
    a, b = packed.make_inputs("short_mix", n, random.Random(seed))
    expected = packed.reference("short_mix", n, a, b)
    return {
        "name": str(ctas), "grid": [ctas], "block": [128],
        "args": [{"buffer": name} for name in ("out", "a", "b")],
        "buffers": {"out": {"size": len(expected)}, "a": {"hex": a.hex(), "readonly": True},
                    "b": {"hex": b.hex(), "readonly": True}},
        "expected": {"out": expected.hex()},
    }


def checked(result):
    if not result["ok"]:
        raise ValueError(result)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", action="store_true", help="also check and time both images on an idle sm_120")
    parser.add_argument("--seed", type=int, default=317)
    parser.add_argument("--dump-dir", type=Path)
    args = parser.parse_args()
    ir = packed.source("short_mix")
    kernel = select_ir(ir)
    options = dict(order_strategy="default", schedule_mode="tuned")
    s = Session(kernel, **options, allow_execution="gpu" if args.gpu else None)
    baseline = s.compiled.cubin
    edits = [{"op": "scoreboards", "policy": "conservative"}]
    preview = checked(s.dispatch({"op": "preview", "base": s.revision, "candidates": [edits]}))
    trial = checked(preview["candidates"][0])
    patch = {"op": "apply", "base": s.revision, "edits": edits, "expected_revision": trial["revision"]}
    replay = Session(kernel, **options)
    checked(replay.dispatch(patch))
    candidate = replay.compiled.cubin
    hashes = {"llvm_tuned": sha256(baseline).hexdigest(), "base_short": sha256(candidate).hexdigest()}
    with gzip.open(HERE / "narrow-13.4.json.gz") as stream:
        for run in json.load(stream):
            case = run["cases"]["short_mix"]
            if case["ir_sha256"] != sha256(ir.encode()).hexdigest() or any(
                    case["direct"][label]["sha256"] != digest for label, digest in hashes.items()):
                raise ValueError("input or output changed since the narrow-load experiment")
    summary = {"sha256": hashes, "delta": trial["delta"], "seed": args.seed}
    print("Both cubins match the archived narrow-load experiment")
    if args.gpu:
        validation = checked(s.dispatch({
            **patch, "op": "validate", "cases": [short_case(n, args.seed) for n in (512, 768, 4096)],
            "timing": {"pairs": 31, "batch": 16, "seed": args.seed},
        }))
        summary["cases"] = validation["cases"]
        for item in validation["cases"]:
            t = item["timing"]["candidate"]
            print(f'{item["name"]} CTA, conservative/grouped {t["ratio"]:.4f} '
                  f'(P10 {t["p10"]:.4f}, P90 {t["p90"]:.4f})')
    checked(s.dispatch(patch))
    saved = checked(s.dispatch({"op": "patch", "checked": True}))["patch"]
    if saved != patch or s.compiled.cubin != candidate:
        raise ValueError("saved patch does not reproduce the preview")
    if args.dump_dir:
        dest = args.dump_dir
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "short_mix.ll").write_text(ir)
        (dest / "short_mix.patch.json").write_text(json.dumps(saved, indent=2) + "\n")
        (dest / "short_mix.report.json").write_text(json.dumps(summary, indent=2) + "\n")
        (dest / "short_mix.cubin").write_bytes(candidate)
        (dest / "short_mix.sass").write_text(s.compiled.sass)


if __name__ == "__main__":
    main()

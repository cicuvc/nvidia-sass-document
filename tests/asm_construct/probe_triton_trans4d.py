"""Isolate the BAR.SYNC -> UTMASTG -> UTMACMDFLUSH gaps in Triton trans_4d.

The launch ABI, store pattern and shared-memory layout below apply to the
shape0 int32 perm1/perm18 cubins in the sm120 test_core handoff. The probe
only changes in-memory images. Short gaps intentionally exercise a race.
"""
import argparse
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler.runner import CudaModule
from portval.schedule import CONTROL, sm120_sass_image
from sassdbg.cubin import load_kernel


def images(run, tests, perm, gaps, bar_controls=False, store_gaps=None):
    suffix = f"::test_trans_4d[perm{perm}-shape0-int32]"
    case, = (v for k, v in tests.items() if k.endswith(suffix))
    key, = case["launches"]
    directory = run / "kernels" / key
    original = None
    variants = {}
    for mode in ("native", "scheduled"):
        path = directory / f"{mode}.cubin"
        image = path.read_bytes()
        section = load_kernel(str(path), "kernel", require_patchable_entry=False)
        if original is None:
            if hashlib.sha256(b"kernel\0" + image).hexdigest() != key:
                raise ValueError("native kernel key mismatch")
            original = section.words
        for (lo, hi), (a, b) in zip(original, section.words, strict=True):
            if lo != a or (hi ^ b) & ~CONTROL:
                raise ValueError("unexpected change outside control bits")
        bar, = (i for i, (lo, _) in enumerate(section.words[:-1])
                if lo == 0x7b1d and section.words[i + 1][0] & 0xfff == 0x3b5)
        hi = section.words[bar][1]
        if not hi & (1 << 16):
            raise ValueError("expected DEFER_BLOCKING")
        # Keep each image's END_GROUP during a stall-only sweep. Scheduled
        # W6 normally has EG set, while native W6 has it clear.
        original_eg = 1 - ((hi >> 45) & 1)
        print(f"perm{perm} {mode} i{bar} stall={hi >> 41 & 15} eg={original_eg}", flush=True)
        controls = ((1, 0), (1, 1), (0, 0), (0, 1)) if bar_controls else ((1, original_eg),)
        store_hi = section.words[bar + 1][1]
        if section.words[bar + 2][0] & 0xfff != 0x9b7 or not (store_hi & (1 << 45)):
            raise ValueError("expected UTMASTG Wn followed by UTMACMDFLUSH")
        after = store_gaps or ((store_hi >> 41) & 15,)
        for gap, (defer, eg), store_gap in itertools.product(gaps, controls, after):
            buf = bytearray(sm120_sass_image(image))
            # DEFER_BLOCKING is bit 80. Bit 109 is the inverse of END_GROUP.
            word = (hi & ~((1 << 16) | (31 << 41))) | (defer << 16)
            word |= (gap << 41) | ((1 - eg) << 45)
            struct.pack_into("<Q", buf, section.file_off + 16 * bar + 8, word)
            struct.pack_into("<Q", buf, section.file_off + 16 * (bar + 1) + 8,
                             (store_hi & ~(15 << 41)) | (store_gap << 41))
            variants[mode, gap, defer, eg, store_gap] = bytes(buf)
        if mode == "native":
            # Read the pre-transpose shared tile through the real output
            # descriptor. Predicate off the eight scalar STS, retaining waits.
            buf = bytearray(sm120_sass_image(image))
            for i in range(bar - 10, bar - 2):
                lo = original[i][0]
                if lo & 0xffff != 0x7388:
                    raise ValueError("expected eight unconditional STS")
                struct.pack_into("<Q", buf, section.file_off + 16 * i, lo | 0x8000)
            before = bytes(buf)
    return before, variants


def replay(run, tests, perm, gaps, repeats, copies, bar_controls=False, store_gaps=None):
    before, variants = images(run, tests, perm, gaps, bar_controls, store_gaps)
    control = CudaModule(before)
    # Identical code at different load sites can give very different race
    # rates. Interleave the variants rather than exhausting one at a time.
    mods = [(k, CudaModule(v)) for _ in range(copies) for k, v in variants.items()]
    data = np.arange(2048, dtype=np.int32).reshape(2, 2, 8, 64)
    axes = list(itertools.permutations(range(4)))[perm]
    expected = data.transpose(axes).flatten()
    size = data.nbytes
    a, b, scratch = (control.devmem_alloc(n) for n in (size, size, 256))

    def launch(mod):
        mod.device_write(b, bytes(size))
        mod.launch("kernel", block=(256,), args=[a, b, scratch, 0], shared_mem=8200)
        return np.frombuffer(mod.device_read(b, size), dtype=np.int32)

    failures, wrong, stale = Counter(), Counter(), Counter()
    try:
        control.device_write(a, data.tobytes())
        old = launch(control)
        # The 64-wide input is split into two 32-word tiles with 128B swizzle.
        i = np.arange(data.size)
        layout = ((i & 31) ^ ((i >> 3) & 28)) | ((i & 0x3e0) << 1) | ((i & 1024) >> 5)
        np.testing.assert_array_equal(old, layout)
        for _ in range(repeats):
            for key, mod in mods:
                got = launch(mod)
                bad = got != expected
                if bad.any():
                    if not failures[key]:
                        j = np.flatnonzero(bad)[0]
                        print(f"perm{perm} {key} first mismatch at {j}: "
                              f"expected={expected[j]} got={got[j]} pre_transpose={old[j]}")
                    failures[key] += 1
                    wrong[key] += int(bad.sum())
                    stale[key] += int((got[bad] == old[bad]).sum())
    finally:
        for ptr in (a, b, scratch):
            control.devmem_free(ptr)
    for key in variants:
        store = f"store_gap={key[4]} " if store_gaps else ""
        print(f"perm{perm} {key[0]} stall={key[1]} defer={key[2]} eg={key[3]} "
              f"{store}failures={failures[key]}/{repeats * copies} "
              f"wrong={wrong[key]} pre_transpose={stale[key]}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--repeats", type=int, default=500)
    parser.add_argument("--copies", type=int, default=4)
    parser.add_argument("--bar-controls", action="store_true",
                        help="cross DEFER_BLOCKING and END_GROUP on the output BAR")
    parser.add_argument("--store-gaps", type=int, nargs="+", choices=range(1, 12),
                        help="independently vary UTMASTG stall before UTMACMDFLUSH")
    parser.add_argument("--gaps", type=int, nargs="+", choices=range(1, 12), default=range(1, 9))
    args = parser.parse_args()
    if args.repeats < 1 or args.copies < 1:
        parser.error("--repeats and --copies must be positive")
    tests = json.loads((args.run / "native.json").read_text())["tests"]
    for perm in (1, 18):
        replay(args.run, tests, perm, args.gaps, args.repeats, args.copies,
               args.bar_controls, args.store_gaps)

"""Optional isolated timing of an editor search on two single-CTA examples."""
from contextlib import ExitStack
from functools import partial
import json
import os
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule
from experiments.sm120_schedule.timing import paired_timings
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_optimize import optimize


GUARD = b"\x93\x01\xa4\x76" * 16


def search(name, mode):
    k = select_ir((ROOT / f"llvm-sass/examples/{name}.ll").read_bytes())
    opts = dict(order_strategy="default", schedule_mode=mode)
    images = {"original": Session(k, **opts).compiled.cubin}
    reports = {}
    for objective in ("cycles", "stalls"):
        s = Session(k, **opts)
        extra = dict(latencies={"*": 12, "LDG": 80}) if objective == "cycles" else {}
        stats = optimize(s.dispatch, objective=objective, rounds=3, budget=20, **extra)
        replay = Session(k, **opts)
        if not replay.dispatch(stats["patch"])["ok"] or s.compiled.cubin != replay.compiled.cubin:
            raise AssertionError(f"{name}: patch failed to reproduce the measured image")
        if s.compiled.cubin not in images.values():
            images[objective] = s.compiled.cubin
        reports[objective] = stats
    return k.name, images, reports


def vectors(kernel, threads):
    if kernel == "fib":
        words = []
        a, b = 0, 1
        for _ in range(threads):
            words.append(a)
            a, b = b, (a + b) & 0xffffffff
        return None, struct.pack(f"<{threads}I", *words)
    assert kernel == "warp_sum" and threads % 32 == 0
    words = [(j * 11 + 3) % 13 - 6 for j in range(threads)]
    result = [sum(words[j:j+32]) for j in range(0, threads, 32) for _ in range(32)]
    return struct.pack(f"<{threads}f", *words), struct.pack(f"<{threads}f", *result)


def measure(kernel, images, threads):
    modules = {label: CudaModule(cubin) for label, cubin in images.items()}
    device = modules["original"]
    inputs, expected = vectors(kernel, threads)
    with ExitStack() as stack:
        def allocate(data):
            ptr = device.devmem_alloc(len(data) + 2 * len(GUARD))
            stack.callback(device.devmem_free, ptr)
            device.device_write(ptr, GUARD + data + GUARD)
            return ptr + len(GUARD)

        def check(ptr, data):
            size = len(data) + 2 * len(GUARD)
            actual = device.device_read(ptr - len(GUARD), size)
            if actual != GUARD + data + GUARD:
                raise AssertionError((kernel, threads, ptr))

        src = [allocate(inputs)] if inputs else []
        outputs, launchers = {}, {}
        for label, module in modules.items():
            dst = outputs[label] = allocate(b"\xa5" * len(expected))
            launch = partial(module.launch, kernel, grid=(1,), block=(threads,), args=[dst, *src])
            launch()
            device.synchronize()
            check(dst, expected)
            launchers[label] = lambda stream, launch=launch: launch(stream=stream)
        reports = [paired_timings(launchers, pairs=13, batch=32, seed=47 + rep) for rep in range(3)]
        for dst in outputs.values():
            check(dst, expected)
        if src:
            check(src[0], inputs)
        return reports


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_TIMING") == "1",
                     "opt-in isolated sm_120 graph timings")
class SearchTiming(unittest.TestCase):
    def test_fib_and_warp_sum(self):
        for mode in ("default", "tuned"):
            for name in ("loop", "warp_sum"):
                kernel, images, search_info = search(name, mode)
                print(json.dumps(dict(kernel=kernel, mode=mode, search=search_info)))
                for threads in (64, 256, 1024):
                    timing = measure(kernel, images, threads)
                    print(json.dumps(dict(kernel=kernel, mode=mode, threads=threads, timing=timing)))


if __name__ == "__main__":
    unittest.main()

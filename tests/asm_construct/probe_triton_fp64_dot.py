"""Replay Triton 3.7.1 test_core FP64 dots from a portval run on sm_120.

The ABI below is specific to the 64x64x64 row-major cases in the handoff.
Neither the cubins nor the pytest reports are rewritten.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler.runner import CudaModule, _check, _cuda
from portval.schedule import CONTROL, sm120_sass_image
from sassdbg.cubin import load_kernel


CASES = ("none", "add-rows", "add-cols", "chain-dot")
SHARED = 65536


def images(root, reports, case, controls):
    suffix = f"::test_dot[1-64-64-64-4-False-False-{case}-ieee-float64-float64-1-None]"
    data = {}
    for mode, report in reports.items():
        (test,) = (t for name, t in report["tests"].items() if name.endswith(suffix))
        (key,) = test["launches"]
        directory = root / "kernels" / key
        image = (directory / f"{mode}.cubin").read_bytes()
        record = report["kernels"][key]
        if hashlib.sha256(image).hexdigest() != record.get("cached_sha256", record["loaded_sha256"]):
            raise ValueError(f"{case} {mode} differs from the recorded launch")
        data[mode] = image
    if hashlib.sha256(b"kernel\0" + data["native"]).hexdigest() != key:
        raise ValueError(f"{case} used different kernel keys")
    native = load_kernel(str(directory / "native.cubin"), "kernel", require_patchable_entry=False)
    scheduled = bytearray(data["scheduled"])
    padded = scheduled.copy()
    no_reuse = scheduled.copy()
    native_reuse = scheduled.copy()
    for i, (lo, hi) in enumerate(native.words):
        off = native.file_off + i * 16
        low, high = struct.unpack_from("<QQ", scheduled, off)
        if low != lo or (hi ^ high) & ~CONTROL:
            raise ValueError(f"{case} i{i} changed outside the control fields")
        # Change one factor at a time, keeping the scheduled claims and waits.
        if lo == 0x7918:  # NOP
            timing = 31 << 41  # stall and keep_group
            struct.pack_into("<Q", padded, off + 8, high ^ ((hi ^ high) & timing))
        struct.pack_into("<Q", no_reuse, off + 8, high & ~(7 << 58))
        struct.pack_into("<Q", native_reuse, off + 8, high ^ ((hi ^ high) & (7 << 58)))
    if controls:
        data.update(native_nop_timing=bytes(padded), no_reuse=bytes(no_reuse),
                    native_reuse=bytes(native_reuse))
    # An ignored .text patch makes every comparison pass spuriously.
    # Copy the kernel's unconditional EXIT to the entry for a one-shot check.
    exit_word = next(word for word in native.words if word[0] == 0x794d)
    struct.pack_into("<QQ", scheduled, native.file_off, *exit_word)
    data["entry_exit"] = bytes(scheduled)
    # Compare the actual SASS variants even for reports predating the
    # scheduled hook's in-memory ELF flag adjustment.
    return {name: sm120_sass_image(image) for name, image in data.items()}


def inputs(case, seed):
    rng = np.random.RandomState(seed)
    x, y, w, z = (rng.randn(64, 64) for _ in range(4))
    x *= .1
    y *= .1
    z = 1 + .1 * z
    ref = x @ y
    if case == "add-rows":
        ref += z[:, :1]
    elif case == "add-cols":
        ref += z[:1, :]
    elif case == "chain-dot":
        ref = ref @ w
    return (x, y, w, z), ref


def replay(case, data, repeats):
    modules = {name: CudaModule(image) for name, image in data.items()}
    native = modules["native"]
    for mod in modules.values():
        # CU_FUNC_ATTRIBUTE_MAX_DYNAMIC_SHARED_SIZE_BYTES
        _check(_cuda().cuFuncSetAttribute(mod.func("kernel"), 8, SHARED))
    size = 64 * 64 * 8
    ptrs = [native.devmem_alloc(size) for _ in range(4)]
    x, y, w, z = ptrs
    sentinel = modules.pop("entry_exit")
    failures = dict.fromkeys(modules, 0)
    try:
        args = [x, 64, y, 64, w, 64, z, 64, 0, 0]
        sample, _ = inputs(case, 17)
        for ptr, array in zip(ptrs, sample):
            native.device_write(ptr, array.tobytes())
        sentinel.launch("kernel", block=(128,), shared_mem=SHARED, args=args)
        if native.device_read(z, size) != sample[3].tobytes():
            raise RuntimeError(f"{case}: driver ignored the .text entry EXIT patch")
        for iteration in range(repeats):
            # Include the exact upstream input on every other iteration.
            seed = 17 if not iteration % 2 else 18 + iteration // 2
            arrays, ref = inputs(case, seed)
            for ptr, array in zip(ptrs[:3], arrays[:3]):
                native.device_write(ptr, array.tobytes())
            outputs = {}
            order = list(modules)
            if not iteration % 2:
                order[0], order[1] = order[1], order[0]
            for name in order:
                mod = modules[name]
                mod.device_write(z, arrays[3].tobytes())
                mod.launch("kernel", block=(128,), shared_mem=SHARED, args=args)
                outputs[name] = np.frombuffer(mod.device_read(z, size), np.float64).reshape(64, 64)
            for name, got in outputs.items():
                # Upstream puts the GPU output second in assert_allclose.
                bad = ~np.isclose(ref, got, rtol=.01, atol=.001)
                different = got.view(np.uint64) != outputs["native"].view(np.uint64)
                if bad.any() or different.any():
                    if failures[name] == 0:
                        with tempfile.NamedTemporaryFile(
                                prefix=f"dot-{case}-{name}-", suffix=".npz", delete=False) as f:
                            np.savez(f, x=arrays[0], y=arrays[1], w=arrays[2], z=arrays[3],
                                     reference=ref, seed=seed, iteration=iteration, **outputs)
                        print(f"{case} {name} seed={seed} upstream={bad.sum()} "
                              f"vs_native={different.sum()} saved={f.name}", flush=True)
                    failures[name] += 1
    finally:
        for ptr in ptrs:
            native.devmem_free(ptr)
    print(f"{case} failures in {repeats} launches per image {failures}", flush=True)
    return any(failures.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--repeats", type=int, default=128)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--controls", action="store_true",
                        help="also restore native NOP timing, restore native reuse or clear reuse")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    reports = {mode: json.loads((args.run / f"{mode}.json").read_text())
               for mode in ("native", "scheduled")}
    failed = False
    for case in ([args.case] if args.case else CASES):
        failed |= replay(case, images(args.run, reports, case, args.controls), args.repeats)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

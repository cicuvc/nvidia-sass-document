#!/usr/bin/env python3
"""Run installed PyTorch 2.13/cu130 CUDA kernels on CPU, without importing Torch.

The kernel names and argument layouts are an internal ATen ABI. Discover
symbols rather than depending on fatbinary ordinals or nvcc namespace hashes.
This opt-in test deliberately fails if an expected specialization is absent.
"""

import argparse
from functools import partial
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassdbg.lift import _elf_sections  # noqa: E402
from semu.tools.cubin_images import TARGETS, cubin_files  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402

ONE = (1, 1, 1)
MODES = {"precise": (), "fast": ("--workers=4", "--fast-fallback=exceptional"),
         "mechanism": ("--hazards=trap",)}


def array(fmt, values):
    return struct.pack(f"<{len(values)}{fmt}", *values)


def output(arena, expected):
    return arena.buffer(b"\xa5" * len(expected), expected).offset


def add(arena, fmt):
    # CUDALoops.cuh, vectorized_elementwise_kernel<4>. Two full blocks
    # followed by a tail with both whole and fractional warps of work.
    n, alpha = 2 * 1024 + 59, -3
    a = [(i * 77) % 799 - 390 for i in range(n)]
    b = [(i * 91) % 131 - 60 for i in range(n)]
    dst = output(arena, array(fmt, [x + alpha * y for x, y in zip(a, b, strict=True)]))
    x = arena.buffer(array(fmt, a)).offset
    y = arena.buffer(array(fmt, b)).offset
    # The functor stores alpha in opmath_t, promoting half to float.
    # Its double instantiation requires alignment.
    params = struct.pack("<i", n).ljust(8 if fmt == "d" else 4, b"\0")
    params += array("f" if fmt == "e" else fmt, [alpha]) + struct.pack("<QQQ", dst, x, y)
    return (3, 1, 1), (128, 1, 1), 0, params


def update_scale(arena, scale, step, inf, next_scale, next_step):
    scale_ptr = arena.buffer(array("f", [scale]), array("f", [next_scale])).offset
    step_ptr = arena.buffer(array("i", [step]), array("i", [next_step])).offset
    inf_ptr = arena.buffer(array("f", [inf])).offset
    return ONE, ONE, 0, struct.pack("<QQQddi", scale_ptr, step_ptr, inf_ptr, 2., .25, 20)


def unscale(arena, fmt):
    # MultiTensorApply.cuh, CUDA 13 TensorListMetadata<1>. Hit the final
    # table slot, the vector loop, a second 64K chunk, and a scalar tail.
    meta = bytearray(0x64b0 + 24)
    starts = []
    for slot, n in ((0, 65_536 + 128), (769, 235)):
        data = [((i + slot) * 71 % 4093 - 2046) / 4 for i in range(n)]
        if slot:
            # One writer to found_inf, so the mechanism model sees no WAW.
            data[119] = float("-inf")
        x = arena.buffer(array(fmt, data), array(fmt, [v * .125 for v in data])).offset
        struct.pack_into("<Q", meta, 8 * slot, x)
        struct.pack_into("<q", meta, 8 * (770 + slot), n)
        starts.extend((slot, k) for k in range((n + 65_535) // 65_536))
    for block, (tensor, chunk) in enumerate(starts):
        struct.pack_into("<H", meta, 16 * 770 + block * 2, tensor)
        struct.pack_into("<i", meta, 16 * 770 + 2240 * 2 + block * 4, chunk)
    found = arena.buffer(array("f", [0]), array("f", [1])).offset
    inv = arena.buffer(array("f", [.125])).offset
    # 25768-byte metadata, 1-byte functor, aligned capture object.
    struct.pack_into("<QQ", meta, 0x64b0, found, inv)
    return (len(starts), 1, 1), (512, 1, 1), 0, meta


def softmax(arena, masked):
    # PersistentSoftmax.cuh, two rows per warp. Each row has 64 finite
    # entries of equal value and a different permutation of excluded lanes.
    # The final block has an odd batch count. The reference is exact.
    rows, cols = 13, (107 if masked else 128)
    src, keep, expected = [], [], []
    for row in range(rows):
        for col in range(cols):
            valid = (col * 29 + 3 * row) % cols < 64
            keep.append(valid)
            src.append(row if valid else (row + 2 if masked else float("-inf")))
            expected.append(1 / 64 if valid else 0.)
    dst = output(arena, array("f", expected))
    x = arena.buffer(array("f", src)).offset
    mask = arena.buffer(bytes(not v for v in keep)).offset if masked else 0
    params = struct.pack("<QQiii4xQi?", dst, x, rows, cols, cols, mask, 0, False)
    return (2, 1, 1), (32, 4, 1), 0, params


def layer_norm(arena):
    # Each vector of four has mean row and population variance one.
    # Both warp and CTA reductions, affine terms and statistics are checked.
    rows, cols = 5, 1024
    gamma = [(c % 13 - 6) / 8 for c in range(cols)]
    beta = [(c % 33 - 16) / 4 for c in range(cols)]
    values, expected = [], []
    for row in range(rows):
        for c in range(cols):
            v = -1 if (c + row) % 2 else 1
            values.append(row + v)
            expected.append(v * gamma[c] + beta[c])
    x, g, b = [arena.buffer(array("f", data)).offset for data in (values, gamma, beta)]
    mean, inv, y = [output(arena, array("f", data)) for data in (range(rows), [1] * rows, expected)]
    params = struct.pack("<ifQQQQQQ", cols, 0., x, g, b, mean, inv, y)
    # The CLI window includes the ELF's 1 KiB reserved prefix.
    return (rows, 1, 1), (32, 8, 1), 1024 + 128, params


# Only match function templates present in this build. Local namespace
# hashes differ even for equivalent kernels from separate compilations.
def cases():
    scale = "amp_update_scale_cuda_kernelEPfPiPKfddi"
    yield "backoff", scale, partial(update_scale, scale=64., step=5, inf=1., next_scale=16., next_step=0)
    yield "growth", scale, partial(update_scale, scale=4., step=19, inf=0., next_scale=8., next_step=0)
    yield "finite", scale, partial(update_scale, scale=4., step=1, inf=0., next_scale=4., next_step=2)
    yield "overflow", scale, partial(update_scale, scale=2.**127, step=19, inf=0., next_scale=2.**127, next_step=0)
    for code, fmt in (("i", "i"), ("f", "f"), ("d", "d"), ("N3c104HalfE", "e")):
        yield f"add_{fmt}", (f"vectorized_elementwise_kernelILi4ENS0_15CUDAFunctor_addI{code}E"
                             "ESt5arrayIPcLm3E"), partial(add, fmt=fmt)
        if fmt != "i":
            yield f"unscale_{fmt}", (f"UnaryOpFunctorI{code}Li1ELi1ELi0EEEJZZZNS0_47"
                                     "_amp_foreach_non_finite_check_and_unscale_cuda_"), partial(unscale, fmt=fmt)
    for masked in (False, True):
        yield ("masked" if masked else "softmax",
               f"softmax_warp_forwardIfffLi7ELb0ELb{int(masked)}ELi32E", partial(softmax, masked=masked))
    yield "layer_norm", "vectorized_layer_norm_kernelIffLb0E", layer_norm


def run(args):
    modes = args.mode or MODES
    todo = {(arch, name): (key, make)
            for arch in args.arch or TARGETS for name, key, make in cases()
            if not args.case or name in args.case}
    count = 0
    with tempfile.TemporaryDirectory(prefix="semu-torch-") as tmp:
        for binary in args.files:
            for arch, path in cubin_files(binary, args.cuobjdump, args.batch_size, args.arch or TARGETS):
                data = path.read_bytes()
                pending = [(name, key, make) for (sm, name), (key, make) in todo.items()
                           if sm == arch and key.encode() in data]
                if not pending:
                    continue
                symbols = [s[6:] for s in _elf_sections(data) if s.startswith(".text.")]
                for name, key, make in pending:
                    matches = [s for s in symbols if key in s]
                    if not matches:
                        continue
                    if len(matches) != 1:
                        raise ValueError(f"{path.name} has ambiguous matches for {name}")
                    print(arch, name, path.name, flush=True)
                    arena = Arena()
                    grid, block, shared, params = make(arena)
                    desc = Launch(int(arch[2:]), matches[0], grid, block, ONE, shared, params.hex(),
                                  arena.segments, len(arena.before))
                    desc.save(tmp, data, arena)
                    for mode in modes:
                        try:
                            replay(args.cli, tmp, mode, MODES[mode])
                        except Exception as exc:
                            raise RuntimeError(f"{arch} {name} in {mode} mode") from exc
                        count += 1
                    del todo[arch, name]
                if not todo:
                    print(f"Matched {count} PyTorch CUDA launches including all guard bytes")
                    return
    raise RuntimeError(f"missing PyTorch 2.13/cu130 specializations {list(todo)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="libtorch_cuda.so or extracted .cubin files")
    parser.add_argument("--cli", type=Path, default=Path("semu/build/cli/semu"))
    parser.add_argument("--arch", action="append", choices=TARGETS)
    parser.add_argument("--mode", action="append", choices=MODES)
    parser.add_argument("--case", action="append", choices=[name for name, _, _ in cases()])
    parser.add_argument("--cuobjdump", default="cuobjdump")
    parser.add_argument("--batch-size", type=int, default=128)
    run(parser.parse_args())


if __name__ == "__main__":
    main()

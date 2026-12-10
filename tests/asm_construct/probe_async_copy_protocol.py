"""Compile non-matmul cp.async fixtures, then check protocol extraction on sm120.

Run with the blkw Triton environment. Pass --gpu for native and replacement launches.
"""
import argparse
from copy import copy
from pathlib import Path
import sys
import tempfile

import triton
from triton.backends.compiler import GPUTarget
from triton.experimental import gluon
from triton.experimental.gluon._runtime import GluonASTSource
from triton.experimental.gluon import language as gl
from triton.experimental.gluon.language.nvidia.ampere import async_copy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portval.async_copy import extract_protocol
from sassdbg.cubin import load_kernel


@gluon.jit
def copy_tiles(src, out, n, MODE: gl.constexpr):
    layout: gl.constexpr = gl.BlockedLayout([1], [32], [1], [0])
    shared: gl.constexpr = gl.SwizzledSharedLayout(1, 1, 1, [0])
    x = gl.arange(0, 32, layout=layout)
    a = gl.allocate_shared_memory(gl.int32, [32], layout=shared)
    if MODE == 0:
        b = gl.allocate_shared_memory(gl.int32, [32], layout=shared)
        async_copy.async_copy_global_to_shared(a, src + x)
        async_copy.commit_group()
        async_copy.async_copy_global_to_shared(b, src + 32 + x)
        async_copy.commit_group()
        async_copy.wait_group(1)
        gl.store(out + x, a.load(layout))
        async_copy.wait_group(0)
        gl.store(out + 32 + x, b.load(layout))
    elif MODE == 1:
        if n > 0:
            async_copy.async_copy_global_to_shared(a, src + x)
            async_copy.commit_group()
        else:
            async_copy.async_copy_global_to_shared(a, src + x + 32)
            async_copy.commit_group()
        async_copy.wait_group(0)
        gl.store(out + x, a.load(layout))
    else:
        for i in range(n):
            async_copy.async_copy_global_to_shared(a, src + i * 32 + x)
            async_copy.commit_group()
            async_copy.wait_group(0)
            gl.store(out + i * 32 + x, a.load(layout))


def check_unrecoverable_wait(paths, symbol, stream, root):
    # Add an ordinary copy-counter wait to the final EXIT. LLVM has no
    # carrier for this extra wait; accepting the modified image loses it.
    import struct
    from assembler.scheduling_profile import PROFILE

    section = load_kernel(str(paths[2]), symbol)
    pc = stream['waits'][-1]
    sb = PROFILE.field(section.words[stream['claims'][0][0]][1] << 64, 'wr_sb')
    exit_pc = next(i for i, (lo, _) in enumerate(section.words) if i > pc and lo & 0xffff == 0x794d)
    image = bytearray(paths[2].read_bytes())
    offset = section.file_off + 16 * exit_pc
    word = int.from_bytes(image[offset:offset + 16], 'little') | (1 << (116 + sb))
    struct.pack_into('<QQ', image, offset, word & ((1 << 64) - 1), word >> 64)
    changed = root / 'extra-wait.cubin'
    changed.write_bytes(image)
    try:
        extract_protocol(paths[0], paths[1], changed, symbol)
    except ValueError as exc:
        assert 'native counter membership or waits differ' in str(exc), exc
    else:
        raise AssertionError('accepted a missing ordinary full wait')


def run_gpu(compiled, image, mode):
    import torch

    assert compiled.kernel != image and compiled.module is None
    replacement = copy(compiled)
    replacement.kernel = image
    inputs = torch.arange(128, device='cuda', dtype=torch.int32) * 37 + 5
    for n in ((1,) if mode == 0 else (0, 1) if mode == 1 else (0, 1, 4)):
        expected = torch.full_like(inputs, -9)
        if mode == 0:
            expected[:64] = inputs[:64]
        elif mode == 1:
            start = 0 if n > 0 else 32
            expected[:32] = inputs[start:start + 32]
        else:
            expected[:32*n] = inputs[:32*n]
        for kernel in (compiled, replacement):
            out = torch.full_like(inputs, -9)
            kernel[(1, 1, 1)](inputs, out, n)
            assert torch.equal(out, expected), (mode, n)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpu', action='store_true', help='compare native and replacement with expected tile values')
    args = parser.parse_args()
    for mode in range(3):
        src = GluonASTSource(copy_tiles, {'src': '*i32', 'out': '*i32', 'n': 'i32',
                                                'MODE': 'constexpr'}, {'MODE': mode})
        compiled = triton.compile(src, target=GPUTarget('cuda', 120, 32), options={'num_warps': 1})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / ('copy_tiles.' + ext) for ext in ('ttgir', 'llir', 'cubin')]
            for path in paths:
                data = compiled.asm[path.suffix[1:]]
                path.write_bytes(data if isinstance(data, bytes) else data.encode())
            output = root / 'replacement.cubin'
            report = extract_protocol(*paths, compiled.name, output=output)
            if mode == 0:
                check_unrecoverable_wait(paths, compiled.name, report['stream'], root)
            if args.gpu:
                run_gpu(compiled, output.read_bytes(), mode)
        print(mode, report['stream'])
        if mode == 0:
            assert 'wait 1' in report['sass']['labels'].values()


if __name__ == '__main__':
    main()

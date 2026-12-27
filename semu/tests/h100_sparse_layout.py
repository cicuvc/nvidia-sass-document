#!/usr/bin/env python3
"""Reconstruct H100 WGMMA metadata layouts and replay both formats on CPU.

The default command only needs NumPy, nvcc and semu. The separate opt-in
Modal entry point in h100_smoke.py uses prepare_samples() for one H100 CTA.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassdbg.lift import _elf_sections  # noqa: E402
from semu.tests.matrix_fragments import fragment, shared_words  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402

# (input format, expanded K). All forms use selector zero. The TF32 case
# uses register A, other cases use two shared memory descriptors.
CASES = (("f16", 32), ("bf16", 32), ("tf32", 16),
         ("s8", 64), ("e4m3", 64), ("e5m2", 64))
PAIRS = (4, 8, 12, 9, 13, 14)
H100_OUTPUT = "805f4297213f5572c9b6bb05d7d46dd50e253b2f2f6d95be2b9941489ff0546c"


def _source():
    lines = ['extern "C" __global__ void probe(const unsigned* in, unsigned* out) {',
             '  const unsigned t=threadIdx.x;',
             '  __shared__ __align__(128) unsigned sm[4608];',
             '  for (unsigned i=t; i<4608; i+=128) sm[i] = in[i];',
             '  __syncthreads();']
    offset = 0
    for i, (ty, k) in enumerate(CASES):
        n = 16 if k == 64 else 8
        integer, rs = ty == "s8", ty == "tf32"
        width = n // 2
        digits = 10 if rs else 4
        lines.extend(['  {',
                      f'    auto db=(__cvta_generic_to_shared(sm+{i*768+512})>>4) | ({n}ull<<16) | (8ull<<32);'])
        if rs:
            lines.append(f'    auto a=reinterpret_cast<const uint4*>(sm+{i*768})[t];')
            ra = '{' + ', '.join(f'%{width+j}' for j in range(4)) + '}'
            src = [f'"r"(a.{x})' for x in 'xyzw']
        else:
            lines.append(f'    auto da=(__cvta_generic_to_shared(sm+{i*768})>>4) | (64ull<<16) | (8ull<<32);')
            ra, src = f'%{width}', ['"l"(da)']
        op = f'wgmma.mma_async.sp.sync.aligned.m64n{n}k{k}.{"s32" if integer else "f32"}.{ty}.{ty}'
        outs = '{' + ', '.join(f'%{j}' for j in range(width)) + '}'
        flags = '' if integer else ', 1, 1' + (', 0, 0' if k == 32 else '')
        operands = f'{ra}, %{width+len(src)}, %{width+len(src)+1}, 0, 0{flags}'
        dst = ', '.join(f'"+{"r" if integer else "f"}"(v[{j}])' for j in range(width))
        args = ', '.join(src + ['"l"(db)', '"r"(meta)'])
        lines.extend([
            '    #pragma unroll 1',
            f'    for (unsigned i=0; i<{digits}; ++i) {{',
            f'      unsigned meta=in[{4608+(4*128 if rs else 0)}+i*128+t];',
            f'      {"int" if integer else "float"} v[{width}]={{}};',
            '      asm volatile("wgmma.fence.sync.aligned;" ::: "memory");',
            f'      asm volatile("{op} {outs}, {operands};" : {dst} : {args} : "memory");',
            '      asm volatile("wgmma.commit_group.sync.aligned;" ::: "memory");',
            '      asm volatile("wgmma.wait_group.sync.aligned 0;" ::: "memory");',
        ])
        # Each output is a small positive integer. Store four per word.
        for j in range(width // 4):
            packed = ' | '.join(f'(unsigned(v[{4*j+b}])<<{8*b})' for b in range(4))
            lines.append(f'      out[{offset}+i*{width*32}+t*{width//4}+{j}] = {packed};')
        lines.extend(['    }', '  }'])
        offset += digits * 32 * width
    return '\n'.join(lines + ['}']) + '\n'


def _input():
    # Put (1,2) in every compressed A pair and (1,4,16,64) in a
    # separate B column for each quartet. The dot uniquely identifies
    # both selected positions. TF32 retains one of two positions.
    tiles = np.zeros((len(CASES), 768), dtype='<u4')
    for i, (ty, k) in enumerate(CASES):
        n = 16 if k == 64 else 8
        a = np.ones((64, k // 2), dtype=np.int32)
        if k != 16:
            a[:, 1::2] = 2
        b = np.zeros((n, k), dtype=np.int32)
        for j in range(n):
            for t in range(k // n):
                b[j, j * (k // n) + t] = 4**t
        ar = (np.concatenate([fragment(x, ty) for x in np.split(a, 4)])
              if k == 16 else shared_words(a, ty))
        if ty.startswith('e'):
            # Only positive powers of two and zero are needed.
            mb, bias = (3, 7) if ty == 'e4m3' else (2, 15)
            exponent = np.log2(np.maximum(b, 1)).astype(np.int32) + bias
            b = np.where(b > 0, exponent << mb, 0)
            br = shared_words(b, 'u8')
        else:
            br = shared_words(b, ty)
        tiles[i, :512] = ar.reshape(-1)
        tiles[i, 512:512 + br.size] = br.reshape(-1)

    # 128 lanes x 8 metadata nibbles. Four base-six digits or ten
    # binary digits identify each nibble using only legal selections.
    seq = np.arange(1024)
    patterns = [np.take(legal, (seq // len(legal)**j) % len(legal))
                for legal, digits in ((PAIRS, 4), ((4, 14), 10)) for j in range(digits)]
    packed = (np.array(patterns).reshape(-1, 128, 8) << (4 * np.arange(8))).sum(-1)
    return tiles.tobytes() + packed.astype('<u4').tobytes()


def _indices(k, regoffset, selector=0):
    n = 16 if k == 64 else 8
    r, g = np.indices((64, n))
    lane = r // 16 * 32 + r % 8 * 4
    if regoffset:
        # The measured order follows A's register offsets. A packed
        # byte-format register contains two pairs, other forms one.
        d = 2 if k == 64 else 1
        lane += g // d % 4
        nibble = (2 * (g // (4 * d)) + r // 8 % 2) * d + g % d
    elif k == 64:
        lane += 2 * (g // 8) + r // 8 % 2
        nibble = g % 8
    else:
        lane += g // 4 + 2 * selector
        nibble = 4 * (r // 8 % 2) + g % 4
    return 8 * lane + nibble


def _expected(regoffset):
    chunks = []
    for _, k in CASES:
        index = _indices(k, regoffset)
        lut = np.array([1, 4] if k == 16 else [4**(x & 3) + 2 * 4**(x >> 2) for x in PAIRS])
        for j in range(10 if k == 16 else 4):
            values = lut[(index // len(lut)**j) % len(lut)]
            fragment_order = values.reshape(4, 2, 8, -1, 4, 2).transpose(0, 2, 4, 3, 1, 5)
            chunks.append(fragment_order.astype(np.uint8).tobytes())
    data = b''.join(chunks)
    if regoffset and sha256(data).hexdigest() != H100_OUTPUT:
        raise ValueError("metadata mapping no longer matches the measured H100 bytes")
    return data


def _regoffset(raw, kernel, selector, expected):
    # ptxas emits SP.TID. Change bit 74 and clear the selector after
    # checking the compiled opcodes. The H100 probe starts at selector
    # zero, so each modified instruction differs by just one bit.
    text = _elf_sections(raw)['.text.' + kernel]
    if not text or raw.count(text) != 1:
        raise ValueError("expected one probe text section")
    base = raw.index(text)
    data = bytearray(raw)
    counts = {}
    for i, (lo, hi) in enumerate(struct.iter_unpack('<QQ', text)):
        opcode = (lo & 4095) | ((hi >> 27 & 1) << 12)
        if opcode not in expected:
            continue
        if (hi >> 9 & 3) != 1 or (lo >> 48 & 3) != selector:
            raise ValueError(f"expected sparse TID with selector {selector}")
        data[base + i * 16 + 6] &= 0xfc
        data[base + i * 16 + 9] |= 4
        counts[opcode] = counts.get(opcode, 0) + 1
    if counts != expected:
        raise ValueError(f"unexpected WGMMA mix {counts}")
    return bytes(data)


def prepare_samples(out, nvcc='nvcc'):
    source = out / "sparse_layout.cu"
    source.write_text(_source())
    subprocess.run([nvcc, '-arch=sm_90a', '-cubin', source, '-o', out / 'tid.cubin'],
                   check=True, timeout=60)
    raw = (out / 'tid.cubin').read_bytes()
    initial = _input()
    for regoffset in (False, True):
        case = out / ('regoffset' if regoffset else 'tid')
        case.mkdir()
        opcodes = {0x19f0: 2, 0x19f1: 1, 0x19f3: 2, 0x1df0: 1}
        image = _regoffset(raw, "probe", 0, opcodes) if regoffset else raw
        expected = _expected(regoffset)
        arena = Arena()
        a = arena.buffer(initial)
        b = arena.buffer(b'\xca' * len(expected), expected)
        params = struct.pack('<QQ', a.offset, b.offset)
        desc = Launch(90, 'probe', (1, 1, 1), (128, 1, 1), (1, 1, 1), 0,
                      params.hex(), arena.segments, len(arena.before))
        desc.save(case, image, arena)
        if regoffset:
            args = [(True, params[:8]), (True, params[8:])]
            yield case, (image, desc.kernel, desc.grid, desc.block, 0, args, bytes(arena.before))


def _wide(out, nvcc):
    # Use the same dense reference as the TID pipeline suite. Transcode
    # each lane's input metadata without consulting semu's output.
    from semu.tests.nvcc_matrix import Probe
    from semu.tests.wgmma_cases import PIPELINES

    source = out / "wide.cu"
    pipelines = [case for case in PIPELINES if case.sparse]
    source.write_text("\n".join(case.cuda() for case in pipelines))
    subprocess.run([nvcc, '-arch=sm_90a', '-cubin', source, '-o', out / 'wide.cubin'],
                   check=True, timeout=60)
    raw = (out / 'wide.cubin').read_bytes()
    for case in pipelines:
        expected, (a, b, meta) = case.vectors()
        tid = _indices(case.k, False, case.selector)
        reg = _indices(case.k, True)
        nibbles = np.zeros(128 * 8, dtype=np.uint32)
        nibbles[reg] = (meta.ravel()[tid // 8] >> (4 * (tid % 8))) & 15
        words = (nibbles.reshape(-1, 8) << (4 * np.arange(8))).sum(axis=1, dtype=np.uint32)

        opcode = (0x1df0 if case.rs else 0x19f0) + (
            1 if case.integer else 3 if case.k == 64 else 0)
        image = _regoffset(raw, case.name, case.selector, {opcode: 2 * case.groups})
        path = out / case.name
        Probe("wide", case.name, 128, expected, (a, b, words)).save(path, image, 90)
        yield path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--cli', type=Path, required=True)
    parser.add_argument('--nvcc', default='nvcc')
    parser.add_argument('--keep', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-h100-layout-") as tmp:
        out = args.keep or Path(tmp)
        if args.keep:
            out.mkdir(parents=True, exist_ok=False)
        [(regoffset, _)] = prepare_samples(out, args.nvcc)
        for case in (out / 'tid', regoffset, *_wide(out, args.nvcc)):
            for mode in ('precise', 'fast', 'mechanism'):
                extra = ['--hazards=trap'] if mode == 'mechanism' else []
                report = replay(args.cli, case, mode, extra)
                print(f"PASS {case.name} {mode} {report['dynamic_instructions']} issues")


if __name__ == '__main__':
    main()

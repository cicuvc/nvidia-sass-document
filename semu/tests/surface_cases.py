"""Generate CPU-only CUDA surface probes for nvcc_arrays.py.

Each transfer has an independent byte range. Cross each multidimensional
load or store with a one-dimensional peer so that two identical address
errors cannot cancel. No native launch is performed.
"""

from itertools import product
import struct

from semu.tools.triton_replay import Arena


# Coordinates and source row in a two-layer view with two slices of two
# rows each. PTX 3D and array-2D have four operands with one ignored.
GEOMETRIES = {
    '1d': ('%3', 0),
    '2d': ('%3,%4', 1),
    '3d': ('%3,%4,%4,%4', 3),
    'a1d': ('%4,%3', 4),
    'a2d': ('%4,%3,%4,%4', 5),
}
STRIDE = 1024


def transfers():
    index = 0
    for (dim, (coord, row)), bits, n in product(GEOMETRIES.items(), (8, 16, 32, 64), (1, 2, 4)):
        if bits * n <= 128:
            yield dim, coord, row, bits, n, index * 16
            index += 1


def reductions():
    # PTX ISA §9.7.13.3 restricts op and type combinations. Pixel
    # addressing gets the signedness of min/max from the bound view.
    types = {'add': ('u32', 's32', 'u64'),
             'min': ('s32', 'u32', 's64', 'u64'),
             'max': ('s32', 'u32', 's64', 'u64'),
             'and': ('b32',), 'or': ('b32',)}
    for dim, op in product(('1d', '2d', '3d'), types):
        for ty in types[op]:
            yield dim, 'b', op, ty
        yield dim, 'p', op, 'b32'
        if op in ('min', 'max'):
            yield dim, 'p', op, 'b64'


def operands(i, bits):
    mask = (1 << bits) - 1
    return (73 + i) * 0x100010001 & mask, mask - 165 - i * 0x1000


def source():
    lines = ['extern "C" __global__ void transfer(cudaSurfaceObject_t src, '
             'cudaSurfaceObject_t a, cudaSurfaceObject_t b) {']
    for dim, coords, _, bits, count, x in transfers():
        ty = ('' if count == 1 else f'v{count}.') + f'b{bits}.trap'
        vector = '{' + ','.join(f'r{i}' for i in range(count)) + '}'
        reg = 'r0' if count == 1 else vector
        lines.extend([
            f'  asm volatile("{{.reg .b{max(32, bits)} r<4>;"',
            f'               "suld.b.{dim}.{ty} {reg}, [%0,{{{coords}}}];"',
            f'               "sust.b.1d.{ty} [%1,{{%3}}], {reg};"',
            f'               "suld.b.1d.{ty} {reg}, [%0,{{%3}}];"',
            f'               "sust.b.{dim}.{ty} [%2,{{{coords}}}], {reg};}}"',
            f'               :: "l"(src), "l"(a), "l"(b), "r"({x}), "r"(1) : "memory");',
        ])
    lines.extend(['}', 'extern "C" __global__ void reduce_grid(cudaSurfaceObject_t s) {'])
    for i, (dim, mode, op, ty) in enumerate(reductions()):
        bits = int(ty[1:])
        _, v = operands(i, bits)
        coord = {'1d': '{%1}', '2d': '{%1,%2}', '3d': '{%1,%2,%2,%2}'}[dim]
        reg, suffix = ('l', 'ull') if bits == 64 else ('r', 'u')
        x = 8 * i if mode == 'b' else 8 * i // (bits // 8)
        lines.extend([
            f'  asm volatile("sured.{mode}.{op}.{dim}.{ty}.trap [%0,{coord}], %3;"',
            f'               :: "l"(s), "r"({x}), "r"(1), "{reg}"({v}{suffix}) : "memory");',
        ])
    return '\n'.join(lines + ['}']) + '\n' + formatted_source()


def cases():
    arena = Arena()
    raw = bytes((53 * (i % STRIDE) + 37 * (i // STRIDE) + 1) & 255 for i in range(8 * STRIDE))
    flat = bytearray(STRIDE)
    shaped = bytearray(len(raw))
    for _, _, row, bits, count, x in transfers():
        size = bits * count // 8
        pos = x + row * STRIDE
        flat[x:x+size] = raw[pos:pos+size]
        shaped[pos:pos+size] = raw[x:x+size]
    src = arena.buffer(raw).offset
    dst1 = arena.buffer(bytes(len(flat)), flat).offset
    dst2 = arena.buffer(bytes(len(shaped)), shaped).offset
    views = [f'7,{src},u8,{STRIDE},2,2,layers=2', f'8,{dst1},u8,{STRIDE},1,1',
             f'9,{dst2},u8,{STRIDE},2,2,layers=2']
    yield 'transfer', arena, views, struct.pack('<QQQ', 7, 8, 9), 1

    for kind in ('u', 's'):
        before = bytearray([0x12] * (4 * STRIDE))
        after = before.copy()
        for i, (dim, mode, op, ty) in enumerate(reductions()):
            bits = int(ty[1:])
            size = bits // 8
            x = 8 * i + GEOMETRIES[dim][1] * STRIDE
            a, b = operands(i, bits)
            before[x:x+size] = a.to_bytes(size, "little")
            if ty.startswith('s') or (mode == 'p' and kind == 's'):
                a -= (a >> (bits - 1)) << bits
                b -= (b >> (bits - 1)) << bits
            value = {'add': a + b, 'min': min(a, b), 'max': max(a, b),
                     'and': a & b, 'or': a | b}[op]
            after[x:x+size] = (value % (1 << bits)).to_bytes(size, "little")
        arena = Arena()
        ptr = arena.buffer(before, after).offset
        yield 'reduce_grid', arena, [f'7,{ptr},{kind}32x2,{STRIDE // 8},2,2'], struct.pack('<Q', 7), 1

    yield from formatted_cases()


FORMATS = ('u8', 's8', 'u16', 's16', 'u32', 's32', 'f16', 'f32',
           'unorm8', 'unorm16', 'snorm8', 'snorm16')


def pixel(kind, i):
    if kind.startswith(('f', 'unorm', 'snorm')):
        v = (-1.25, 0.25, 1.25, 0.75)[i]
        bits = struct.unpack('<I', struct.pack('<f', v))[0]
        if kind.startswith('f'):
            return bits, struct.pack('<e' if kind == 'f16' else '<f', v)
        signed = kind.startswith('s')
        width = 1 if kind.endswith('8') else 2
        bound = (1 << (width * 8 - signed)) - 1
        val = round(max(-int(signed), min(1, v)) * bound)
    else:
        signed = kind.startswith('s')
        width = int(kind[1:]) // 8
        val = (-127, 15, -35, 92)[i] if signed else (241, 123, 19, 7)[i]
        bits = val & 0xffffffff
    return bits, val.to_bytes(width, 'little', signed=signed)


def stores():
    # Each dimension gets one row. Trap writes its interior and clamp
    # its right edge. Any write from the zero case corrupts a sentinel.
    for row, suffix in enumerate(('', ',%2', ',%2,%2,%2')):
        for i, clamp in enumerate(('trap', 'clamp', 'zero')):
            yield f'{row + 1}d', suffix, (0, 1, 3)[row], clamp, (1, 16, -1)[i], (row + i) % 4


def formatted_source():
    lines = []
    args = ', '.join(f'cudaSurfaceObject_t t{i}' for i in range(len(FORMATS)))
    for n in (1, 2, 4):
        ty = 'b32' if n == 1 else f'v{n}.b32'
        data = '%3' if n == 1 else '{' + ','.join(f'%{3 + j}' for j in range(n)) + '}'
        lines.append(f'extern "C" __global__ void pixel{n}({args}) {{')
        for i, kind in enumerate(FORMATS):
            for dim, suffix, _, clamp, x, start in stores():
                regs = [f'"r"({pixel(kind, (start + j) % 4)[0]}u)' for j in range(n)]
                lines.append(f'  asm volatile("sust.p.{dim}.{ty}.{clamp} [%0,{{%1{suffix}}}], {data};"')
                lines.append(f'    :: "l"(t{i}), "r"({x}), "r"(1), {", ".join(regs)} : "memory");')
        lines.append('}')
    return '\n'.join(lines) + '\n'


def formatted_cases():
    # PTX leaves data unspecified in channels absent from the source.
    # Only check cases where every stored channel has a defined source.
    for n in (1, 2, 4):
        for channels in (1, 2, 4):
            if n < channels:
                continue
            arena = Arena()
            views = []
            handles = []
            for i, kind in enumerate(FORMATS):
                width = len(pixel(kind, 0)[1]) * channels
                raw = b'\x95' * (width * 16)
                expect = bytearray(raw)
                for _, _, row, clamp, x, start in stores():
                    if clamp == 'zero':
                        continue
                    offset = (row * 4 + min(x, 3)) * width
                    sample = b''.join(pixel(kind, (start + j) % 4)[1] for j in range(channels))
                    expect[offset:offset+width] = sample
                base = arena.buffer(raw, expect).offset
                handle = i + 7
                handles.append(handle)
                views.append(f'{handle},{base},{kind}x{channels},4,2,2')
            args = struct.pack(f'<{len(handles)}Q', *handles)
            yield f'pixel{n}', arena, views, args, 1

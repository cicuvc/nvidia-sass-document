"""Offline tex.base, tex.level, tex.grad and tld4 PTX coverage for nvcc_arrays.py."""

from itertools import product
from math import floor
import struct

import numpy as np

from semu.tools.triton_replay import Arena


SHAPES = {'1d': 1, 'a1d': 1, '2d': 2, 'a2d': 2, '3d': 3, 'cube': 2, 'acube': 2}
RETURNS = {'v4.f32': ('float4', 'f'), 'v4.f16': ('ushort4', 'h'), 'v2.f16x2': ('uint2', 'r')}
INT_COORD = (2, 1, 1)
FLOAT_COORD = (0.3125, 0.4375, 0.1875)
DELTA = (1, -1, 2)


def forms(shape, dtype):
    # Cubes do not support integer coordinates or offsets.
    flags = (False,) if shape.endswith("cube") else (False, True)
    for integer, offset, level in product(flags, flags, (False, True)):
        yield dtype, integer, offset, level, None
    if dtype == 'v4.f32' and SHAPES[shape] == 2:
        for offset, comp in product(flags, range(4)):
            yield 'v4.f32', False, offset, False, comp


def instruction(shape, dtype, integer, offset, level, comp):
    ty, reg = RETURNS[dtype]
    count = int(ty[-1])
    dest = ','.join(f'"={reg}"(p.{c})' for c in 'xyzw'[:count])
    args = ['"l"(t)']

    def operand(x):
        args.append(f'"f"({x}f)' if isinstance(x, float) else f'"r"({x})')
        return f'%{count + len(args) - 1}'

    n = SHAPES[shape]
    coords = [operand(1)] if shape.startswith('a') else []
    if shape.endswith('cube'):
        # -Z projects to (0.3125, 0.4375) on face 5.
        values = (0.375, 0.125, -1.0)
    else:
        values = (INT_COORD if integer else FLOAT_COORD)[:n]
    coords.extend(map(operand, values))
    if len(coords) == 3:
        coords.append(coords[-1])
    op = f"tld4.{'rgba'[comp]}" if comp is not None else ('tex.level' if level else 'tex.base')
    out = ','.join(f'%{i}' for i in range(count))
    ctype = 's32' if integer else 'f32'
    asm = f"{op}.{shape}.{dtype}.{ctype} {{{out}}}, [%{count},{{{','.join(coords)}}}]"
    if level:
        asm += ', ' + operand(1 if integer else 1.0)
    if offset:
        delta = list(map(operand, DELTA[:n]))
        if n == 3:
            delta.append(delta[-1])
        asm += ', {' + ','.join(delta) + '}'
    return f'  {{ {ty} p; asm volatile("{asm};" : {dest} : {", ".join(args)});\n' \
           f'    *out++ = p; }}'


def source():
    lines = []
    # Keep result types in separate kernels. Otherwise ptxas can
    # merge the half fetches with matching full-precision requests.
    for shape, (dtype, (ty, _)) in product(SHAPES, RETURNS.items()):
        lines.append(f'extern "C" __global__ void read_{shape}_{ty}(cudaTextureObject_t t, {ty} *out) {{')
        lines.extend(instruction(shape, *form) for form in forms(shape, dtype))
        lines.append('}')
    return '\n'.join(lines) + '\n'


def texels(n, layers, level):
    size = 8 >> level
    shape = (layers,) + (1,) * (3 - n) + (size,) * n + (4,)
    # Each texel stays distinct after rounding to FP16. One FP32 ulp
    # toward zero distinguishes nearest from truncation.
    bits = np.arange(np.prod(shape), dtype='<u2') + (0x4000 if level else 0x3000)
    return np.nextafter(bits.view('<f2').astype('<f4'), np.float32(0)).reshape(shape)


def cases():
    for (shape, n), (dtype, (ty, _)) in product(SHAPES.items(), RETURNS.items()):
        cube = shape.endswith("cube")
        layers = (6 if cube else 1) * (2 if shape.startswith('a') else 1)
        base, mip = (texels(n, layers, i) for i in (0, 1))
        result = bytearray()
        for _, integer, offset, level, comp in forms(shape, dtype):
            data = mip if level else base
            pos = [0, 0, 0]
            for axis in range(n):
                p = INT_COORD[axis] if integer else FLOAT_COORD[axis] * data.shape[-2]
                pos[axis] = floor(p - (0.5 if comp is not None else 0)) + (DELTA[axis] if offset else 0)
            x, y, z = pos
            # All layered probes select layer one, all cubes face -Z.
            surface = data[layers - 1, z]
            value = surface[y, x]
            if comp is not None:
                value = surface[[y+1, y+1, y, y], [x, x+1, x+1, x], comp]
            packed = value.astype('<f4' if dtype == 'v4.f32' else '<f2').tobytes()
            result.extend(packed)
        arena = Arena()
        a, b = arena.buffer(base).offset, arena.buffer(mip).offset
        w, h, d = base.shape[-2:0:-1]
        view = f'7,{a},f32x4,{w},{h},{d},normalized,mip={b}'
        if layers > 1:
            view += f',layers={layers}'
        dst = arena.buffer(b'\x95' * len(result), result).offset
        yield f'read_{shape}_{ty}', arena, [view], struct.pack('<QQ', 7, dst), 1


# The runtime ABI uses the same entry for four f16 values and two
# f16x2 pairs. Check both PTX forms and the callers generated for them.
GRAD_RETURNS = {**RETURNS, 'v4.s32': ('int4', 'r'), 'v4.u32': ('uint4', 'r')}
GRAD_SHAPES = ('3d', 'cube', 'acube')


def gradient_forms(shape):
    if shape == '3d':
        yield from product(('f32', 's32'), (False, True), (False, True))
    else:
        yield from product(('f32',), (False,), (False, True))


def gradient_instruction(shape, dtype, ctype, offset, predicate):
    ty, reg = GRAD_RETURNS[dtype]
    n = int(ty[-1])
    dest = [f'"={reg}"(v.{c})' for c in 'xyzw'[:n]]
    out = ','.join(f'%{i}' for i in range(n))
    start = done = ''
    if predicate:
        dest.append('"=r"(r)')
        start = '.reg .pred p; '
        done = f' selp.u32 %{n}, 1, 0, p;'
    i = len(dest)
    args = ['"l"(t)']

    def arg(v):
        args.append(f'"r"({v})' if isinstance(v, int) else f'"f"({v}f)')
        return f'%{i + len(args) - 1}'

    if shape == '3d':
        values = (0.375, 0.625, 0.625, 0.0)
        if ctype == 's32':
            # Both entries receive FP32 bits. Swap x and y to separate
            # the two calls and catch an accidental numeric conversion.
            values = struct.unpack('<4I', struct.pack('<4f', 0.625, 0.375, 0.625, 0.0))
    else:
        values = (0.375, 0.125, -1.0, 0.0) if shape == 'cube' else (1, 0.375, 0.125, -1.0)
    coords = ','.join(map(arg, values))
    zero = arg(0.0)
    deriv = '{' + ','.join([zero] * 4) + '}'
    suffix = ', {' + ','.join(map(arg, (1, 0, -1, 0))) + '}' if offset else ''
    asm = (f'{start}tex.grad.{shape}.{dtype}.{ctype} {{{out}}}{"|p" if predicate else ""}, '
           f'[%{i},{{{coords}}}], {deriv}, {deriv}{suffix};{done}')
    return (f'  {{ {ty} v; unsigned r = 2; asm volatile("{{{asm}}}"\n'
            f'          : {", ".join(dest)} : {", ".join(args)});\n'
            f'    *out++ = v; *res++ = r; }}')


def gradient_source():
    lines = []
    for shape, (dtype, (ty, _)) in product(GRAD_SHAPES, GRAD_RETURNS.items()):
        lines.append(f'extern "C" __global__ void grad_{shape}_{ty}('
                     f'cudaTextureObject_t t, {ty} *out, unsigned *res) {{')
        lines.extend(gradient_instruction(shape, dtype, *form) for form in gradient_forms(shape))
        lines.append('}')
    return '\n'.join(lines) + '\n'


def gradient_cases():
    for shape, (ty, _) in product(GRAD_SHAPES, GRAD_RETURNS.values()):
        volume = shape == '3d'
        slices = {'3d': 4, 'cube': 6, 'acube': 12}[shape]
        kind = {'int4': 's', 'uint4': 'u'}.get(ty, 'f')
        raw = np.arange(slices * 4 * 4 * 4).reshape(slices, 4, 4, 4)
        if kind == 'u':
            data = (raw + 0x80000000).astype('<u4')
        else:
            data = (raw - 253).astype('<i4' if kind == 's' else '<f4')
        output = []
        status = []
        for ctype, offset, predicate in gradient_forms(shape):
            if volume:
                x, y = (1, 2) if ctype == 'f32' else (2, 1)
                output.append(data[2 - offset, y, x + offset])
            else:
                output.append(data[-1, 1, 1])
            status.append(1 if predicate else 2)
        values = np.stack(output).astype('<f2' if ty in ('ushort4', 'uint2') else data.dtype)
        arena = Arena()
        base = arena.buffer(data).offset
        layout = '4' if volume else f'1,layers={slices}'
        view = f'7,{base},{kind}32x4,4,4,{layout},normalized'
        dst = arena.buffer(bytes(values.nbytes), values).offset
        check = arena.buffer(bytes(4 * len(status)), np.array(status, dtype='<u4')).offset
        yield f'grad_{shape}_{ty}', arena, [view], struct.pack('<QQQ', 7, dst, check), 1

#!/usr/bin/env python3
"""Compile CUDA object intrinsics for three targets and replay without a GPU."""

import argparse
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tests import surface_cases, texture_cases  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402

SOURCE = Path(__file__).with_name("cuda_arrays.cu")
ONE = (1, 1, 1)


def probe_results(linear):
    # GB202, one thread. The x+0.249 gather crosses a 1/256 rounding
    # boundary and the last two coordinates probe the interpolation weights.
    return np.array([
        [7.75 if linear else 10, 0, 0, 0],
        [9, 10, 6, 5],
        [10, 11, 7, 6],
        [0, 0, 0, 0],
        [8.25 if linear else 10, 0, 0, 0],
        [4.796875 if linear else 4, 0, 0, 0],
        [9, 10, 11, 12],
        [7.74609375 if linear else 6, 0, 0, 0],
    ], dtype="<f4")


def check_native(nvcc, tmp):
    exe = tmp / "native"
    subprocess.run([nvcc, "-arch=sm_120", "-DNATIVE_PROBE", SOURCE, "-o", exe], check=True)
    output = subprocess.check_output([exe], timeout=15)
    if output != probe_results(False).tobytes() + probe_results(True).tobytes():
        raise AssertionError("native point/linear probe changed")
    print("Native SM120 sample and gather results match all 64 words")


def output(arena, expected):
    data = np.asarray(expected).tobytes()
    return arena.buffer(b"\x95" * len(data), data).offset


def cases():
    for linear in (False, True):
        a = Arena()
        base = a.buffer(np.arange(1, 17, dtype="<f4")).offset
        args = struct.pack("<QQQff", 7, 8, output(a, probe_results(linear)), 1.25, 2.0)
        yield "probe", a, [f"7,{base},f32,4,4,1" + (",linear" if linear else ""),
                           f"8,{base},f32,4,4,1"], args, 1

    a = Arena()
    vals = np.arange(3 * 29 * 4, dtype="<u4").reshape(3, 29, 4) * 37
    bindings = [f"{i + 7},{a.buffer(v).offset},u32x4,29,1,1" for i, v in enumerate(vals)]
    i = np.arange(29)
    index = (i ^ (i >> 1)) % 3
    inputs = a.buffer((index + 7).astype("<u8"))
    args = struct.pack("<QQ", inputs.offset, output(a, vals[index, i]))
    yield "handles", a, bindings, args, 29

    a = Arena()
    base = a.buffer(bytes(128)).offset
    args = struct.pack("<QQQ", 1, 2, output(a, np.array([11, 2, 3], dtype="<u4")))
    yield "dim_query", a, [f"1,{base},u8,11,2,1", f"2,{base},u8,3,6,1"], args, 1

    # Explicit PTX language-enum values. The two objects have different
    # indices, layouts and channel codes. No sampling is needed here.
    for idx, mode in enumerate(("wrap", "mirror", "clamp", "border")):
        a = Arena()
        base = a.buffer(bytes(1024)).offset
        tex, surf = 203 + idx, 7 + idx
        layered = 0 if idx == 0 else idx
        texture = f"{tex},{base},f32,4,4,1,{mode},channel-type=51,channel-order=71"
        surface = f"{surf},{base},u8,4,4,1,channel-type=17,channel-order=33"
        if layered:
            texture += f",layers={layered}"
            surface += f",layers={layered}"
        if idx & 1:
            texture += ",linear,normalized"
            surface += ",linear-memory"
        if idx & 2:
            texture += f",mip={base + 512}"
        addr, linear, levels = (0, 1, 3, 4)[idx], idx & 1, 2 if idx & 2 else 0
        expected = [addr, addr, addr, linear, linear, 51, 71, layered, levels, 0,
                    17, 33, linear, layered]
        args = struct.pack("<QQQ", tex, surf, output(a, np.array(expected, dtype="<u4")))
        yield "object_queries", a, [texture, surface], args, 1

    a = Arena()
    data = np.arange(2 * 3 * 8 * 4, dtype="<f4").reshape(2, 3, 8, 4)
    base = a.buffer(data).offset
    expect = np.vstack((data[1, 2][:, [2, 0]], data[1, 0, :, :2]))
    args = struct.pack("<QQffi", 7, output(a, expect), 0.25, 2.5, 1)
    yield "layered", a, [f"7,{base},f32x4,8,3,1,layers=2"], args, 8

    a = Arena()
    data = np.arange(64, dtype="<f4").reshape(4, 4, 4)
    lo = np.arange(16, dtype="<f4").reshape(2, 2, 4) + 100
    base, mip = a.buffer(data).offset, a.buffer(lo).offset
    expect = np.stack(((data[1, 3] + lo[0, 1]) * 0.5, lo[0, 1]))
    args = struct.pack("<QQfff", 7, output(a, expect), 0.875, 0.375, 0.5)
    yield "mip", a, [f"7,{base},f32x4,4,4,1,mip={mip},normalized,mip-linear"], args, 1

    a = Arena()
    base = a.buffer(data).offset
    args = struct.pack("<QQffii", 7, output(a, [data[2, 1], data[1, 1]]), 2.25, 1.5, -1, 1)
    yield "offsets", a, [f"7,{base},f32x4,4,4,1"], args, 1

    a = Arena()
    faces = np.arange(12 * 2 * 2 * 4, dtype="<f4").reshape(12, 2, 2, 4)
    base = a.buffer(faces).offset
    args = struct.pack("<QQfffi", 7, output(a, faces[[5, 11], 0, 0]), 0.5, 0.5, -1, 1)
    yield "cube", a, [f"7,{base},f32x4,2,2,1,layers=12"], args, 1

    a = Arena()
    voxels = np.arange(32, dtype="<f2").reshape(2, 2, 2, 4)
    base = a.buffer(voxels).offset
    args = struct.pack("<QQfff", 7, output(a, voxels.astype("<f4").mean((0, 1, 2))), 1, 1, 1)
    yield "volume", a, [f"7,{base},f16x4,2,2,2,linear"], args, 1

    a = Arena()
    data = np.arange(2 * 2 * 3 * 8 * 4, dtype="<u4").reshape(2, 2, 3, 8, 4)
    after = data.copy()
    after[0, 0, 2] = data[0, 0, 0]
    base = a.buffer(data, after).offset
    expect = np.vstack((data[0, 0, 0], data[0, 0, 2], data[0, 1, 2], data[1, 0, 2]))
    args = struct.pack("<QQii", 7, output(a, expect), 2, 1)
    yield "surface", a, [f"7,{base},u32x4,8,3,2,layers=2"], args, 8

    a = Arena()
    after = bytearray(32)
    after[20:24] = bytes([0, 128, 255, 255])
    base = a.buffer(bytes(32), after).offset
    args = struct.pack("<Qii4f", 7, 1, 1, -1.0, 0.5, 1.0, 1.25)
    yield "store", a, [f"7,{base},unorm8x4,4,2,1"], args, 1

    a = Arena()
    before = np.arange(24, dtype="<u4")
    after = before.copy()
    after[10] += 96
    base = a.buffer(before, after).offset
    args = struct.pack("<Qii", 7, 8, 1)
    yield "reduce", a, [f"7,{base},u32,8,3,1"], args, 32

    a = Arena()
    base = a.buffer(np.arange(16, dtype="<f4")).offset
    args = struct.pack("<QQff", 7, output(a, np.array([9, 1], dtype="<f4")), 1.25, 2)
    yield "sparse", a, [f"7,{base},f32,4,4,1"], args, 1

    a = Arena()
    texel = np.array([1, -2, 0.5, -1], dtype="<f4")
    base = a.buffer(texel).offset
    args = struct.pack("<QQff", 7, output(a, texel.astype("<f2")), 0, 0)
    yield "half_tex", a, [f"7,{base},f32x4,1,1,1"], args, 1


def gradient_cases():
    a = Arena()
    large = np.arange(2 * 4 * 4 * 4, dtype="<f4").reshape(2, 4, 4, 4)
    small = np.arange(2 * 2 * 2 * 4, dtype="<f4").reshape(2, 2, 2, 4) + 128
    base, mip = a.buffer(large).offset, a.buffer(small).offset
    args = struct.pack("<QQiii", 7, output(a, [large[1, 3, 0], small[1, 0, 1]]), 1, -1, 1)
    yield "layered_grad", a, [f"7,{base},f32x4,4,4,1,layers=2,normalized,mip={mip}"], args, 1

    a = Arena()
    line = np.arange(8 * 4, dtype="<f4").reshape(8, 4) + 200
    row = a.buffer(line).offset
    base, mip = a.buffer(large[0]).offset, a.buffer(small[0]).offset
    args = struct.pack("<QQQii", 7, 8, output(a, [line[3], small[0, 0, 1]]), 1, -1)
    yield "planar_grad", a, [f"7,{row},f32x4,8,1,1,normalized",
                            f"8,{base},f32x4,4,4,1,normalized,mip={mip}"], args, 1

    # Heterogeneous derivative lengths select both mip levels in one warp.
    # Each texel is unique, exposing xyz swaps and stack aliasing across lanes.
    a = Arena()
    voxels = np.arange(256, dtype="<f4").reshape(4, 4, 4, 4)
    small = np.arange(32, dtype="<f4").reshape(2, 2, 2, 4) + 256
    base, mip = a.buffer(voxels).offset, a.buffer(small).offset
    expect = np.stack([small[i >> 2, i >> 1 & 1, i & 1] if i & 3 else voxels[2 * (i >> 2), 0, 0]
                       for i in range(8)])
    args = struct.pack("<QQQ", 7, output(a, np.tile(expect, (2, 1))),
                       output(a, np.ones(8, dtype=np.uint8)))
    yield "volume_grad", a, [f"7,{base},f32x4,4,4,4,normalized,mip={mip}"], args, 8

    a = Arena()
    large = np.arange(12 * 4 * 4 * 4, dtype="<f4").reshape(12, 4, 4, 4)
    small = np.arange(12 * 2 * 2 * 4, dtype="<f4").reshape(12, 2, 2, 4) + 768
    base, mip = a.buffer(large).offset, a.buffer(small).offset
    args = struct.pack("<QQ", 7, output(a, [small[0, 1, 1], small[9, 1, 1], large[0, 1, 1]]))
    yield "cube_grad", a, [f"7,{base},f32x4,4,4,1,layers=12,normalized,mip={mip}"], args, 1

    a = Arena()
    signed = (np.arange(32, dtype="<i4") - 50).reshape(2, 2, 2, 4)
    unsigned = (np.arange(96, dtype="<u4") + 0x80000000).reshape(6, 2, 2, 4)
    v, c = a.buffer(signed).offset, a.buffer(unsigned).offset
    args = struct.pack("<QQQQ", 7, 8, output(a, signed[1, 1, 0]), output(a, unsigned[5, 0, 0]))
    yield "integer_grad", a, [f"7,{v},s32x4,2,2,2,normalized",
                             f"8,{c},u32x4,2,2,1,layers=6,normalized"], args, 1

    a = Arena()
    base = a.buffer(voxels).offset
    args = struct.pack("<QQQiii", 7, output(a, voxels[1, 2, 2]),
                       output(a, voxels[2, 2, 1].astype("<f2")), 1, 0, -1)
    yield "volume_offset_grad", a, [f"7,{base},f32x4,4,4,4,normalized"], args, 1

    yield from texture_cases.gradient_cases()


def independent_cases():
    # ptxas accepts .u64 handles in texmode_independent. Each SASS UR
    # pair contains two low words. The high words are deliberately junk.
    image = (0x34 << 32) | 7
    sampler = (0x56 << 32) | 9
    for mode, address_code, linear, forced in (
            ("border", 4, False, False), ("wrap", 0, True, False),
            ("clamp", 3, False, True), ("clamp", 3, True, True)):
        state = f"9,0,f32,1,1,1,{mode},mip-linear"
        state += ",linear" if linear else ""
        state += ",force-unnormalized" if forced else ""

        arena = Arena()
        desc = "7,0,f32x4,4,4,1,normalized,layers=5,channel-type=31,channel-order=42,mip=512"
        attrs = [4, 4, 1, 1, 31, 42, 5, 2, 0, address_code, address_code, address_code, linear, forced]
        dst = output(arena, np.array(attrs, dtype="<u4"))
        yield "attributes", arena, [desc, state], struct.pack("<QQQ", image, sampler, dst), 1

        arena = Arena()
        base = np.arange(1, 65, dtype="<f4").reshape(4, 4, 4)
        mip = np.arange(101, 117, dtype="<f4").reshape(2, 2, 4)
        desc = f"7,{arena.buffer(base).offset},f32x4,4,4,1,normalized,mip={arena.buffer(mip).offset}"
        x, y = (1., 2.) if forced else (0.25, 0.5)
        # Both inputs point to the same 2x2 footprint at the base level.
        point = base[1:3, :2].mean((0, 1)) if linear else base[2, 1]
        if forced:
            level = mip[1].mean(0) if linear else mip[1, 1]
        else:
            level = mip[:, 0].mean(0) if linear else mip[1, 0]
        # dPdx=0.5 selects LOD 1 for normalized 4-wide input, else 0.
        grad = point if forced else level
        gather = base[[2, 2, 1, 1], [0, 1, 1, 0], 1]
        if mode == "border":
            neg = np.zeros(4, dtype="<f4")
        elif mode == "wrap":
            neg = base[1:3, 2:4].mean((0, 1))
        else:
            neg = base[1:3, 0].mean(0) if linear else base[2, 0]
        result = np.stack((point, grad, gather, mip[0, 1], (point + level) / 2, neg))
        args = struct.pack("<QQQff", image, sampler, output(arena, result), x, y)
        yield "sample_2d", arena, [desc, state], args, 1

    arena = Arena()
    data = np.arange(1, 257, dtype="<f4").reshape(4, 4, 4, 4)
    desc = f"7,{arena.buffer(data).offset},f32x4,4,4,4,normalized"
    state = "9,0,f32,1,1,1,force-unnormalized"
    expected = data[2, 2, 1].tobytes() + data[2, 1, 2].tobytes() + struct.pack("<I", 1)
    dst = arena.buffer(bytes(len(expected)), expected).offset
    yield "sample_volume", arena, [desc, state], struct.pack("<QQQ", image, sampler, dst), 1

    arena = Arena()
    data = np.arange(12 * 4 * 4 * 4, dtype="<f4").reshape(12, 4, 4, 4)
    base = arena.buffer(data).offset
    cube = f"7,{base},f32x4,4,4,1,layers=6,linear"
    layers = f"8,{base},f32x4,4,4,1,layers=12,linear"
    # The point sampler overrides image filtering on the -Z face.
    dst = output(arena, data[[5, 11], 1, 1])
    args = struct.pack("<QQQQ", image, 8, sampler, dst)
    yield "sample_cubes", arena, [cube, layers, "9,0,f32,1,1,1"], args, 1


def reference_cases(cubin):
    # Resolve handles independently from the ELF64 symbol table. ptxas
    # may number the same source names differently for each architecture.
    image = cubin.read_bytes()
    shoff, = struct.unpack_from("<Q", image, 40)
    stride, count = struct.unpack_from("<HH", image, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", image, shoff + stride * i) for i in range(count)]
    table = next(s for s in sections if s[1] == 2)
    strings = sections[table[6]][4]
    objects = {}
    for index in range(table[5] // table[9]):
        off, info = struct.unpack_from("<IB", image, table[4] + index * table[9])
        if (info & 15) in (10, 11, 12):
            name = image[strings + off:].split(b"\0", 1)[0].decode()
            objects[name] = index

    if "module_texture" in objects:
        arena = Arena()
        tex = np.arange(1, 65, dtype="<f4").reshape(4, 4, 4)
        base = arena.buffer(tex).offset
        bindings = [f"{objects['module_texture']},{base},f32x4,4,4,1,linear,normalized",
                    f"{objects['entry_texture']},{base},f32x4,4,4,1"]
        expected = tex[1:3, :2].mean((0, 1)).tobytes() + tex[0, 0].tobytes()
        expected += struct.pack("<4I", 1, 0, 1, 0)
        dest = arena.buffer(bytes(len(expected)), expected).offset
        yield "unified_refs", arena, bindings, struct.pack("<Q", dest), 1
        return

    # mov.u64 adds a type tag to the relocated low word. istypep
    # receives the same bit patterns through an ordinary parameter.
    handles = [objects[name] | (1 << (61 + i))
               for i, name in enumerate(("image", "state", "surface_data"))]
    for i, value in enumerate(handles + [0]):
        arena = Arena()
        expected = struct.pack("<3Q3I", *handles, i == 0, i == 1, i == 2)
        dest = arena.buffer(bytes(len(expected)), expected).offset
        yield "opaque_addresses", arena, [], struct.pack("<QQ", dest, value), 1

    for entry in (True, False):
        arena = Arena()
        tex = np.arange(1, 65, dtype="<f4").reshape(4, 4, 4)
        surf = np.arange(100, 124, dtype="<u4").reshape(2, 3, 4)
        t, s, u = ("t", "s", "surf") if entry else ("image", "state", "surface_data")
        bindings = [
            f"{objects[t]},{arena.buffer(tex).offset},f32x4,4,4,1,normalized",
            f"{objects[s]},0,f32,1,1,1," + ("linear,border" if entry else "clamp"),
            f"{objects[u]},{arena.buffer(surf).offset},u32x4,3,2,1,channel-order=41",
        ]
        linear = tex[1:3, :2].mean((0, 1)).tobytes()
        if entry:
            expected = linear + surf[0, 2].tobytes() + struct.pack("<4I", 4, 1, 3, 4)
        else:
            # fixed_state is initialized by the module. Its linear sample
            # uses texel coordinates, the uninitialized sampler uses clamp.
            expected = tex[3, 3].tobytes() + linear + surf[1, 1].tobytes()
            expected += struct.pack("<12I", 4, 1, 2, 41, 1, 4, 3, 1, 1, 0, 0, 3)
        dest = arena.buffer(bytes(len(expected)), expected).offset
        name = "entry_refs" if entry else "global_refs"
        yield name, arena, bindings, struct.pack("<Q", dest), 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--nvcc", default="nvcc")
    parser.add_argument("--native", action="store_true", help="also run two SM120 one-thread probes")
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    tests = 0
    failures = []
    with tempfile.TemporaryDirectory(prefix="semu-array-") as tmp:
        tmp = Path(tmp)
        if args.native:
            check_native(args.nvcc, tmp)
        gradients = tmp / "cuda_gradients.cu"
        gradients.write_text(SOURCE.with_name("cuda_gradients.cu").read_text() +
                             "\n" + texture_cases.gradient_source())
        surfaces = tmp / "cuda_surfaces.cu"
        surfaces.write_text(surface_cases.source())
        textures = tmp / "cuda_textures.cu"
        textures.write_text(texture_cases.source())
        # The two ptxas paths place device functions in c[4] or directly
        # in a split 55-bit immediate with explicit return PC relocations.
        independent = SOURCE.with_name("independent_textures.ptx")
        suites = (("", SOURCE, lambda _: cases(), []),
                  ("surface_", surfaces, lambda _: surface_cases.cases(), []),
                  ("texture_", textures, lambda _: texture_cases.cases(), []),
                  ("sampler_", independent, lambda _: independent_cases(), []),
                  ("refs_", SOURCE.with_name("array_refs.ptx"), reference_cases, []),
                  ("unified_", SOURCE.with_name("array_refs_unified.ptx"), reference_cases, []),
                  ("gradient_", gradients, lambda _: gradient_cases(), []),
                  ("gradient_abs_", gradients, lambda _: gradient_cases(), ["-Xptxas=-pic=false"]))
        for arch in (90, 100, 120):
            for name, source, samples, flags in suites:
                cubin = tmp / (source.stem + ".cubin")
                subprocess.run([args.nvcc, "-cubin", f"-arch=sm_{arch}", *flags, source, "-o", cubin],
                               check=True, timeout=90)
                for n, (kernel, a, bindings, params, threads) in enumerate(samples(cubin)):
                    path = (args.keep or tmp) / f"sm{arch}" / f"{name}{n:02d}_{kernel}"
                    Launch(arch, kernel, ONE, (threads, 1, 1), ONE, 0, params.hex(), a.segments,
                           len(a.before), arrays=bindings).save(path, cubin.read_bytes(), a)
                    for mode in ("precise", "fast", "mechanism"):
                        tests += 1
                        try:
                            extra = ["--hazards=trap"] if mode == "mechanism" else []
                            replay(args.cli, path, mode, extra, timeout=10)
                        except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as err:
                            failures.append(f"sm{arch} {path.name} {mode} {err}")
    print(f"CUDA array replays passed {tests - len(failures)}/{tests}")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()

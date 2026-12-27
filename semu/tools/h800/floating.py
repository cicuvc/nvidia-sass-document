"""Non-timed FP controls. Each lane has three inputs and one word per result."""
import struct

from semu.tools.triton_replay import Arena, Launch

# The low 16 bits are also read as FP16 or BF16 for the scalar conversions.
WORDS = (
    0x00000000, 0x80000000, 0x00000001, 0x80000001,
    0x007fffff, 0x807fffff, 0x00800000, 0x80800000,
    0x3f800000, 0xbf800000, 0x3f801000, 0x3f801001,
    0x3f808000, 0xbf808000, 0x3f818000, 0x3f818001,
    0x7f7fffff, 0xff7fffff, 0x7f800000, 0xff800000,
    0x7f800001, 0xff800001, 0x7fc00000, 0xffc12345,
    0x7fffffff, 0xffffffff, 0x7ff77ff7, 0xfff7fff7,
    0x3c003c00, 0xbc00bc00, 0x7c007c00, 0xfc00fc00,
    0x7f807f80, 0xff80ff80, 0x7fc17fc1, 0x80008000,
    0x00010001, 0x03ff03ff, 0x04000400, 0x7bff7bff,
    0x3f003f00, 0xbf00bf00, 0x3f7f7fff, 0x3f7f8000,
    0x33000000, 0x33000001, 0x33800000, 0x387fe000,
    0x477fe000, 0x477ff000, 0x47800000, 0x7f7f8000,
    0x43e00000, 0xc3e00000, 0x47600000, 0xc7600000,
    0x3a800000, 0x3a800001, 0x37000000, 0x37000001,
    0x7e007e00, 0xfe00fe00, 0x7d017d01, 0xfd01fd01,
)


def packed():
    # Rotate the marker over A, B and C, including both signs, negative
    # zero, payloads one unit away and the canonical NaN in the other half.
    halves = (0x7ff7, 0xfff7, 0x7ff6, 0x7ff8, 0x7fff, 0x8000, 0, 0x0001)
    for i in range(64):
        v = halves[i % 8] | (halves[(i + 3) % 8] << 16)
        one = 0x3c003c00 if i < 32 else 0x3f803f80
        args = (v, one, 0x7fff4000) if i % 32 < 24 else (v, v ^ 0x80008000, one)
        rotate = i // 8 % 4
        yield args[rotate:] + args[:rotate]


def scalar():
    for i, a in enumerate(WORDS):
        b = WORDS[i ^ 1]
        yield a, b, WORDS[(i * 5 + 9) % len(WORDS)]


def controls():
    yield "packed", list(packed()), [
        (f"fma.rn{mode}.{ty}", 32, "%a, %b, %c")
        for ty in ("f16x2", "bf16x2") for mode in ("", ".oob")]
    yield "scalar", list(scalar()), [
        *((f"{op}.f32", 32, "%a, %b")
          for op in ("add.rn", "mul.rn", "min", "max", "min.NaN", "max.NaN")),
        ("fma.rn.f32", 32, "%a, %b, %c"),
        *((f"cvt.{rnd}.{ty}.f32", 16, "%a")
          for ty in ("f16", "bf16") for rnd in ("rn", "rz", "rm", "rp")),
        *((f"cvt.f32.{ty}", 32, "%h") for ty in ("f16", "bf16")),
        ("cvt.rn.bf16.f16", 16, "%h"), ("cvt.rn.f16.bf16", 16, "%h"),
        *((f"cvt.rn.{ty}x2.f32", 32, "%a, %b") for ty in ("f16", "bf16")),
        *((f"cvt.rn.satfinite.{ty}x2.f32", 16, "%a, %b") for ty in ("e4m3", "e5m2")),
        *((f"cvt.rn.f16x2.{ty}x2", 32, "%h") for ty in ("e4m3", "e5m2")),
    ]


def samples():
    for name, rows, ops in controls():
        stride = (3 + len(ops)) * 4
        code = [f""".version 8.8
.target sm_90a
.address_size 64
.visible .entry probe(.param .u64 buf) {{
    .reg .u64 %p;
    .reg .u32 %i;
    .reg .b16 %h, %v16;
    .reg .b32 %a, %b, %c, %v32;
    ld.param.u64 %p, [buf];
    mov.u32 %i, %tid.x;
    mad.wide.u32 %p, %i, {stride}, %p;
    ld.global.b32 %a, [%p];
    ld.global.b32 %b, [%p+4];
    ld.global.b32 %c, [%p+8];
    ld.global.b16 %h, [%p];"""]
        for i, (op, width, args) in enumerate(ops):
            code.append(f"    {op} %v{width}, {args};")
            code.append(f"    st.global.b{width} [%p+{12 + 4*i}], %v{width};")
        code.extend(["    ret;", "}", ""])
        arena = Arena()
        data = b"".join(struct.pack("<III", *abc).ljust(stride, b"\xd3") for abc in rows)
        pos = arena.buffer(data).offset
        launch = Launch(90, "probe", (1, 1, 1), (len(rows), 1, 1), (1, 1, 1), 0,
                        struct.pack("<Q", pos).hex(), arena.segments, len(arena.before))
        yield name, "\n".join(code), launch, arena, ops

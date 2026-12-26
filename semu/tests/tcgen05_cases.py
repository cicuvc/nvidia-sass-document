"""Independent 128x64 SM100 dense and sparse tcgen05 operands for nvcc_matrix."""

from __future__ import annotations

import numpy as np

from semu.tests.matrix_fragments import BITS, encode, shared_words, sparse_matrix

# PTX instruction descriptor values. Packed MXFP4 uses a different code
# from the padded E2M1 element in an F8/F6/F4 group.
TYPE = {"tf32": 2, "bf16": 1, "f16": 0, "u8": 0, "s8": 1,
        "e4m3": 0, "e5m2": 1, "e2m3": 3, "e3m2": 4, "e2m1": 5, "fp4": 1}


def packed_tile(values, ty):
    """Encode K-major chunks with 16 bytes per row per chunk."""
    if ty not in ("e2m3", "e3m2", "e2m1", "fp4"):
        return shared_words(values, ty)
    # FP6 and FP4 in kind::f8f6f4 encode 16 elements per 16-byte
    # chunk. In kind::mxf4 there is no padding after the 16th nibble.
    bits = 4 if ty in ("e2m1", "fp4") else 6
    count = 32 if ty == "fp4" else 16
    code = encode(values, "fp4" if ty == "e2m1" else ty)
    binary = ((code[..., None] >> np.arange(bits)) & 1).reshape(len(values), -1, count * bits)
    padded = np.pad(binary, ((0, 0), (0, 0), (0, 128 - count * bits)))
    return np.packbits(padded, axis=2, bitorder="little").transpose(1, 0, 2).copy()


def metadata(codes, selector):
    """PTX sparsity metadata figures 287–292, M=128."""
    out = np.zeros((128, 2), np.uint32)
    if codes.shape[1] == 16:
        # One logical row uses two 32-bit words.
        values = codes.reshape(128, 2, 8)
        out[:] = (values << (np.arange(8) * 4)).sum(axis=2)
    else:
        # TF32 and half formats interleave rows i and i+8. The two
        # K halves occupy physical rows i and i+8 in one TMEM column.
        values = codes.reshape(8, 2, 8, 2, 4).transpose(0, 3, 2, 1, 4)
        out[:, selector] = (values.reshape(128, 8) << (np.arange(8) * 4)).sum(axis=1)
    return out


def scaled(values, groups, offset, ue4m3, rng):
    # Store four scale bytes per TMEM word and place the selected bytes
    # away from the low end, except when 4X uses the entire word.
    id_values = rng.integers(0, 3 + ue4m3, (len(values), groups))
    scales = np.take([0.5, 1., 2., 1.25], id_values)
    bytes_ = np.take([0x30, 0x38, 0x40, 0x3a] if ue4m3 else [126, 127, 128], id_values)
    words = np.zeros((32, 4), np.uint32)
    packed = (bytes_ << (8 * (np.arange(groups) + offset))).sum(axis=1)
    words[:, :len(values) // 32] = packed.reshape(-1, 32).T
    return values * scales.repeat(values.shape[1] // groups, axis=1), words


def kinds():
    for stem, af, bf, groups in (
        ("half", "f16", "f16", 0),
        ("half", "bf16", "bf16", 0),
        ("tf32", "tf32", "tf32", 0),
        ("int8", "u8", "s8", 0),
        ("fp8", "e4m3", "e5m2", 0),
        ("fp8", "e2m3", "e4m3", 0),
        ("fp8", "e2m1", "e3m2", 0),
        ("mx8", "e4m3", "e5m2", 1),
        ("mx8", "e2m1", "e3m2", 1),
        ("mx4", "fp4", "fp4", 2),
        ("nv4", "fp4", "fp4", 4),
    ):
        for sparse in (False, True):
            symbol = stem + "_tile" + ("_sp" if sparse else "")
            suffix = f"_{af}_{bf}"
            rng = np.random.default_rng(630)
            k = 64 if af == "fp4" else 256 // BITS[af]
            a = rng.integers(0 if af == "u8" else -3, 4, (128, k), np.int32)
            b = rng.integers(-3, 4, (64, k * (1 + sparse)), np.int32)
            raw_a, raw_b = packed_tile(a, af), packed_tile(b, bf)
            desc = (1 << 27) | (8 << 17) | (TYPE[af] << 7) | (TYPE[bf] << 10)
            meta = np.zeros((128, 2), np.uint32)
            if sparse:
                selector = int(k <= 16)
                desc |= 4 | selector
                a, codes = sparse_matrix(a, af, rng)
                a = a.reshape(128, k * 2)
                meta = metadata(codes, selector)

            sa = sb = np.zeros((32, 4), np.uint32)
            if groups:
                ai, bi = {1: (2, 1), 2: (2, 0), 4: (0, 0)}[groups]
                ue4m3 = groups == 4
                desc |= (ai << 29) | (bi << 4) | (int(not ue4m3) << 23)
                a, sa = scaled(a, groups, ai, ue4m3, rng)
                b, sb = scaled(b, groups, bi, ue4m3, rng)
            else:
                desc |= (2 if stem == "int8" else 1) << 4

            ref = (a @ b.T).astype(np.int32 if stem == "int8" else np.float32)
            yield symbol, suffix, ref, (raw_a, raw_b, meta, sa, sb, desc)


def views():
    rng = np.random.default_rng(1791)
    # One source viewed under three multicast patterns and two padded
    # FP decompressions. The low 128 bits of each row are contiguous,
    # then the next 128 bits start at the descriptor's LBO increment.
    packed = rng.integers(0, 1 << 32, (2, 128, 4), np.uint32)
    rows = packed[0]
    blocks = [rows, np.tile(rows[:64], (2, 1)),
              rows[np.repeat([0, 32], 64) + np.arange(128) % 32],
              np.tile(rows[:32], (4, 1))]
    bits = np.unpackbits(rows.view(np.uint8), axis=1, bitorder="little")
    for width in (6, 4):
        fields = bits[:, :width * 16].reshape(128, 16, width)
        values = (fields << np.arange(width)).sum(axis=2)
        # tcgen05.cp uses E2M1 in bits 5:2 (PTX ISA, Figure 198).
        blocks.append((values << (6 - width)).astype(np.uint8).view(np.uint32))

    wide = np.concatenate(list(packed), axis=1)
    shifted = np.roll(wide, -1, axis=0)
    shifted[31::32] = wide[:4]
    expected = np.concatenate([*blocks, shifted], axis=1)
    yield "copy_views", "", expected, (packed,)

    # Produce integer-valued half results exactly, including disabled
    # rows that must preserve all 16 original elements.
    a = rng.integers(-3, 4, (128, 16)).astype(np.float32)
    b = rng.integers(-3, 4, (16, 16)).astype(np.float32)
    c = 8 * rng.integers(-8, 9, (128, 16)).astype(np.float32)
    mask = np.array([0x10101010, 0x55555555, 0x81000000, 0x80000003], np.uint32)
    disabled = np.unpackbits(mask.view(np.uint8), bitorder="little").astype(bool)
    expected = c / 8 - a @ b.T
    expected[disabled] = c[disabled]
    desc = (1 << 27) | (2 << 17) | (1 << 13)  # M128 N16, negate A
    args = (a.astype(np.float16), packed_tile(b, "f16"), c.astype(np.float16), mask, desc)
    yield "half_accumulate", "", expected.astype(np.float16), args

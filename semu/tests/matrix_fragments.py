"""Packed matrix inputs shared by the CPU-only ptxas and nvcc replay tests."""

import numpy as np


BITS = {"f16": 16, "bf16": 16, "tf32": 32, "f64": 64,
        "s8": 8, "u8": 8, "s4": 4, "u4": 4, "b1": 1, "fp4": 4,
        "e4m3": 8, "e5m2": 8, "e3m2": 8, "e2m3": 8, "e2m1": 8}
FP8 = ("e4m3", "e5m2")
SMALL = ("e2m1", "e2m3", "e3m2")


def encode(x, ty):
    if ty == "bf16":
        return x.astype(np.float32).view(np.uint32) >> 16
    if ty == "f16":
        return x.astype(np.float16).view(np.uint16)
    if ty == "f64":
        return x.astype(np.float64).view(np.uint64)
    if ty == "tf32":
        return x.astype(np.float32).view(np.uint32)
    if ty in ("s8", "u8", "b1"):
        return x.astype(np.uint8)
    if ty in ("s4", "u4"):
        return x.astype(np.uint8) & 15
    if ty == "fp4":
        return encode(x, "e2m1") >> 2
    # FP6 uses bits 5:0, FP4 uses bits 5:2 in each byte-sized container.
    codes = {"e4m3": (0, 0x38, 0x40, 0x44, 0x48), "e5m2": (0, 0x3c, 0x40, 0x42, 0x44),
             "e3m2": (0, 12, 16, 18, 20), "e2m3": (0, 8, 16, 20, 24),
             "e2m1": (0, 8, 16, 20, 24)}
    return np.take(codes[ty], np.abs(x)) | np.where(x < 0, 32 if ty in SMALL else 128, 0)


def fragment(x, ty):
    # PTX MMA A/B layouts. Group by logical row (or column for B),
    # then distribute consecutive register words across a four-lane group.
    rows = len(x)
    bits = BITS[ty]
    packed = max(1, 32 // bits)
    elements = encode(x, ty).reshape(rows, -1, packed).astype(np.uint64)
    shift = np.arange(packed, dtype=np.uint64) * bits
    raw = (elements << shift).sum(axis=2).astype(np.uint64 if bits == 64 else np.uint32)
    return raw.reshape(rows // 8, 8, -1, 4).transpose(1, 3, 2, 0).reshape(32, -1)


def sparse_matrix(a, ty, rng):
    # PTX §9.7.16.6.2. Keep one position per pair for TF32, two
    # positions per quartet for other types. Four-bit elements select
    # adjacent pairs as a unit.
    m, retained = a.shape
    tf32 = ty == "tf32"
    width = 2 if tf32 else 8 if BITS[ty] == 4 else 4
    groups = retained * 2 // width
    codes = (4, 14) if tf32 else (4, 8, 12, 9, 13, 14)
    meta = rng.choice(codes, (m, groups))
    dense = np.zeros((m, groups, width), dtype=a.dtype)
    row = np.arange(m)[:, None]
    col = np.arange(groups)
    if tf32:
        dense[row, col, (meta == 14).astype(int)] = a
    elif BITS[ty] == 4:
        # Each metadata position selects an adjacent pair.
        for j in range(4):
            index = (meta >> (2 * (j // 2))) & 3
            dense[row, col, 2 * index + j % 2] = a[:, j::4]
    else:
        dense[row, col, meta & 3] = a[:, ::2]
        dense[row, col, meta >> 2] = a[:, 1::2]

    return dense, meta


def sparsify(a, ty, rng, selector=0):
    dense, meta = sparse_matrix(a, ty, rng)
    m = len(a)
    # Two rows share each metadata word for f16/bf16/tf32. For bytes
    # the two rows occupy consecutive lanes within each quad.
    per_word = 8 if BITS[ty] <= 8 else 4
    words = (meta.reshape(m, -1, per_word) << (4 * np.arange(per_word))).sum(axis=2)
    lanes = np.zeros((8, 4), dtype=np.uint32)
    if per_word == 8:
        metadata = words.reshape(2, 8, -1).transpose(1, 2, 0).reshape(8, -1)
    else:
        metadata = words[:8] | (words[8:] << 16)
    width = metadata.shape[1]
    lanes[:, selector * width:(selector + 1) * width] = metadata
    return dense, lanes.reshape(32, 1)


def shared_words(x, ty):
    # K-major, no swizzle. Successive 16-byte lines of one row are
    # separated by all other rows. The descriptor uses SBO=8, LBO=M/N.
    if ty == "b1":
        x = np.packbits(x, axis=1, bitorder="little")
        ty = "u8"
    dtype = {8: np.uint8, 16: np.uint16, 32: np.uint32}[BITS[ty]]
    data = encode(x, ty).astype(dtype).view(np.uint32)
    return data.reshape(len(x), -1, 4).transpose(1, 0, 2).copy()

"""Independent SM100 single and paired CTA operands for nvcc_matrix."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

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
    """PTX sparsity metadata layouts for 64 or 128 logical rows per CTA."""
    rows = len(codes)
    out = np.zeros((rows, 2), np.uint32)
    if codes.shape[1] == 16:
        # One logical row uses two 32-bit words.
        values = codes.reshape(rows, 2, 8)
        out[:] = (values << (np.arange(8) * 4)).sum(axis=2)
    else:
        # TF32 and half formats interleave rows i and i+8. The two
        # K halves occupy physical rows i and i+8 in one TMEM column.
        values = codes.reshape(rows // 16, 2, 8, 2, 4).transpose(0, 3, 2, 1, 4)
        out[:, selector] = (values.reshape(rows, 8) << (np.arange(8) * 4)).sum(axis=1)
    return out


def scaled(values, groups, offset, ue4m3, rng, blocks):
    # Store four scale bytes per TMEM word and place the selected bytes
    # away from the low end, except when 4X uses the entire word.
    id_values = rng.integers(0, 3 + ue4m3, (len(values), groups))
    scales = np.take([0.5, 1., 2., 1.25], id_values)
    bytes_ = np.take([0x30, 0x38, 0x40, 0x3a] if ue4m3 else [126, 127, 128], id_values)
    words = np.zeros((blocks, 32, 4), np.uint32)
    packed = (bytes_ << (8 * (np.arange(groups) + offset))).sum(axis=1)
    words[:, :, :len(values) // (32 * blocks)] = packed.reshape(blocks, -1, 32).transpose(0, 2, 1)
    return values * scales.repeat(values.shape[1] // groups, axis=1), words


def packed_operand(values, ty, transpose):
    if not transpose:
        return packed_tile(values, ty)
    if ty != "tf32":
        return packed_tile(values.T.copy(), ty)
    # MN-major TF32 uses 128B swizzle with a 32B atom. A 4x32 tile
    # contains four K rows of four atoms each. Place all M or N tiles
    # before advancing to the next four K rows.
    rows, k = values.shape
    bits = encode(values, "tf32").astype(np.uint32)
    tiles = bits.T.reshape(k // 4, 4, rows // 32, 4, 8).transpose(0, 2, 1, 3, 4)
    atoms = np.arange(4)[:, None] ^ np.arange(4)
    return np.take_along_axis(tiles, atoms[None, None, :, :, None], axis=3)


@dataclass(frozen=True)
class Kind:
    stem: str
    af: str
    bf: str
    transpose_a: bool = False
    transpose_b: bool = False
    negate_a: bool = False
    negate_b: bool = False
    ai: int = 0
    bi: int = 0
    ue4m3: bool = False
    paired_sample: bool = False
    half_output: bool = False

    @property
    def kernel(self):
        return self.stem + ("_d16" if self.half_output else "")

    @property
    def dtype(self):
        if self.half_output:
            return np.float16
        return np.int32 if self.stem == "int8" else np.float32

    @property
    def dtype_bits(self):
        return {np.float16: 0, np.float32: 1, np.int32: 2}[self.dtype] << 4

    def amplify(self, a):
        # Ensure the first FP16 result already needs rounding. Every
        # input and integer product remains exact in FP16 and FP32,
        # respectively. FP8/FP6 cases isolate the byte layouts.
        if self.half_output and self.af == "f16":
            a[:, ::4] *= 257

    @property
    def suffix(self):
        name = f"_{self.af}_{self.bf}"
        if self.transpose_a:
            name += "_ta"
        if self.transpose_b:
            name += "_tb"
        if self.stem == "nv4":
            name += "_ue4m3" if self.ue4m3 else "_ue8m0"
        return name


HALF_OUTPUT = (
    Kind("half", "f16", "f16", half_output=True, paired_sample=True),
    Kind("fp8", "e4m3", "e5m2", half_output=True),
    Kind("fp8", "e2m3", "e3m2", half_output=True, paired_sample=True),
)

CASES = (
    *HALF_OUTPUT,
    Kind("half", "f16", "f16"),
    Kind("half", "bf16", "bf16"),
    Kind("tf32", "tf32", "tf32"),
    Kind("int8", "u8", "s8"),
    Kind("fp8", "e4m3", "e5m2"),
    Kind("fp8", "e2m3", "e4m3"),
    Kind("fp8", "e2m1", "e3m2"),
    Kind("mx8", "e4m3", "e5m2", ai=2, bi=1),
    Kind("mx8", "e2m1", "e3m2", ai=2, bi=1),
    Kind("mx4", "fp4", "fp4", ai=2),
    Kind("nv4", "fp4", "fp4", ue4m3=True, paired_sample=True),
    Kind("half", "f16", "f16", transpose_a=True, negate_a=True),
    Kind("half", "bf16", "bf16", transpose_b=True, negate_b=True),
    Kind("tf32", "tf32", "tf32", transpose_a=True, transpose_b=True, negate_a=True, paired_sample=True),
    Kind("int8", "s8", "s8", transpose_a=True, transpose_b=True),
    Kind("fp8", "e5m2", "e4m3", transpose_a=True, negate_a=True),
    Kind("fp8", "e3m2", "e2m3", transpose_b=True, negate_b=True),
    Kind("fp8", "e2m3", "e2m1", transpose_a=True, transpose_b=True, paired_sample=True),
    Kind("mx8", "e5m2", "e4m3", transpose_b=True, ai=3, bi=0, paired_sample=True),
    Kind("mx8", "e3m2", "e2m1", transpose_a=True, negate_a=True, ai=1, bi=2),
    Kind("mx8", "e2m3", "e3m2", transpose_a=True, transpose_b=True, ai=0, bi=3),
    Kind("nv4", "fp4", "fp4", negate_b=True),
)


def split_tile(values, ty, transpose, ctas):
    return np.stack([packed_operand(tile, ty, transpose) for tile in np.split(values, ctas)])


def partial_rows(values, ctas, fill=0):
    # Layout F uses the upper 16 rows in these M64 tests. Layout C
    # uses the lower 16 in both CTAs of the sparse M128 tests.
    out = np.full((ctas, 4, 32, values.shape[1]), fill, values.dtype)
    start = 16 if ctas == 1 else 0
    out[:, :, start:start + 16] = values.reshape(ctas, 4, 16, -1)
    return out


def kinds(ctas=1, rows=128, *, all_pairs=False):
    m = rows * ctas
    for case in CASES:
        if ctas == 2 and not (case.paired_sample or all_pairs):
            continue
        stem, af, bf = case.stem, case.af, case.bf
        groups = {"mx8": 1, "mx4": 2, "nv4": 4}.get(stem, 0)
        for sparse in (False, True):
            # Scaled sparse 2CTA requires M=256. Scaled 1CTA requires
            # M=128, whether sparse or dense (PTX MMA shape table).
            partial = rows == 64 and (ctas == 1 or sparse)
            if groups and partial:
                continue
            symbol = case.kernel + "_tile" + ("_sp" if sparse else "")
            if ctas == 2:
                symbol += f"_pair{m}"
            elif rows == 64:
                symbol += "_m64"
            rng = np.random.default_rng(630)
            k = 64 if af == "fp4" else 256 // BITS[af]
            a = rng.integers(0 if af == "u8" else -3, 4, (m, k), np.int32)
            b = rng.integers(-3, 4, (64, k * (1 + sparse)), np.int32)
            case.amplify(a)
            raw_a = split_tile(a, af, case.transpose_a, ctas)
            raw_b = split_tile(b, bf, case.transpose_b, ctas)
            desc = ((m // 16) << 24) | (8 << 17) | (TYPE[af] << 7) | (TYPE[bf] << 10)
            desc |= (case.negate_a << 13) | (case.negate_b << 14)
            desc |= (case.transpose_a << 15) | (case.transpose_b << 16)
            meta = np.zeros((m, 2), np.uint32)
            if sparse:
                selector = int(k <= 16 and m != 64)
                desc |= 4 | selector
                a, codes = sparse_matrix(a, af, rng)
                a = a.reshape(m, k * 2)
                meta = metadata(codes, selector)
                if partial:
                    meta = partial_rows(meta, ctas)

            sa = sb = np.zeros((32, 4), np.uint32)
            if groups:
                ai, bi, ue4m3 = case.ai, case.bi, case.ue4m3
                desc |= (ai << 29) | (bi << 4) | (int(not ue4m3) << 23)
                a, sa = scaled(a, groups, ai, ue4m3, rng, ctas)
                # B data is sharded, but every output CTA needs both B
                # scale halves. M128 pairs split N between physical rows
                # 0..63 and 64..127. M256 pairs use full-width vectors.
                halves = 2 if rows == 64 else 1
                b, sb = scaled(b, groups, bi, ue4m3, rng, halves)
                if ctas == 2:
                    sa = sa[:, None].repeat(4, axis=1)
                    sb = sb.repeat(4 // halves, axis=0)[None].repeat(ctas, axis=0)
            else:
                desc |= case.dtype_bits

            if case.negate_a:
                a = -a
            if case.negate_b:
                b = -b
            ref = (a @ b.T).astype(case.dtype)
            if partial:
                # The kernel skips the inactive lanes. Their full
                # output rows must retain the original sentinel bytes.
                ref = partial_rows(ref.view(np.uint8), ctas, 0x6d)
            elif rows == 64:
                # CTA rank partitions M. Within each CTA the low
                # and high 64 physical rows hold opposite N halves.
                ref = ref.reshape(2, 64, 2, 32).transpose(0, 2, 1, 3)
            yield symbol, case.suffix, ref, (raw_a, raw_b, meta, sa, sb, desc)


def sparse_weight_stationary(all_ws=False):
    """PTX tcgen05.mma.ws.sp on the two sparse N and three M shapes."""
    types = (Kind("half", "f16", "f16"), Kind("half", "bf16", "bf16"),
             Kind("tf32", "tf32", "tf32"), Kind("int8", "u8", "s8"),
             Kind("fp8", "e4m3", "e5m2"), Kind("fp8", "e2m3", "e3m2"),
             Kind("fp8", "e2m1", "e4m3"), *HALF_OUTPUT)
    for i, case in enumerate(types):
        for tmem in (False, True):
            shapes = product((32, 64, 128), (64, 128)) if all_ws else [
                ((32, 64, 128)[i % 3], 128 if tmem else 64)]
            for m, n in shapes:
                yield _ws_case(case, m, n, tmem)


def _ws_case(case, m, n, tmem):
    af, bf = case.af, case.bf
    rng = np.random.default_rng(739)
    k = 256 // BITS[af]
    a = rng.integers(0 if af == "u8" else -3, 4, (m, k), np.int32)
    b = rng.integers(-3, 4, (n, 2 * k), np.int32)
    case.amplify(a)
    selector = int(k <= 16 and n == 128)
    desc = ((m // 16) << 24) | ((n // 8) << 17)
    desc |= (TYPE[af] << 7) | (TYPE[bf] << 10) | 4 | selector
    desc |= case.dtype_bits
    raw_b = packed_tile(b, bf)
    parts = 128 // m
    width = n // parts
    if tmem:
        dtype = {8: np.uint8, 16: np.uint16, 32: np.uint32}[BITS[af]]
        raw_a = np.tile(encode(a, af).astype(dtype).view(np.uint32), (parts, 1))
    else:
        raw_a = packed_tile(a, af)
    # Reuse each set of 16 metadata rows for M<128. PTX
    # does not distinguish every WS partition in its
    # sparse metadata figures, so test only a common E.
    pieces = np.split(a, m // 16 if m < 128 else 1)
    dense, codes = zip(*(sparse_matrix(p, af, np.random.default_rng(234))
                         for p in pieces))
    meta = np.tile(metadata(np.vstack(codes), selector), (parts, 1))
    ref = np.vstack(dense).reshape(m, 2 * k) @ b.T
    # The first product uses all columns. The accumulated
    # second product enables two of each four columns in
    # each partition, shifting the initial position by one.
    col = np.arange(n)
    enabled = (col - col // width) % 4 < 2
    if case.half_output:
        # Round to FP16 on the first write. Subtract the same
        # unrounded integer dot to expose the residual.
        first = ref.astype(np.float16).astype(np.int32)
        ref = (first - ref * enabled).astype(np.float16)
        if af == "f16":
            assert np.count_nonzero(ref[:, enabled]) > 0
    else:
        ref = (ref * (1 + enabled)).astype(case.dtype)
    # read_tile<8> writes chunks in [chunk,row,column] order.
    group = 16 if case.half_output else 8
    ref = ref.reshape(m, parts, width // group, group).transpose(2, 1, 0, 3)
    name = case.kernel + ("_ws_sp_ts" if tmem else "_ws_sp_ss")
    suffix = f"_{af}_{bf}_m{m}n{n}"
    return name, suffix, ref, (raw_a, raw_b, meta, desc)


def _copy_views(tile, bits):
    # [..., 128 physical rows, four words per row]. For narrow formats,
    # unpack each independent 128-bit chunk, ignoring its trailing
    # padding. PTX Figure 198 places E2M1 in bits 5:2 of the byte.
    if bits < 8:
        raw = np.unpackbits(tile.view(np.uint8), axis=-1, bitorder="little")
        fields = raw[..., :16 * bits].reshape(*tile.shape[:-1], 16, bits)
        values = (fields << np.arange(bits)).sum(axis=-1)
        tile = (values << (6 - bits)).astype(np.uint8).view(np.uint32)

    rows = tile[0]
    # A 128x256b copy spans the low and high 128-bit chunks, separated
    # by 128 rows in shared memory. Shift all four partitions and
    # replace their final rows with a single 4x256b copy.
    wide = np.concatenate(list(tile), axis=1)
    shifted = np.roll(wide, -1, axis=0)
    shifted[31::32] = wide[:4]
    return np.concatenate((rows, np.tile(rows[:64], (2, 1)),
                           rows[np.repeat([0, 32], 64) + np.arange(128) % 32],
                           np.tile(rows[:32], (4, 1)), shifted), axis=1)


def views(ctas=1):
    rng = np.random.default_rng(1791)
    packed = rng.integers(0, 1 << 32, (ctas, 2, 128, 4), np.uint32)
    expected = np.stack([np.concatenate([_copy_views(tile, bits) for bits in (8, 6, 4)], axis=1)
                         for tile in packed])
    yield "copy_views_pair" if ctas == 2 else "copy_views", "", expected, (packed,)
    if ctas == 2:
        return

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

"""Replay SM90 sparse metadata probes and FP16/INT8 2:4 compression chains on CPU."""
from collections import Counter
from itertools import permutations, product
from pathlib import Path
import random
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests import register_permute as rp  # noqa: E402
from tools import decode_genmetadata as gm, decode_spmetadata as sp  # noqa: E402

CAPTURE = ROOT / "notes/sm90/data/sparse_metadata/controls.json.xz"
H800_REPEATS = {
    "h100/genmetadata/fields": ("operators/genmetadata", "gm2"),
    "h100/spmetadata/fields": ("operators/spmetadata", "sp2"),
}
CHAIN_REGS = (*range(8, 19), *range(28, 32))


def half2(a, b):
    return int.from_bytes(struct.pack("<ee", a, b), "little")


def fp16_warp(warp):
    """Independent, exact integer oracle for one m16n8k32 FP16 x FP16 -> FP32 tile."""
    # A repeats every 8 rows and 16 columns. B repeats every 8 rows.
    # Warp 0 covers all 24 permutations, warp 1 includes sign and magnitude ties.
    groups = list(permutations((1, -4, -2, 3))) + list(permutations((-7, 2, 5, -1)))[:8]
    if warp:
        groups = list(product((-2, 2), repeat=4)) + list(product((-3, 1), repeat=4))
    b = [[(k * 3 + j * 2 + k * j) % 5 - 2 if warp else int(k == j)
          for j in range(8)] for k in range(8)]
    dense = [[0] * 16 for _ in range(8)]
    rows, intermediate = [], []
    for lane, x in enumerate(groups):
        r, chunk = divmod(lane, 4)
        rows.append((half2(*x[:2]), half2(*x[2:]), half2(b[2 * chunk][r], b[2 * chunk + 1][r]),
                     0x10001 << (4 * chunk)))
        i, j = sorted(range(4), key=lambda k: abs(x[k]))[-2:]
        lo, hi = sorted((i, j))
        for k in (lo, hi):
            dense[r][4 * chunk + k] = x[k]
        nibble, values = lo | hi << 2, half2(x[lo], x[hi])
        intermediate.append((nibble, values, i | j << 8, half2(x[i], x[j]), nibble, values))

    result = []
    for lane in range(32):
        r, chunk = divmod(lane, 4)
        metadata = sum(intermediate[p][0] * rows[p][3] for p in range(4 * r, 4 * r + 4))
        # Rd contains two columns each of row r and its repeated row r+8.
        acc = [sum(dense[r][k % 16] * b[k % 8][col] for k in range(32))
               for col in (2 * chunk, 2 * chunk + 1)]
        words = struct.unpack("<4I", struct.pack("<4f", *(acc * 2)))
        result.append((*rows[lane], *intermediate[lane], metadata, *words))
    return rows, result


def pack_bytes(values):
    return int.from_bytes(bytes(v & 255 for v in values), "little")


def int8_warp(warp):
    """Two warps cover all 8x8 ordered index pairs, including collisions."""
    b = [[(k + 2) * (j + 1) % 7 - 3 for j in range(8)] for k in range(16)]
    dense = [[0] * 32 for _ in range(8)]
    rows, intermediate = [], []
    for lane in range(32):
        r, chunk = divmod(lane, 4)
        i, j = divmod(32 * warp + lane, 8)
        a, second = 2 + r, -3 - chunk
        rows.append((pack_bytes([a, second, 51, 52]), i | j << 8,
                     pack_bytes(b[k][r] for k in range(4 * chunk, 4 * chunk + 4)),
                     1 << (8 * chunk)))
        x = [0] * 8
        x[j] = second
        x[i] = a  # the first source wins a duplicate
        dense[r][8 * chunk:8 * chunk + 8] = x
        metadata, canonical, packed = 0, 0, []
        for start in (0, 4):
            code = sp.nibble([pos % 4 for pos in (i, j) if pos // 4 == start // 4])
            metadata |= code << start
            packed.extend([x[start + (code & 3)], x[start + (code >> 2)]])
            # GENMETADATA also ranks the zeros. Its padding need not match SPMETADATA.
            group = x[start:start + 4]
            rank = sorted(range(4), key=lambda k: (abs(group[k]), group[k]))
            lo, hi = sorted(rank[-2:])
            canonical |= (lo | hi << 2) << start
        values = pack_bytes(packed)
        intermediate.append((metadata, values, pack_bytes(x[:4]), pack_bytes(x[4:]),
                             values, canonical))

    result = []
    for lane in range(32):
        r, chunk = divmod(lane, 4)
        metadata = sum(intermediate[p][0] * rows[p][3] for p in range(4 * r, 4 * r + 4))
        acc = [sum(dense[r][k % 32] * b[k % 16][col] for k in range(64)) & 0xffffffff
               for col in (2 * chunk, 2 * chunk + 1)]
        result.append((*rows[lane], *intermediate[lane], metadata, *acc, *acc))
    return rows, result


def prepare_fp16(path):
    """Compare canonical U2 with rank-sorted U8, then consume the latter via HMMA.SP."""
    ops = [
        "GENMETADATA.MAXABS.F16.U2.1G R12, R8, R9, RZ, 0x0, 0x0",
        "GATHER.16.U2.1G R13, R8, R9, R12, 0x0, 0x0, 0x0",
        "GENMETADATA.MAXABS.F16.U8.1G.SORTIDX R14, R8, R9, RZ, 0x0, 0x0",
        "GATHER.16.U8.1G R15, R8, R9, R14, 0x0, 0x0, 0x0",
        "SPMETADATA.THREAD.U16.U8_H0 R16, R14, RZ, 0x0, 0x3, 0x0",
        "SCATTER.THREAD.U16.U8_H0.SP R17, R15, R14, RZ, 0x0, 0x3",
        "IMAD R18, R16, R11, RZ",
    ]
    mma = ("HMMA.SP.16832.F32 {R28,R29,R30,R31}, {R20,R21,R22,R23}, "
           "{R24,R25,R26,R27}, RZ, R18, 0x0")
    return prepare_mma(path, fp16_warp, ops, 17, mma)


def prepare_int8(path):
    """Compare sparse scatter with dense scatter followed by gather, then run IMMA.SP."""
    ops = [
        "SPMETADATA.THREAD.U8.U8 R12, R9, RZ, 0x0, 0x3, 0x0",
        "SCATTER.THREAD.U8.U8.SP R13, R8, R9, RZ, 0x0, 0x3",
        "SCATTER.THREAD.U8.U8 R14, R8, R9, RZ, 0x0, 0x3",
        "SCATTER.THREAD.U8.U8 R15, R8, R9, RZ, 0x1, 0x3",
        "GATHER.8.U2.2G R16, R14, R15, R12, 0x0, 0x0, 0x0",
        "GENMETADATA.MAXABS.S8.U2.2G R17, R14, R15, RZ, 0x0, 0x0",
        "IMAD R18, R12, R11, RZ",
    ]
    mma = ("IMMA.SP.16864.S8.S8 {R28,R29,R30,R31}, {R20,R21,R22,R23}.ROW, "
           "{R24,R25,R26,R27}.COL, RZ, R18, 0x0")
    return prepare_mma(path, int8_warp, ops, 13, mma)


def prepare_mma(path, reference, ops, data_reg, mma):
    rows, result = [], []
    for warp in range(2):
        inputs, expected = reference(warp)
        rows.extend(inputs)
        result.extend(expected)
    threads = len(rows)
    # R28..R31 is a four-word accumulator. Leave the allocation's top pair free.
    lines = rp.prologue(registers=40)
    lines += [op + ";[7:7:{}:13:1]" for op in ops]
    # The four lanes contribute disjoint fields of the metadata word.
    for delta in (1, 2):
        lines += [f"SHFL.BFLY PT, R19, R18, {delta:#x}, 0x1f;[0:7:{{}}:8:1]",
                  "IADD3 R18, R18, R19, RZ;[7:7:{0}:13:1]"]
    for dst in range(20, 28):
        lines.append(f"MOV R{dst}, R{data_reg if dst < 24 else 10};[7:7:{{}}:13:1]")
    lines.append(mma + ";[7:7:{}:15:1]")
    lines += ["NOP;[7:7:{}:8:1]"] * 24
    for plane, reg in enumerate(CHAIN_REGS):
        lines += rp.store_plane(reg, threads, plane)
    output = b"".join(struct.pack(f"<{threads}I", *values) for values in zip(*result))
    return rp.save_probe(path, rows, lines, output)


def h100_samples(root, *, shared_only=False):
    chains = {"h100/chain/fp16": prepare_fp16, "h100/chain/int8": prepare_int8}
    return rp.rebuild_samples(root, CAPTURE, H800_REPEATS, shared_only, custom=chains)


def check_field_space(cli):
    """21 variable bits per instruction. Reserved encodings only reach the CPU decoder."""
    counts = Counter()
    for sel in range(8):
        lo = 0x00000009000c720e | sel << 61
        data = b"".join(rp.WORD.pack(lo, 0x000fda000000000a | raw << 8)
                        for raw in range(1 << 18))
        counts.update(rp.decoder_counts(cli, data))
    for fmt in range(8):
        lo = 0x00000009080c7242 | fmt << 60
        data = b"".join(rp.WORD.pack(lo | control << 53, 0x000fda000000000a | fn_sort_idx << 8 |
                                     md << 14 | vec << 20)
                        for control, fn_sort_idx, md, vec in
                        product(range(8), range(32), range(16), range(64)))
        counts.update(rp.decoder_counts(cli, data))
    if counts != {"GENMETADATA": 30992, "SPMETADATA": 10792, "illegal": 4152520}:
        raise AssertionError(f"unexpected SM90 decoder counts {counts}")
    print(f"SM90 decoder: {sum(counts.values())} encodings, {dict(counts)}")


def all_genmetadata():
    for fmt, idx, n, seq, vec, md in product(gm.FMT, gm.IDXSIZE, gm.NUM,
                                            range(2), range(64), range(16)):
        try:
            gm.validate(0, fmt, idx, n, seq, 0, vec, md)
        except ValueError:
            continue
        for fn, sortidx in product(gm.FUNC, range(2)):
            yield gm.encode(fn, fmt, idx, n, seq, sortidx, *rp.REGS, vec, md)


def all_spmetadata():
    for mode, el, idx, vec, mask in product(sp.MODE, sp.ELSIZE, sp.IDXSIZE,
                                            range(128), range(16)):
        try:
            sp.validate(mode, el, idx, vec, mask, 0)
        except ValueError:
            continue
        for dest in range(4 << el):
            yield sp.encode(mode, el, idx, 12, 9, 10, vec, mask, dest)


def sweep(root):
    rng = random.Random(90242)
    # Cover every index value for every SPMETADATA mask and selector.
    indices = [(0, i * 0x01010101, rng.getrandbits(32), rng.getrandbits(32)) for i in range(256)]
    values = [tuple(rng.getrandbits(32) for _ in range(4)) for _ in range(32)]
    for gen, rows, size, count in [(all_genmetadata, values, 960, 30992),
                                   (all_spmetadata, indices, 480, 10792)]:
        words = list(gen())
        if len(words) != count or len(set(words)) != count:
            raise AssertionError(f"incomplete field sweep for {gen.__name__}")
        for start in range(0, count, size):
            path = root / f"{gen.__name__}-{start}"
            yield path, rp.prepare(path, words[start:start + size], rows)


def nibbles(root):
    """Every possible quartet of four-bit values in all eight ranking modes."""
    words = [gm.encode(fn, fmt, 0, 2, 0, sortidx, *rp.REGS, 0, 0)
             for fmt, fn, sortidx in product((4, 5), gm.FUNC, range(2))]
    for start in range(0, 65536, 4096):
        rows = [(i | (i + 1) << 16, i + 2 | (i + 3) << 16, 0xabcd1234, 0)
                for i in range(start, start + 4096, 4)]
        path = root / f"nibbles-{start}"
        yield path, rp.prepare(path, words, rows)


if __name__ == "__main__":
    rp.run_tests(__doc__, (h100_samples, 10), check_field_space, [(sweep, 56), (nibbles, 16)])

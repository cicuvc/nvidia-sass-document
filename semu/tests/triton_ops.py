"""Small non-matrix Triton workloads, compiled offline for three ISAs.

The reference compares every byte, including input buffers and guards. Signed
division uses truncation towards zero, which differs from Python // for negative
numbers. The floating-point cases use exactly representable intermediates.
"""

import numpy as np
import triton
import triton.language as tl


@triton.jit
def _scan(src, dst, n, BLOCK: tl.constexpr, REVERSE: tl.constexpr):
    i = tl.program_id(0) * n + tl.arange(0, BLOCK)
    keep = tl.arange(0, BLOCK) < n
    x = tl.load(src + i, keep, 0)
    tl.store(dst + i, tl.cumsum(x, 0, reverse=REVERSE), keep)


@triton.jit
def _sort(src, dst, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    tl.store(dst + i, tl.sort(tl.load(src + i), descending=True))


@triton.jit
def _argmax(src, dst, n, BLOCK: tl.constexpr):
    row = tl.program_id(0)
    i = tl.arange(0, BLOCK)
    x = tl.load(src + row * n + i, i < n, -float('inf'))
    tl.store(dst + row, tl.argmax(x, axis=0, tie_break_left=True))


@triton.jit
def _gather(src, indices, dst, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    val = tl.load(src + i)
    sel = tl.load(indices + i)
    tl.store(dst + i, tl.gather(val, sel, axis=0))


@triton.jit
def _histogram(src, dst, BLOCK: tl.constexpr, BINS: tl.constexpr):
    i = tl.program_id(0)
    x = tl.load(src + i * BLOCK + tl.arange(0, BLOCK))
    counts = tl.histogram(x, BINS)
    tl.store(dst + i * BINS + tl.arange(0, BINS), counts)


@triton.jit
def _divrem(x, y, quot, rem, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    a, b = tl.load(x + i), tl.load(y + i)
    tl.store(quot + i, a // b)
    tl.store(rem + i, a % b)


@triton.jit
def _loop(src, dst, n, BLOCK: tl.constexpr):
    row = tl.program_id(0)
    i = tl.arange(0, BLOCK)
    acc = tl.full((BLOCK,), 0, tl.int32)
    for k in range(row, n, 3):
        value = tl.load(src + k * BLOCK + i)
        if k % 2 == 0:
            acc = acc * 2 + value
        else:
            acc = acc - value
    tl.store(dst + row * BLOCK + i, acc)


@triton.jit
def _atomic_compare(src, old, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    cmp = tl.full((BLOCK,), 7, tl.int32)
    observed = tl.atomic_cas(src + i, cmp, i, sem="acq_rel", scope="gpu")
    tl.store(old + i, observed)


@triton.jit
def _scatter(src, indices, dst, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    j = tl.load(indices + i)
    tl.store(dst + j, tl.load(src + i))


@triton.jit
def _bfloat(src, dst, n, BLOCK: tl.constexpr):
    i = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    x = tl.load(src + i, i < n, 0.0)
    y = x.to(tl.bfloat16, fp_downcast_rounding="rtne")
    tl.store(dst + i, y.to(tl.float32), i < n)


def output(ref):
    return np.full_like(ref, 45), np.ascontiguousarray(ref)


def trunc_divrem(x, y):
    # Python integers avoid floating-point loss and signed abs(INT_MIN).
    q = np.array([int(a) // int(b) + int((int(a) ^ int(b)) < 0 and int(a) % int(b) != 0)
                  for a, b in zip(x, y)], dtype=x.dtype)
    return q, x - q * y


def workloads():
    rng = np.random.default_rng(93)
    pair = ("*i32", "*i32")
    tile = rng.integers(-512, 512, (3, 193), np.int32)
    for reverse in (False, True):
        values = tile[:, ::-1] if reverse else tile
        sums = values.cumsum(axis=1, dtype=np.int32)
        ref = sums[:, ::-1] if reverse else sums
        yield ("scan_reverse" if reverse else "scan", _scan, (*pair, "i32"),
               (tile, output(ref), tile.shape[1]),
               dict(BLOCK=256, REVERSE=reverse), (3,), 4, False)

    scores = tile.astype(np.float32)
    scores[:, [9, 129]] = 1024  # the winning index crosses a warp boundary
    yield ("argmax", _argmax, ("*fp32", "*i32", "i32"),
           (scores, output(np.argmax(scores, axis=1).astype(np.int32)), scores.shape[1]),
           dict(BLOCK=256), (3,), 4, False)

    values = rng.integers(-128, 128, (2, 128), np.int32)
    yield ("sort", _sort, pair, (values, output(np.sort(values)[:, ::-1])),
           dict(BLOCK=128), (2,), 4, True)
    sel = rng.integers(0, 128, values.shape, np.int32)
    yield ("gather", _gather, (*pair, "*i32"),
           (values, sel, output(np.take_along_axis(values, sel, axis=1))),
           dict(BLOCK=128), (2,), 4, True)
    perm = rng.permutation(values.size).astype(np.int32)
    target = np.empty(values.size, np.int32)
    target[perm] = values.ravel()
    yield ("scatter", _scatter, (*pair, "*i32"), (values, perm, output(target)),
           dict(BLOCK=128), (2,), 4, True)

    bins = rng.integers(0, 32, (2, 512), np.int32)
    counts = np.stack([np.bincount(row, minlength=32) for row in bins]).astype(np.int32)
    yield ("histogram", _histogram, pair, (bins, output(counts)),
           dict(BLOCK=512, BINS=32), (2,), 4, True)

    for ty, dt in (("i32", np.int32), ("u32", np.uint32), ("i64", np.int64), ("u64", np.uint64)):
        info = np.iinfo(dt)
        x = rng.integers(info.min, info.max, size=128, dtype=dt)
        y = rng.integers(1, 60000, size=128, dtype=dt)
        if info.min < 0:
            y[::2] *= -1
        x[:4] = info.min, info.max, 0, 42
        y[:4] = 3, 1, 7, 43
        q, r = trunc_divrem(x, y)
        yield ("divide_" + ty, _divrem, ("*" + ty,) * 4, (x, y, output(q), output(r)),
               dict(BLOCK=128), (1,), 4, True)

    values = rng.integers(-32, 32, (17, 128), np.int32)
    acc = np.zeros((3, 128), np.int32)
    for i, row in enumerate(values):
        j = i % 3
        acc[j] = acc[j] - row if i % 2 else acc[j] * 2 + row
    yield ("runtime_loop", _loop, (*pair, "i32"), (values, output(acc), len(values)),
           dict(BLOCK=128), (3,), 4, True)
    initial = rng.integers(5, 9, 256, np.int32)
    ref = np.where(initial == 7, np.arange(initial.size, dtype=np.int32), initial)
    yield ("compare_exchange", _atomic_compare, pair, ((initial, ref), output(initial)),
           dict(BLOCK=128), (2,), 4, True)

    bits = rng.standard_normal(509, dtype=np.float32).view(np.uint32)
    bits[:6] = 0x3f808000, 0x3f818000, 0xbf807fff, 0xbf808001, 0, 0x80000000
    rounded = (bits + 0x7fff + ((bits >> 16) & 1)) & 0xffff0000
    yield ("round_bf16", _bfloat, ("*fp32", "*fp32", "i32"),
           (bits.view(np.float32), output(rounded.view(np.float32)), bits.size),
           dict(BLOCK=256), (2,), 4, True)

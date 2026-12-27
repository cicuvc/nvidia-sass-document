"""Batched E5M2 x E5M2 with E8M0 scales, using 2-D dot_scaled tiles.

This exercises the batch sizes and tiling of Triton 3.7.1 test_batched_mxfp
on SM120. The 3-D variant fails layout conversion before producing PTX.
Run through semu.tools.pytest_offline. CTest selects just the small case.
"""

import pytest
import torch
import triton
import triton.language as tl


@triton.jit
def _batched(a, b, sa, sb, c, m, n, k,
             BM: tl.constexpr, BN: tl.constexpr, BK: tl.constexpr,
             GROUP: tl.constexpr, STAGES: tl.constexpr):
    tile = tl.program_id(0)
    rows = tile % (m // BM) * BM + tl.arange(0, BM)
    cols = tile // (m // BM) * BN + tl.arange(0, BN)
    for offset in tl.range(0, GROUP, loop_unroll_factor=1):
        batch = tl.program_id(1) * GROUP + offset
        x = batch * m + rows
        y = batch * n + cols
        acc = tl.zeros((BM, BN), dtype=tl.float32)
        for block in tl.range(0, k // BK, num_stages=STAGES):
            depth = block * BK + tl.arange(0, BK)
            scale = block * (BK // 32) + tl.arange(0, BK // 32)
            left = tl.load(a + x[:, None] * k + depth[None, :])
            right = tl.load(b + (batch * k + depth[:, None]) * n + cols[None, :])
            sx = tl.load(sa + x[:, None] * (k // 32) + scale[None, :])
            sy = tl.load(sb + y[:, None] * (k // 32) + scale[None, :])
            acc = tl.dot_scaled(left, sx, "e5m2", right, sy, "e5m2", acc)
        tl.store(c + x[:, None] * n + cols[None, :], acc)


def _check(shape, tile, batches, group, stages, warps, exact=False):
    target = triton.runtime.driver.active.get_current_target()
    if target.arch not in (100, 120):
        pytest.skip("SM100 or SM120 required")
    m, n, k = shape
    bm, bn, bk = tile
    assert not any((m % bm, n % bn, k % bk, bk % 32, batches % group))
    generator = torch.Generator().manual_seed(42)

    def inputs(low, high, rows, cols):
        return torch.randint(low, high, (batches, rows, cols), dtype=torch.uint8,
                             generator=generator)

    # In the small control all products and partial sums are exactly
    # representable in FP32. The larger cases use upstream's wider scale range.
    values = (52, 65) if exact else (20, 40)
    scales = (126, 129) if exact else (64, 130)
    a = inputs(*values, m, k).view(torch.float8_e5m2)
    b = inputs(*values, k, n).view(torch.float8_e5m2)
    sa = inputs(*scales, m, k // 32)
    sb = inputs(*scales, n, k // 32)
    c = torch.full((batches, m, n), float("nan"))
    grid = (m // bm * (n // bn), batches // group)
    compiled = _batched[grid](a, b, sa, sb, c, m, n, k, bm, bn, bk, group, stages,
                              num_warps=warps)
    if target.arch == 120:
        assert "mma.sync.aligned.m16n8k32.row.col.kind::mxf8f6f4.block_scale.scale_vec::1X" in compiled.asm["ptx"]

    def expand(s):
        return (s.int() << 23).view(torch.float32).repeat_interleave(32, dim=2)

    expected = torch.bmm(a.float() * expand(sa), b.float() * expand(sb).transpose(1, 2))
    if exact:
        torch.testing.assert_close(c, expected, rtol=0, atol=0)
    else:
        torch.testing.assert_close(c, expected, rtol=0, atol=0.02)
        # An absolute tolerance alone can accept zeros for small results.
        torch.testing.assert_close(c, expected, rtol=2e-4, atol=2e-11)


def test_small_batched_mxfp():
    _check((64, 64, 256), (64, 64, 128), 4, 2, 1, 4, exact=True)


@pytest.mark.parametrize("batches,group", [(1, 1), (16, 1), (16, 4)])
@pytest.mark.parametrize("tile", [(128, 128, 64), (128, 64, 128), (64, 64, 128)])
@pytest.mark.parametrize("stages", [1, 3])
@pytest.mark.parametrize("warps", [4, 8])
def test_batched_mxfp_2d(batches, group, tile, stages, warps):
    _check((1024, 512, 2048), tile, batches, group, stages, warps)

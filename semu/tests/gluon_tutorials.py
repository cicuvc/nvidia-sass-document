"""Opt-in SM100 Gluon matrix workloads from Triton 3.7.1, run entirely on CPU.

Set TRITON_SRC to the source tree and use -p semu.tools.pytest_offline
--semu-target=sm100 --semu-map-cuda. See semu/docs/MATRIX.md.
"""

from importlib import import_module
from itertools import product
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def tutorial(pytestconfig):
    if (pytestconfig.getoption("semu_target", default=None) != "sm100"
            or not pytestconfig.getoption("semu_map_cuda", default=False)):
        raise pytest.UsageError("use pytest_offline with --semu-target=sm100 --semu-map-cuda")
    import triton

    if triton.__version__ != "3.7.1":
        raise pytest.UsageError("these tests use the Gluon API of Triton 3.7.1")
    root = Path(os.environ.get("TRITON_SRC", "")) / "python/tutorials/gluon"
    if not (root / "11-tcgen05-mma-scaled.py").is_file():
        raise pytest.UsageError("set TRITON_SRC to a Triton 3.7.1 source tree")

    def load(name):
        module = import_module(name)
        assert Path(module.__file__).resolve().parent == root.resolve()
        return module

    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(root.resolve()))
        yield load


def _scaled_shapes():
    # Same block shapes as tutorial 11. The first two methods check their
    # format restrictions themselves and skip illegal tile/precision pairs.
    for name in ("simple_mma_scaled", "mma_scaled_contig", "mma_scaled_packed_block",
                 "mma_scaled_tcgen05_copy"):
        compact = name in ("simple_mma_scaled", "mma_scaled_contig")
        for bn, bk in product((32, 64, 128, 256) if compact else (128, 256),
                              (32, 64, 128, 256, 512) if compact else (128, 256, 512)):
            yield name, 128, max(128, bn), 512, bn, bk


@pytest.mark.parametrize("method,m,n,k,bn,bk", _scaled_shapes())
@pytest.mark.parametrize("a,b", [*product(("mxfp8", "mxfp4"), repeat=2), ("nvfp4", "nvfp4")])
def test_scaled(tutorial, method, m, n, k, bn, bk, a, b):
    module = tutorial("11-tcgen05-mma-scaled")
    getattr(module, "test_" + method)(m, n, k, a, b, bn, bk)


@pytest.mark.parametrize("m,n,k,bn", [(256, 384, 768, bn) for bn in (64, 128)])
def test_copy_accumulator(tutorial, m, n, k, bn):
    import torch

    tutorial("10-tcgen05-copy").test_matmul_accumulate(m, n, k, 128, bn, 64, 3, torch.float16)


@pytest.mark.parametrize("m,n,k,bn,bk,stages",
                         [(256, 384, 768, bn, bk, s)
                          for bn in (64, 128) for bk, s in ((64, 3), (128, 2))])
def test_fused_gather_scatter(tutorial, pytestconfig, m, n, k, bn, bk, stages):
    import torch

    kernel = tutorial("09-tma-gather-scatter").matmul_fused_gather_scatter
    torch.manual_seed(0)
    gather = torch.randperm(m).int()
    scatter = torch.randperm(m).int()
    if pytestconfig.getoption("semu_execution") == "fast":
        # Products and all intermediate sums fit exactly in FP32. Leave the
        # order of operations free and check both permutations byte for byte.
        x = torch.randint(-7, 8, (m, k)).bfloat16()
        w = torch.randint(-7, 8, (k, n)).bfloat16()
        expected = x[gather].float() @ w.float()
    else:
        from semu.tests.matrix_precision import reference

        x = torch.randn(m, k, dtype=torch.bfloat16)
        w = torch.randn(k, n, dtype=torch.bfloat16)
        # UTCHMMA accumulates groups of 16 products before BF16 writeback.
        # Bound NumPy temporary storage even for many resident rows.
        a, b = x[gather].float(), w.T.float().numpy()
        expected = torch.cat([torch.from_numpy(reference(rows.numpy(), b, 16))
                              for rows in a.split(32)])

    out = kernel(x, gather, w, scatter, 128, bn, bk, num_buffers=stages)
    torch.testing.assert_close(out[scatter], expected.bfloat16(), atol=0, rtol=0)

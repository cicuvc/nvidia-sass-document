"""Small reference workload for the portval native/replacement pytest runner."""
import pytest

torch = pytest.importorskip("torch")
triton = pytest.importorskip("triton")
import triton.language as tl


@triton.jit
def _masked_add(a, b, out, n, BLOCK: tl.constexpr):
    idx = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    valid = idx < n
    x = tl.load(a + idx, valid, other=0)
    y = tl.load(b + idx, valid, other=0)
    tl.store(out + idx, x + y, valid)


@pytest.mark.parametrize("n", [256, 509])
def test_masked_add(n):
    if not torch.cuda.is_available():
        pytest.skip("requires CUDA")
    a = torch.randn(n, device="cuda")
    b = torch.randn_like(a)
    out = torch.full((n + 8,), float("inf"), device="cuda")
    for _ in range(2):
        _masked_add[(triton.cdiv(n, 128),)](a, b, out, n, BLOCK=128)
        torch.testing.assert_close(out[:n], a + b, rtol=0, atol=0)
        assert out[n:].isposinf().all()
        a, b = b, -a

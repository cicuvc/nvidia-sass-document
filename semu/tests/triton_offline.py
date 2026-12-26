"""Run explicitly with the semu offline pytest driver and a CUDA target."""
import pytest
import torch
import triton
import triton.language as tl
from triton.tools.tensor_descriptor import TensorDescriptor


@triton.jit
def _add(inputs, output, n, BLOCK: tl.constexpr):
    off = tl.program_id(0) * BLOCK + tl.arange(0, BLOCK)
    x = tl.load(inputs[0] + off, off < n, other=0)
    y = tl.load(inputs[1][0] + off, off < n, other=0)
    tl.store(output + off, x + inputs[1][1] * y, off < n)


def test_aliased_views():
    data = torch.arange(200, dtype=torch.int32)
    expected = data.clone()
    x, y = data[1:70], data[102:171]
    expected[1:70] += 2 * expected[102:171]
    _add[(2,)]((x, (y, 2)), x, len(x), BLOCK=64)
    torch.testing.assert_close(data, expected, atol=0, rtol=0)


@triton.jit
def _copy_tile(src, dst):
    dst.store([0, 0], src.load([0, 0]) + 1.0)


def test_tensor_map():
    x = torch.arange(512, dtype=torch.float32).reshape(16, 32)
    y = torch.empty_like(x)
    _copy_tile[(1,)](*(TensorDescriptor.from_tensor(t, block_shape=t.shape) for t in (x, y)))
    torch.testing.assert_close(y, x + 1, atol=0, rtol=0)


@triton.jit
def _half_atomic(src, dst):
    tl.atomic_add(dst, tl.load(src + tl.program_id(0)))


@pytest.mark.parametrize("kind", (torch.float16, torch.bfloat16))
def test_half_atomic(kind):
    src = torch.tensor([1, -4, 7, 11, -2], dtype=kind)
    dst = torch.tensor([11, 23], dtype=kind)
    _half_atomic[(5,)](src, dst[1:])
    torch.testing.assert_close(dst, torch.tensor([11, 36], dtype=kind), atol=0, rtol=0)


@triton.jit
def _overwrite(dst):
    tl.store(dst + 2, 77)


def test_storage_guard():
    x = torch.full((2,), -7, dtype=torch.int32)
    with pytest.raises(AssertionError, match="outside tensor storage"):
        _overwrite[(1,)](x)
    assert x.tolist() == [-7, -7]

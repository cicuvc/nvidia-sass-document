"""Run explicitly with the semu offline pytest driver and a CUDA target."""
import pytest
import torch
import triton
import triton.language as tl
from triton.language.extra import libdevice
from triton.tools.tensor_descriptor import TensorDescriptor


@triton.jit
def _bessel(src, dst, FN: tl.constexpr):
    i = tl.arange(0, 128)
    tl.store(dst + i, getattr(libdevice, FN)(tl.load(src + i)))


@pytest.mark.parametrize("fn", ["j1", "y0", "y1"])
def test_divergent_double_constants(fn):
    # Adjacent lanes take different polynomial branches with shared UR
    # temporaries. Interleaving those branches corrupts a table pointer.
    src = torch.tensor([0.125, -2.45, 3.0, 1.0, 0.03125, 2.75, 4.0, 0.002],
                       dtype=torch.float64).repeat(16)
    dst = torch.empty_like(src)
    _bessel[(1,)](src, dst, fn, num_warps=4)
    expected = getattr(torch.special, "bessel_" + fn)(src)
    torch.testing.assert_close(dst, expected, equal_nan=True)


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


def test_host_snapshot_preserves_guards_and_aliases():
    from semu.tools.pytest_offline import check_guards
    from semu.tools.triton_indirect import HostSnapshot

    src = torch.arange(16, dtype=torch.int32)
    snap = HostSnapshot()
    a = snap.pointer(src[2:], "offset")
    b = snap.pointer(src[::2], "strided")
    assert a.offset == b.offset + 8
    assert len(snap.arena.segments) == 1
    assert snap.arena.expected is None
    result = snap.arena.before.copy()
    src.zero_()
    check_guards(snap.arena, result)
    snap.restore(result)
    assert src.tolist() == list(range(16))
    result[b.offset - 1] ^= 1
    with pytest.raises(AssertionError, match="outside tensor storage"):
        check_guards(snap.arena, result)


@triton.jit
def _indirect(table, src):
    i = tl.arange(0, 32)
    dst = tl.load(table + tl.program_id(0)).to(tl.pointer_type(tl.int32))
    tl.store(dst + i, tl.load(src + tl.program_id(0) * 32 + i) + 7)


def test_indirect_views(request):
    if not request.config.getoption("semu_pointer_tables", default=False):
        pytest.skip("requires --semu-pointer-tables")
    # One allocation appears both directly and via two table entries.
    # Slicing the table must preserve addresses and rebase its own offset.
    data = torch.arange(133, dtype=torch.int32)
    table = torch.tensor([0, data[68:].data_ptr(), data[100:].data_ptr()])
    original = table.clone()
    for _ in range(2):
        expected = data.clone()
        expected[68:132] = data[1:65] + 7
        _indirect[(2,)](table[1:], data[1:])
        torch.testing.assert_close(data, expected)
        torch.testing.assert_close(table, original)
        data[:65].add_(1)


def test_pointer_table_guards():
    from semu.tools.pytest_offline import cuda_arguments_on_host
    from semu.tools.triton_indirect import HostSnapshot, PointerTables

    tables = PointerTables()
    with cuda_arguments_on_host(False, tables):
        x = torch.arange(8, dtype=torch.int32)
        table = torch.tensor([x.data_ptr(), x[2:].data_ptr()])
        ordinary = torch.tensor([3, 7, 13])
        snapshot = HostSnapshot(tables)
        ptr = snapshot.pointer(table, "table")
        snapshot.pointer(ordinary, "integer data")
        assert len(snapshot.read_only) == 1 and len(snapshot.buffers) == 3
        assert snapshot.arena.before[ptr.offset:ptr.offset + 16] != table.numpy().tobytes()
        modified = snapshot.arena.before.copy()
        modified[ptr.offset] ^= 1
        with pytest.raises(ValueError, match="read-only"):
            snapshot.restore(modified)
        table[0] = 0
        with pytest.raises(ValueError, match="changed"):
            HostSnapshot(tables).pointer(table, "altered table")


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


@triton.jit
def _make_tile(src, dst, rows, cols, M: tl.constexpr, N: tl.constexpr):
    tile = tl.make_tensor_descriptor(src, shape=[rows, cols], strides=[cols, 1],
                                     block_shape=[M, N], padding_option="nan")
    row = tl.program_id(0) * M
    offsets = (row + tl.arange(0, M))[:, None] * N + tl.arange(0, N)[None, :]
    tl.store(dst + offsets, tile.load([row, 0]))


@pytest.mark.parametrize("storage", ["valid", "small", "misaligned"])
def test_device_tensor_map(storage):
    from triton.runtime import _allocation

    allocations = []

    def allocate(size, alignment, stream):
        assert (size, alignment, stream) == (2 * 128, 128, 0)
        raw = torch.full((size + 1,), 0x55, dtype=torch.uint8)
        allocations.append(raw)
        if storage == "small":
            return raw[:-2].clone()
        if storage == "misaligned":
            return raw[1:]
        return raw[:-1]

    x = torch.arange(12 * 32, dtype=torch.float32).reshape(12, 32)
    y = torch.zeros((16, 32), dtype=x.dtype)
    previous = _allocation._allocator.get()
    triton.set_allocator(allocate)
    try:
        with torch.cuda.device(x.device.index):
            if storage == "valid":
                _make_tile[(2,)](x, y, *x.shape, 8, 32)
                torch.testing.assert_close(y[:12], x, atol=0, rtol=0)
                assert torch.all(y[12:].view(torch.int32) == 0x7ff77ff7)
                assert allocations[0][-1] == 0x55
                assert torch.any(allocations[0][:-1] != 0x55)
            else:
                with pytest.raises(ValueError, match="scratch allocation"):
                    _make_tile[(2,)](x, y, *x.shape, 8, 32)
                assert not y.any()
        assert len(allocations) == 1
    finally:
        triton.set_allocator(previous)


def test_warmup_cache_matches_host_device(monkeypatch):
    from triton import knobs

    @triton.jit
    def copy(x, y):
        tl.store(y, tl.load(x))

    args = (torch.int32, torch.int32)
    copy.warmup(*args, grid=(1,))
    cache = copy.device_caches[torch.cpu.current_device()][0]
    assert cache
    cache.clear()
    saved = []

    def observe(**event):
        saved.append(event["compile"]["specialization_data"])

    monkeypatch.setattr(knobs.runtime, "jit_cache_hook", observe)
    compiled = copy.warmup(*args, grid=(1,))
    assert len(saved) == 1
    assert copy.preload(saved[0]).hash == compiled.hash


def test_explicit_cuda_device(request):
    if not request.config.getoption("semu_map_cuda"):
        pytest.skip("explicit device mapping is opt-in")
    x = torch.arange(512, device="cuda", dtype=torch.float32).reshape(16, 32)
    y = torch.zeros_like(x, device=torch.device("cuda:0"))
    assert x.device.type == y.device.type == "cpu"
    # Virtual ordinals and the driver's cache key both select host storage.
    device = triton.runtime.driver.active.get_current_device()
    assert torch.empty(1, device=device).device.type == "cpu"
    assert torch.empty(1, device=0).device.type == "cpu"
    props = torch.cuda.get_device_properties("cuda")
    assert "virtual" in props.name
    assert props.multi_processor_count == (request.config.getoption("semu_sm_count") or 1)
    backend = triton.runtime.driver.active.utils.get_device_properties(device)
    assert props.multi_processor_count == backend["multiprocessor_count"]
    assert props.shared_memory_per_block_optin == backend["max_shared_mem"]
    assert (props.major, props.minor) == torch.cuda.get_device_capability()
    with pytest.raises(ValueError, match="cuda:0"):
        torch.cuda.get_device_properties("cuda:1")
    z = x.to("cuda", torch.float16, copy=True)
    assert z.device.type == "cpu" and z.dtype == torch.float16
    assert z.to(torch.device("cuda:0")).device.type == "cpu"
    torch.testing.assert_close(z.to(x), x, atol=0, rtol=0)
    torch.testing.assert_close(z.to(torch.float32), x, atol=0, rtol=0)
    _copy_tile[(1,)](*(TensorDescriptor.from_tensor(t, block_shape=t.shape) for t in (x, y)))
    torch.cuda.synchronize()
    torch.cuda.synchronize(torch.device("cuda:0"))
    with pytest.raises(ValueError, match="cuda:0"):
        torch.cuda.synchronize(1)
    torch.testing.assert_close(y, x + 1, atol=0, rtol=0)


def test_gluon_tensor_maps():
    from triton.experimental import gluon
    from triton.experimental.gluon import language as gl
    from triton.experimental.gluon.language.nvidia.hopper import tma
    from triton.experimental.gluon.nvidia.hopper import TensorDescriptor as GluonDescriptor

    @gluon.jit
    def fill(first, second):
        lanes: gl.constexpr = gl.BlockedLayout([1, 4], [4, 8], [4, 1], [1, 0])
        data = gl.full(first.block_shape, 5.25, first.dtype, lanes)
        tile = gl.allocate_shared_memory(first.dtype, first.block_shape, first.layout, data)
        tma.async_copy_shared_to_global(first, [0, 0], tile)
        tma.async_copy_shared_to_global(second, [0, 0], tile)
        tma.store_wait(0)
        tile._keep_alive()

    # Two descriptors alias one storage, leaving guards around both tiles.
    x = torch.zeros(35, 32, dtype=torch.float32)
    expected = x.clone()
    shared = gl.NVMMASharedLayout(swizzle_byte_width=128, element_bitwidth=32, rank=2)
    args = []
    for row in (1, 18):
        view = x[row:row + 16]
        args.append(GluonDescriptor.from_tensor(view, list(view.shape), shared))
        expected[row:row + 16] = 5.25
    fill[(1,)](*args)
    torch.testing.assert_close(x, expected, atol=0, rtol=0)

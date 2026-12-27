"""Select upstream Triton 3.7.1 Gluon matrix cases for the offline driver.

Use -p semu.tools.pytest_offline -p semu.tools.pytest_gluon with
--semu-target=sm100 --semu-map-cuda and one or both group flags below.
The selection uses actual pytest parameters, independently of pytest's
generated IDs. Kernels, input tensors and comparisons stay upstream.
"""

from itertools import product

import pytest


def pytest_addoption(parser):
    group = parser.getgroup("semu-gluon")
    group.addoption("--semu-gluon-matrix", action="store_true",
                    help="select Gluon matrix tests with one or two CTAs")
    group.addoption("--semu-gluon-cluster16", action="store_true",
                    help="select Gluon matrix tests with 16 CTAs on SM90 or SM100")


def _shared_layouts(arch, cluster16):
    """One test per pair of swizzles and legal data/transpose combination."""
    import torch

    formats = [(8, False, True, torch.float32)]
    formats += [(16, a, b, dtype)
                for a, b in product((False, True), repeat=2)
                for dtype in (torch.float16, torch.float32)]
    formats += [(32, False, True, torch.float32)]
    warps = ((8, 1), (4, 2), (4, 1))
    shapes = ((1, 1, 1), (2, 4, 1), (2, 2, 4))
    if cluster16:
        clusters = [(False, (4, 4))]
        if arch == "sm100":
            clusters.append((True, (4, 4)))
    else:
        clusters = [(False, (1, 1)), (False, (2, 1))]
        if arch == "sm100":
            clusters.append((True, (2, 1)))

    # Rotate the other dimensions to cover multiple shapes per format
    # without compiling the full 4,320/17,280-case Cartesian product.
    for i, (sa, sb) in enumerate(product((0, 32, 64, 128), repeat=2)):
        for j, (bits, ta, tb, dtype) in enumerate(formats):
            pair, cga = clusters[(i + j) % len(clusters)]
            instr_m = 128 if arch == "sm100" and (i // 4 + j + i) % 2 else 64
            warp = warps[(i // 2 + 2 * j) % len(warps)]
            shape = shapes[(2 * i + j // 2) % len(shapes)]
            # Upstream skips transposed, unswizzled 16-bit operands for
            # multi-tile shapes. Exercise their single-tile forms instead.
            if bits == 16 and ((ta and not sa) or (not tb and not sb)):
                shape = shapes[0]
            yield bits, ta, tb, dtype, warp, sa, sb, instr_m, shape, cga, pair


def _selected(item, arch, compact, cluster16, layouts):
    if item.path.parts[-2:] != ("gluon", "test_core.py"):
        return False
    name = item.originalname or item.name
    if name in {"test_mma_v2", "test_dot_fma"}:
        return compact
    if arch == "sm120":
        return False
    if name == "test_warpgroup_mma":
        return arch == "sm90" and compact
    if name in {"test_tmem_copy_2d", "test_tmem_subslice_block_m_64",
                "test_tmem_copy_no_scales", "test_block_m_64_mma",
                "test_tcgen05_mma_scaled_minimal"}:
        return arch == "sm100" and compact
    if name not in {"test_mma_shared_inputs", "test_tma_mma_shared_inputs",
                    "test_tcgen05_mma_multicast_commit"}:
        return False
    p = item.callspec.params
    cga = tuple(p["ctas_per_cga"])
    if not (cluster16 if cga == (4, 4) else compact):
        return False
    if name == "test_tcgen05_mma_multicast_commit":
        return arch == "sm100"
    if name == "test_tma_mma_shared_inputs":
        return True
    shape = (p["shape_m"], p["shape_n"], p["shape_k"])
    return (p["bitwidth"], p["transpose_a"], p["transpose_b"], p["acc_dtype"],
            tuple(p["warps"]), p["swizzling_a"], p["swizzling_b"], p["instr_m"],
            shape, cga, p["two_ctas"]) in layouts


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    cluster16 = config.getoption("semu_gluon_cluster16")
    if not cluster16 and not config.getoption("semu_gluon_matrix"):
        return
    # Check before importing the upstream module, which consults the
    # active CUDA driver during test collection.
    arch = config.getoption("semu_target", default=None)
    if not arch or not config.getoption("semu_map_cuda", default=False):
        raise pytest.UsageError("Gluon selection requires pytest_offline, "
                                "--semu-target and --semu-map-cuda")
    if arch == "sm120" and cluster16:
        raise pytest.UsageError("16-CTA matrix tests need sm90 or sm100")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    compact = config.getoption("semu_gluon_matrix")
    cluster16 = config.getoption("semu_gluon_cluster16")
    if not compact and not cluster16:
        return
    arch = config.getoption("semu_target")
    layouts = set()
    if arch != "sm120" and compact:
        layouts.update(_shared_layouts(arch, False))
    if cluster16:
        layouts.update(_shared_layouts(arch, True))
    keep, drop = [], []
    for item in items:
        if _selected(item, arch, compact, cluster16, layouts):
            keep.append(item)
        else:
            drop.append(item)
    config.hook.pytest_deselected(items=drop)
    items[:] = keep

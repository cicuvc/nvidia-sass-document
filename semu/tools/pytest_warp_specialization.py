"""Optional CPU reference for Triton's test_warp_specialization.py.

Enable explicitly alongside semu.tools.pytest_offline. The upstream module
leaves cublas unset when CUDA is unavailable. Its matmul checks use A @ B.T
and an explicit destination type. Keep the original comparison and IR checks.
"""

import pytest


@pytest.fixture(autouse=True)
def _host_matmul_reference(request, monkeypatch):
    if request.path.name != "test_warp_specialization.py":
        return
    if not request.config.getoption("semu_target", default=None):
        raise pytest.UsageError("the host matmul reference requires --semu-target")
    if request.module.cublas is not None:
        raise pytest.UsageError("a native BLAS handle is already active")
    monkeypatch.setattr(request.module, "cublas", _HostMatmul())


class _HostMatmul:
    @staticmethod
    def matmul(a, b, out):
        if any(t.device.type != "cpu" or t.ndim != 2 for t in (a, b, out)):
            raise ValueError("host matmul expects two-dimensional CPU tensors")
        if out.shape != (a.shape[0], b.shape[0]):
            raise ValueError("host matmul output shape mismatch")
        out.copy_(a.float() @ b.float().T)

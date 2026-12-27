#!/usr/bin/env python3
"""CPU regression for pytest launch recording, including aliased views."""

from pathlib import Path
import struct
import sys
import tempfile

import torch
import triton
from triton.backends.compiler import GPUTarget
from triton.compiler import ASTSource

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.pytest_capture import capture  # noqa: E402
from semu.tools.triton_check import repo_add  # noqa: E402
from semu.tools.triton_replay import Launch, replay  # noqa: E402


def check(cli, path):
    signature = dict(a="*fp32", b="*fp32", out="*fp32", n="i32", BLOCK="constexpr")
    source = ASTSource(repo_add(), signature=signature, constexprs={"BLOCK": 128})
    kernel = triton.compile(source, target=GPUTarget("cuda", 90, 32), options={"num_warps": 4})
    tensor = torch.arange(128, dtype=torch.float32)
    a, b = tensor[1:36], tensor[40:75]
    before = tensor.clone()
    args = a, b, a, len(a), 128
    result = capture(kernel, (1, 1, 1), args, lambda: a.add_(b), path)
    assert result is a
    desc = Launch.load(path)
    assert len(desc.segments) == 1
    address, size = desc.segments[0]
    assert size == 128 * 4
    params = struct.unpack_from("<QQQI", bytes.fromhex(desc.params))
    assert params == (address + 4, address + 160, address + 4, len(a))
    region = slice(address, address + size)
    assert (path / "initial.bin").read_bytes()[region] == before.numpy().tobytes()
    assert (path / "expected.bin").read_bytes()[region] == tensor.numpy().tobytes()
    for mode in ("precise", "fast", "mechanism"):
        replay(cli, path, mode)
    # A corrupted guard byte must be detected even if the output is right.
    output = path / "expected.bin"
    data = bytearray(output.read_bytes())
    data[-1] ^= 1
    output.write_bytes(data)
    try:
        replay(cli, path)
    except AssertionError as exc:
        assert "guard" in str(exc)
    else:
        raise AssertionError("guard corruption missed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(sys.argv[1], Path(temp))
    print("aliased Triton views and guard corruption verified")

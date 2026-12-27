"""Opt-in Triton 3.7 pytest capture for semu.

Example (from the repo root, on a GPU)::

    python -m pytest -p semu.tools.pytest_capture --semu-out=/tmp/replays \
        --semu-cli=semu/build/cli/semu tests/triton/test_masked_add.py

Compatible with the serial portval native runner. Every unique tensor storage
is copied before and after each launch. Aliased arguments keep their relative
byte offsets. Never use this on sensitive tensors or performance tests.
"""

from functools import wraps
import json
from pathlib import Path
import weakref

import pytest

from portval.triton_abi import build_launch_abi
from sassdbg.lift import extract_params
from semu.tools.triton_replay import Arena, Pointer, prepare, replay


class Snapshot:
    """Capture backing bytes, not logical tensor values or host pointers."""

    def __init__(self, *, host_only=False):
        self.host_only = host_only
        # A host-only launch obtains the expected image from semu on demand.
        self.arena = Arena(reference=not host_only)
        self.buffers = {}

    def argument(self, arg, field):
        if field.kind != "pointer":
            if not isinstance(arg, (bool, int, float, bytes)):
                raise TypeError(f"unsupported scalar {field.declaration} ({type(arg).__name__})")
            return arg
        return self.pointer(arg, field.declaration)

    def pointer(self, arg, declaration, *, alignment=256):
        import torch

        if arg is None or isinstance(arg, int) and arg == 0:
            return Pointer(0)
        if not isinstance(arg, torch.Tensor):
            # triton.reinterpret wraps the tensor without changing its bytes.
            arg = getattr(arg, "base", None)
        if not isinstance(arg, torch.Tensor) or arg.layout != torch.strided:
            raise TypeError(f"{declaration} requires a strided tensor with accessible storage")
        if self.host_only and arg.device.type != "cpu":
            raise TypeError("the offline test driver only accepts host tensors")
        if arg.data_ptr() == 0:
            return Pointer(0)
        storage = arg.untyped_storage()
        key = arg.device, storage.data_ptr()
        if key not in self.buffers:
            view = torch.empty(0, dtype=torch.uint8, device=arg.device)
            view.set_(storage, 0, (storage.nbytes(),), (1,))
            ptr = self.arena.buffer(memoryview(view.cpu().numpy()), alignment=max(256, alignment))
            self.buffers[key] = ptr.offset, view
        offset, view = self.buffers[key]
        if view.numel() != storage.nbytes():
            raise ValueError("inconsistent storage extents for aliased arguments")
        return Pointer(offset + arg.data_ptr() - storage.data_ptr())

    def tensor_map(self, arg, metadata):
        """Rebase a CUDA tensor map into this arena, including aliased inputs."""
        import ctypes

        from triton.backends.nvidia.driver import TMA_DTYPE_DEVICE_TO_HOST, TMA_TF32
        from tools.tma_helper import cuTensorMapEncodeTiled

        ptr = self.pointer(arg.base, "tensor map base")
        shape = list(arg.shape)
        if metadata["fp4_padded"]:
            shape[-1] *= 2
        rank = len(shape)
        strides = [s * metadata["elem_size"] for s in arg.strides[:-1]]
        code = TMA_TF32 if arg.round_f32_to_tf32 else metadata["elem_type"]
        buf = ctypes.create_string_buffer(128)
        rc = cuTensorMapEncodeTiled(
            buf, TMA_DTYPE_DEVICE_TO_HOST[code], rank, ptr.offset, shape[::-1],
            strides[::-1], metadata["block_size"][::-1], [1] * rank,
            swizzle=metadata["swizzle"], l2c=2, oob=int(arg.padding == "nan"))
        if rc:
            raise ValueError("cannot encode tiled tensor map")
        return buf.raw

    def finish(self):
        if self.arena.expected is None:
            self.arena.expected = self.arena.before.copy()
        for offset, storage in self.buffers.values():
            data = memoryview(storage.cpu().numpy())
            self.arena.expected[offset:offset + len(data)] = data


def runtime_arguments(src, args, *, with_signature=False):
    """Strip compile-time arguments using Triton's ASTSource binding order."""
    signature = tuple(src.signature.items())
    if len(args) != len(signature):
        raise ValueError(f"argument count {len(args)} disagrees with Triton signature {signature}")
    constants = getattr(src, "constants", {})

    def flatten(kind, arg, index):
        if kind == "constexpr" or index in constants:
            return
        if isinstance(kind, tuple):
            for j, (item, value) in enumerate(zip(kind, arg, strict=True)):
                yield from flatten(item, value, index + (j,))
        else:
            yield (kind, arg) if with_signature else arg

    for i, ((name, kind), arg) in enumerate(zip(signature, args)):
        if name not in constants:
            yield from flatten(kind, arg, (i,))


def launch_arguments(snapshot, src, args, metadata, abi):
    """Use the Triton launch ABI for tuples and host tensor descriptors."""
    descriptors = getattr(metadata, "tensordesc_meta", None)
    values = []
    count = 0
    for kind, arg in runtime_arguments(src, args, with_signature=True):
        # Triton and Gluon expose different Python classes for a tensor
        # descriptor. The NVIDIA launcher recognizes both by the ABI type.
        if not isinstance(kind, str) or not kind.startswith("tensordesc"):
            values.append(arg)
            continue
        if descriptors and count >= len(descriptors):
            raise ValueError("tensor descriptor metadata count mismatch")
        info = descriptors[count] if descriptors else None
        count += 1
        if info is not None:
            values.append(snapshot.tensor_map(arg, info))
        else:
            # The non-TMA lowering passes a decomposed descriptor followed
            # by the same shape/strides as the TMA signature.
            values.extend([arg.base, *arg.shape, *arg.strides, arg.padding == "nan",
                           arg.round_f32_to_tf32])
        values.extend([*arg.shape, *arg.strides])
    if descriptors and len(descriptors) != count:
        raise ValueError("tensor descriptor metadata count mismatch")
    return [snapshot.argument(arg, field)
            for arg, field in zip(values, abi.user_params, strict=True)]


def capture(kernel, grid, args, launch, directory):
    blob = kernel.asm["cubin"]
    abi = build_launch_abi(kernel.asm["ptx"], kernel.metadata._asdict(),
                           extract_params(blob, kernel.name))
    arch = int(kernel.metadata.target.arch)
    if arch not in (90, 100, 120):
        raise ValueError(f"unsupported target sm{arch}")
    snapshot = Snapshot()
    values = launch_arguments(snapshot, kernel.src, args, kernel.metadata, abi)
    desc = prepare(abi, arch, grid, values, snapshot.arena)
    result = launch()
    snapshot.finish()
    desc.save(directory, blob, snapshot.arena)
    return result


def pytest_addoption(parser):
    group = parser.getgroup("semu")
    group.addoption("--semu-out", type=Path, help="save launch images into a new or empty directory")
    group.addoption("--semu-cli", type=Path, help="also replay and check each captured launch")
    group.addoption("--semu-mode", choices=["precise", "fast", "mechanism"], action="append",
                    help="select replay modes (default all three)")


def pytest_configure(config):
    path = config.getoption("semu_out")
    if not path:
        if config.getoption("semu_cli") or config.getoption("semu_mode"):
            raise pytest.UsageError("--semu-cli and --semu-mode require --semu-out")
        return
    if getattr(config.option, "numprocesses", None) or hasattr(config, "workerinput"):
        raise pytest.UsageError("semu launch capture requires serial pytest")
    path.mkdir(parents=True, exist_ok=True)
    if any(path.iterdir()):
        raise pytest.UsageError(f"capture destination is not empty: {path}")
    recorder = Recorder(path, config.getoption("semu_cli"), config.getoption("semu_mode"))
    config.pluginmanager.register(recorder)
    config.add_cleanup(recorder.patch.undo)


class Recorder:
    def __init__(self, path, cli, modes):
        self.path = path
        self.cli = cli
        self.modes = modes or ("precise", "fast", "mechanism")
        self.patch = pytest.MonkeyPatch()
        self.kernels = weakref.WeakValueDictionary()
        self.test = None
        self.count = 0

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.test = item.nodeid
        try:
            return (yield)
        finally:
            self.test = None

    @pytest.hookimpl(trylast=True)
    def pytest_sessionstart(self, session):
        import torch
        from triton.compiler import CompiledKernel
        from triton.runtime import driver

        launcher_type = driver.active.launcher_cls
        init = CompiledKernel._init_handles
        dispatch = launcher_type.__call__

        @wraps(init)
        def bind(kernel):
            init(kernel)
            self.kernels[kernel.function] = kernel

        @wraps(dispatch)
        def observe(launcher, x, y, z, stream, function, metadata, launch_metadata, enter, leave, *args):
            def launch():
                return dispatch(launcher, x, y, z, stream, function, metadata, launch_metadata,
                                enter, leave, *args)

            if self.test is None:
                return launch()
            kernel = self.kernels[function]
            case = self.path / f"{self.count:06d}"
            self.count += 1
            # Blocking host transfers run on the same stream as the kernel.
            with torch.cuda.stream(torch.cuda.ExternalStream(stream)):
                result = capture(kernel, (x, y, z), args, launch, case)
            with (self.path / "captures.jsonl").open("a") as stream_file:
                print(json.dumps(dict(test=self.test, case=case.name, kernel=kernel.name)),
                      file=stream_file)
            if self.cli:
                for mode in self.modes:
                    replay(self.cli, case, mode)
            return result

        self.patch.setattr(CompiledKernel, "_init_handles", bind)
        self.patch.setattr(launcher_type, "__call__", observe)

    def pytest_terminal_summary(self, terminalreporter):
        terminalreporter.write_line(f"semu captured {self.count} Triton launches in {self.path}")

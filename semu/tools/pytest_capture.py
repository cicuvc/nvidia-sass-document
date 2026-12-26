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

    def __init__(self):
        self.arena = Arena()
        self.buffers = {}

    def argument(self, arg, field):
        import torch

        if field.kind != "pointer":
            if not isinstance(arg, (bool, int, float, bytes)):
                raise TypeError(f"unsupported scalar {field.declaration} ({type(arg).__name__})")
            return arg
        if arg is None or isinstance(arg, int) and arg == 0:
            return Pointer(0)
        if not isinstance(arg, torch.Tensor):
            # triton.reinterpret wraps the tensor without changing its bytes.
            arg = getattr(arg, "base", None)
        if not isinstance(arg, torch.Tensor) or arg.layout != torch.strided:
            raise TypeError(f"{field.declaration} requires a strided tensor with accessible storage")
        if arg.data_ptr() == 0:
            return Pointer(0)
        storage = arg.untyped_storage()
        key = arg.device, storage.data_ptr()
        if key not in self.buffers:
            view = torch.empty(0, dtype=torch.uint8, device=arg.device)
            view.set_(storage, 0, (storage.nbytes(),), (1,))
            ptr = self.arena.buffer(view.cpu().numpy().tobytes(), alignment=256)
            self.buffers[key] = ptr.offset, view
        offset, view = self.buffers[key]
        if view.numel() != storage.nbytes():
            raise ValueError("inconsistent storage extents for aliased arguments")
        return Pointer(offset + arg.data_ptr() - storage.data_ptr())

    def finish(self):
        for offset, storage in self.buffers.values():
            data = storage.cpu().numpy().tobytes()
            self.arena.expected[offset:offset + len(data)] = data


def runtime_arguments(src, args):
    """Strip compile-time arguments using Triton's ASTSource binding order."""
    signature = tuple(src.signature.items())
    if len(args) != len(signature):
        raise ValueError(f"argument count {len(args)} disagrees with Triton signature {signature}")
    constants = getattr(src, "constants", {})
    for i, ((name, kind), arg) in enumerate(zip(signature, args)):
        if kind == "constexpr" or (i,) in constants or name in constants:
            continue
        if isinstance(kind, tuple):
            raise TypeError("nested Triton tuple arguments need an explicit lowering")
        yield arg


def capture(kernel, grid, args, launch, directory):
    blob = kernel.asm["cubin"]
    abi = build_launch_abi(kernel.asm["ptx"], kernel.metadata._asdict(),
                           extract_params(blob, kernel.name))
    arch = int(kernel.metadata.target.arch)
    if arch not in (90, 100, 120):
        raise ValueError(f"unsupported target sm{arch}")
    snapshot = Snapshot()
    actual = runtime_arguments(kernel.src, args)
    values = [snapshot.argument(arg, field)
              for arg, field in zip(actual, abi.user_params, strict=True)]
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

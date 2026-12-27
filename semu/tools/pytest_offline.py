"""Run Triton JIT tests on host tensors with semu and the CUDA compiler.

Opt in with -p semu.tools.pytest_offline --semu-target=sm90. The plugin
selects a CUDA compile target and a CPU PyTorch device for the upstream
device fixture. It implements synchronous launches for the Triton 3.7
driver interface. No device allocation, stream or CUDA module is created.
"""

from contextlib import ExitStack, contextmanager
from functools import wraps
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import pytest

from portval.triton_abi import build_launch_abi
from sassdbg.lift import extract_params
from semu.tools.pytest_capture import launch_arguments
from semu.tools.triton_indirect import HostSnapshot, PointerTables
from semu.tools.triton_replay import execute_image, prepare


def pytest_addoption(parser):
    group = parser.getgroup("semu-offline")
    group.addoption("--semu-target", choices=("sm90", "sm100", "sm120"))
    group.addoption("--semu-bin", type=Path, default=Path("semu/build/cli/semu"))
    group.addoption("--semu-execution", choices=("precise", "fast", "mechanism"), default="precise")
    group.addoption("--semu-trap", action="store_true", help="fail tests on modeled issue hazards")
    group.addoption("--semu-dump", type=Path, help="save guarded images for offline regression")
    group.addoption("--semu-timeout", type=int, default=60, help="maximum seconds per launch")
    group.addoption("--semu-transport", choices=("auto", "files", "shared"), default="auto",
                    help="pass global bytes via files or a size-sealed Linux memfd")
    group.addoption("--semu-backend", choices=("scalar", "simd", "llvm"))
    group.addoption("--semu-workers", type=int)
    group.addoption("--semu-sm-count", type=int,
                    help="SMs in the virtual device for grid sizing and simulation (default 1)")
    group.addoption("--semu-instruction-limit", type=int, help="maximum warp issues per launch")
    group.addoption("--semu-map-cuda", action="store_true",
                    help="redirect explicit PyTorch CUDA device arguments and Tensor.to() to CPU")
    group.addoption("--semu-pointer-tables", action="store_true",
                    help="rebase read-only torch.tensor lists of host tensor data_ptr() values")


def pytest_configure(config):
    target = config.getoption("semu_target")
    if not target:
        return
    if config.getoption("semu_out", default=None):
        raise pytest.UsageError("native capture and offline execution need separate sessions")
    binary = config.getoption("semu_bin").resolve()
    if not binary.is_file():
        raise pytest.UsageError(f"semu executable missing at {binary}")
    dump = config.getoption("semu_dump")
    if dump:
        dump.mkdir(parents=True, exist_ok=True)
        if any(dump.iterdir()):
            raise pytest.UsageError(f"nonempty launch dump directory {dump}")
    patch = pytest.MonkeyPatch()
    config.add_cleanup(patch.undo)
    patch.setenv("CUDA_VISIBLE_DEVICES", "")
    if hasattr(config.option, "device"):
        patch.setattr(config.option, "device", "cpu")
    runtime = Runtime(binary, int(target[2:]), config, dump)
    mapped = config.getoption("semu_map_cuda")
    runtime.install(patch, mapped)
    if mapped or runtime.tables is not None:
        mode = cuda_arguments_on_host(mapped, runtime.tables)
        mode.__enter__()
        config.add_cleanup(lambda: mode.__exit__(None, None, None))
    config.pluginmanager.register(runtime)


def cuda_arguments_on_host(mapped=True, tables=None):
    """Map explicit device keywords in tests which don't use the device fixture."""
    import torch
    from torch.overrides import TorchFunctionMode

    def is_cuda(device):
        # Some Gluon tests use ordinal zero directly in torch factories.
        if type(device) is int:
            return device == 0
        return isinstance(device, (str, torch.device)) and torch.device(device).type == "cuda"

    class HostDevice(TorchFunctionMode):
        def __torch_function__(self, func, types, args=(), kwargs=None):
            kwargs = kwargs or {}
            if mapped and is_cuda(kwargs.get("device")):
                kwargs = dict(kwargs, device="cpu")
            # Tensor.to also accepts a positional device. Leave dtype and
            # tensor overloads alone, including their optional copy flags.
            if mapped and func is torch.Tensor.to and len(args) > 1 and is_cuda(args[1]):
                args = (args[0], "cpu", *args[2:])
            result = func(*args, **kwargs)
            if tables is not None:
                tables.observe(func, args, result)
            return result

    return HostDevice()


def check_guards(arena, data):
    if len(data) != len(arena.before):
        raise AssertionError("semu returned an incorrect memory size")
    cursor = 0
    for offset, count in [*arena.segments, (len(data), 0)]:
        if data[cursor:offset] != arena.before[cursor:offset]:
            raise AssertionError(f"kernel wrote outside tensor storage at [{cursor}, {offset})")
        cursor = offset + count


class Launcher:
    def __init__(self, src, metadata):
        self.src = src
        self.metadata = metadata

    def bind(self, runtime, kernel):
        self.runtime = runtime
        self.blob = kernel.asm["cubin"]
        self.abi = build_launch_abi(kernel.asm["ptx"], self.metadata._asdict(),
                                    extract_params(self.blob, kernel.name))

    def __call__(self, x, y, z, stream, function, metadata, launch_metadata, enter, leave, *args):
        if 0 in (x, y, z):
            return
        snapshot = HostSnapshot(self.runtime.tables)
        values = launch_arguments(snapshot, self.src, args, self.metadata, self.abi)

        def allocate(index, size, align):
            # Preserve Triton allocator callbacks and stream ordering. Keep
            # any scratch views alive through the launch and restore them.
            from triton.runtime import _allocation

            allocator = _allocation._profile_allocator if index else _allocation._allocator.get()
            testing = sys.modules.get("triton._internal_testing")
            if testing and allocator is getattr(testing, "default_alloc_fn", None):
                # Triton's with_allocator fixture hard-codes device="cuda".
                # Use its identical byte layout on the host. User allocators
                # still receive the exact size, alignment and stream.
                import torch
                storage = torch.empty(size, dtype=torch.int8, device="cpu")
            else:
                storage = allocator(size, align, stream)
            ptr = snapshot.pointer(storage, "scratch allocation", alignment=align)
            if ptr.offset % max(align, 1) or not any(
                    base <= ptr.offset and ptr.offset + size <= base + length
                    for base, length in snapshot.arena.segments):
                raise ValueError("scratch allocation is misaligned or too small")
            return ptr

        desc = prepare(self.abi, self.runtime.arch, (x, y, z), values, snapshot.arena,
                       allocate=allocate)
        if enter is not None:
            enter(launch_metadata)
        with self.runtime.run(desc, self.blob, snapshot.arena) as data:
            if leave is not None:
                leave(launch_metadata)
            snapshot.restore(data)


class Runtime:
    launcher_cls = Launcher

    def __init__(self, cli, arch, config, dump):
        from triton.backends.compiler import GPUTarget

        self.cli = cli
        self.arch = arch
        self.mode = config.getoption("semu_execution")
        self.tables = PointerTables() if config.getoption("semu_pointer_tables") else None
        self.timeout = config.getoption("semu_timeout")
        self.transport = config.getoption("semu_transport")
        trap = config.getoption("semu_trap")
        self.extra = ["--hazards=trap"] if trap else []
        if trap and self.mode != "mechanism":
            raise pytest.UsageError("--semu-trap requires --semu-execution=mechanism")
        backend = config.getoption("semu_backend")
        workers = config.getoption("semu_workers")
        count = config.getoption("semu_sm_count")
        if count is not None:
            if not 1 <= count <= 0xffffffff:
                raise pytest.UsageError("virtual SM count must be a positive uint32")
            self.extra.append(f"--sm-count={count}")
        self.sm_count = count or 1
        if backend:
            if self.mode != "fast":
                raise pytest.UsageError("--semu-backend requires --semu-execution=fast")
            self.extra.append(f"--fast-backend={backend}")
        if self.timeout <= 0 or (workers is not None and workers <= 0):
            raise pytest.UsageError("timeout and worker count must be positive")
        if workers:
            self.extra.append(f"--workers={workers}")
        limit = config.getoption("semu_instruction_limit")
        if limit is not None:
            if limit <= 0:
                raise pytest.UsageError("instruction limit must be positive")
            self.extra.append(f"--instruction-limit={limit}")
        self.dump = dump
        self.test = None
        self.target = GPUTarget("cuda", arch, 32)
        self.utils = self
        self.launched = 0
        self.hazards = 0
        self.races = 0

    def install(self, patch, mapped):
        import torch
        from triton.compiler import CompiledKernel
        from triton.runtime import driver

        # Triton uses this key for JITFunction.device_caches. A test that
        # clears the current device's entry before warmup must see the same
        # cache as compile and preload, even though the target is CUDA.
        self.host_device = torch.cpu.current_device()

        # Test decorators use these predicates during collection. Keep CPU
        # allocation and all reference comparisons in upstream PyTorch code.
        patch.setattr(torch.cuda, "get_device_capability", lambda device=None: divmod(self.arch, 10))
        patch.setattr(torch.cuda, "get_device_name", lambda device=None: f"semu sm{self.arch}")
        if mapped:
            def check_device(device, operation):
                if device is not None and device != 0:
                    d = torch.device(device) if not isinstance(device, int) else None
                    if d is None or d.type != "cuda" or d.index not in (None, 0):
                        raise ValueError(f"offline {operation} requires device cuda:0")

            def synchronize(device=None):
                # Launcher copies every storage back before it returns. There
                # can be no outstanding work on the single emulated device.
                check_device(device, "synchronization")

            def properties(device=None):
                check_device(device, "properties")
                major, minor = divmod(self.arch, 10)
                return SimpleNamespace(
                    name=f"semu sm{self.arch} (virtual)", major=major, minor=minor,
                    multi_processor_count=self.sm_count,
                    shared_memory_per_block_optin=self.get_device_properties(0)["max_shared_mem"])

            patch.setattr(torch.cuda, "synchronize", synchronize)
            patch.setattr(torch.cuda, "get_device_properties", properties)

        # A CPU tensor's device.index is None. PyTorch's CUDA context manager
        # may try to exchange devices even for this empty context.
        class Device(torch.cuda.device):
            def __init__(self, device):
                self.empty = device is None
                if not self.empty:
                    super().__init__(device)

            def __enter__(self):
                if not self.empty:
                    return super().__enter__()

            def __exit__(self, *exc):
                return False if self.empty else super().__exit__(*exc)

        patch.setattr(torch.cuda, "device", Device)
        patch.setattr(driver, "_active", self)
        init = CompiledKernel._init_handles

        @wraps(init)
        def bind(kernel):
            init(kernel)  # retain Triton's shared-memory and thread-limit checks
            if isinstance(kernel._run, Launcher):
                kernel._run.bind(self, kernel)

        patch.setattr(CompiledKernel, "_init_handles", bind)

    def get_current_target(self):
        return self.target

    def get_current_device(self):
        return self.host_device

    def get_current_stream(self, device):
        return 0

    def get_device_properties(self, device):
        return {"max_shared_mem": (99 if self.arch == 120 else 227) * 1024,
                "multiprocessor_count": self.sm_count}

    def load_binary(self, name, binary, shared, device):
        # Triton expects module, function, register count, spill count and
        # maximum threads. No native handle or register statistics exist.
        return name, name, None, None, 1024

    def pytest_runtest_setup(self, item):
        self.test = item.nodeid

    def _save(self, desc, blob, arena, error=None):
        if self.dump:
            directory = self.dump / f"{self.launched:06d}"
            desc.save(directory, blob, arena, reference=error is None)
            # An offline launch can succeed before the test's own reference
            # assertion fails. Keep the producer distinct from native capture.
            origin = {"producer": "semu", "mode": self.mode, "extra": self.extra,
                      "test": self.test, "error": str(error) if error is not None else None}
            (directory / "origin.json").write_text(json.dumps(origin, indent=2) + "\n")

    @contextmanager
    def run(self, desc, blob, arena):
        self.launched += 1
        with ExitStack() as stack:
            tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="semu-launch-"))
            cubin = Path(tmp) / "kernel.cubin"
            cubin.write_bytes(blob)
            try:
                image = execute_image(self.cli, desc, cubin, arena.before, self.mode,
                                      self.extra, self.timeout, self.transport)
                data, stats = stack.enter_context(image)
                check_guards(arena, data)
            except Exception as exc:
                self._save(desc, blob, arena, exc)
                raise
            self.hazards += stats.get("mechanism", {}).get("hazard_count", 0)
            self.races += len(stats.get("races", []))
            if self.dump:
                arena.expected = data
                self._save(desc, blob, arena)
                arena.expected = None
            yield data

    def pytest_terminal_summary(self, terminalreporter):
        summary = f"semu sm{self.arch} {self.mode} {self.launched} launches"
        if self.mode == "mechanism":
            summary += f", {self.hazards} hazards, {self.races} races"
        terminalreporter.write_line(summary)

#!/usr/bin/env python3
"""Pack Triton launches using the cubin ABI and replay them on semu.

A saved case has no dependency on Triton, CUDA or Python extension modules.
Pointers in its parameter bank are byte offsets into a single memory image.
The extra untouched bytes make out-of-range stores observable.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from functools import cache
import json
from math import isclose, prod
import mmap
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


@dataclass(frozen=True)
class Pointer:
    offset: int


class Arena:
    """Guarded allocations, optionally paired with an independent reference."""

    def __init__(self, *, reference=True):
        self.before = bytearray(b"\x9d" * 64)
        self.expected = self.before.copy() if reference else None
        self.segments = []

    def buffer(self, initial, expected=None, *, alignment=128):
        # extend() copies a contiguous view directly into the arena. In
        # particular, avoid materializing one temporary bytes per storage.
        data = (initial.cast("B") if isinstance(initial, memoryview) and initial.c_contiguous
                else bytes(initial))
        if expected is not None and self.expected is None:
            raise ValueError("arena has no reference image")
        wanted = data if expected is None else bytes(expected)
        if len(data) != len(wanted):
            raise ValueError("reference and input sizes differ")
        pad = b"\xa5" * (-len(self.before) % alignment)
        offset = len(self.before) + len(pad)
        for image, content in ((self.before, data), (self.expected, wanted)):
            if image is None:
                continue
            image.extend(pad)
            image.extend(content)
            image.extend(b"\xd3" * 64)
        self.segments.append((offset, len(data)))
        return Pointer(offset)


@dataclass(frozen=True)
class Launch:
    arch: int
    kernel: str
    grid: tuple[int, int, int]
    block: tuple[int, int, int]
    cluster: tuple[int, int, int]
    shared: int
    params: str
    segments: list
    scratch_start: int
    # Opt into bounded FP32 differences for explicitly named output
    # segments only. Inputs, guards and the two reference modes stay exact.
    fast_fp32: tuple[int, ...] = ()
    arrays: tuple[str, ...] = ()  # logical CUDA array bindings in CLI syntax
    cooperative_grid: bool = False
    launch_pdl: bool = False  # launches in a replay always execute serially

    def save(self, directory, cubin, arena, *, reference=True):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "kernel.cubin").write_bytes(cubin)
        (directory / "initial.bin").write_bytes(arena.before)
        if reference:
            (directory / "expected.bin").write_bytes(arena.expected)
        else:
            (directory / "expected.bin").unlink(missing_ok=True)
        (directory / "launch.json").write_text(json.dumps(asdict(self), indent=2) + "\n")

    @classmethod
    def load(cls, directory):
        return cls(**json.loads((Path(directory) / "launch.json").read_text()))


def pack_scalar(kind, size, scalar):
    if isinstance(scalar, Pointer):
        scalar = scalar.offset
    if isinstance(scalar, bytes):
        data = scalar
    elif kind in ("f16", "f32", "f64") or isinstance(scalar, float):
        data = struct.pack({2: "<e", 4: "<f", 8: "<d"}[size], scalar)
    else:
        data = (int(scalar) % (1 << (size * 8))).to_bytes(size, "little")
    if len(data) != size:
        raise ValueError(f"parameter size mismatch: {len(data)} vs {size}")
    return data


def prepare(abi, arch, grid, args, arena, *, allocate=None):
    if len(args) != len(abi.user_params):
        raise ValueError(f"{abi.name} expects {len(abi.user_params)} args, got {len(args)}")
    if not 1 <= len(grid) <= 3 or min(grid) < 1:
        raise ValueError(f"invalid grid {grid}")
    dims = tuple(grid) + (1,) * (3 - len(grid))
    scratch_start = len(arena.before)
    params = bytearray(abi.param_size)
    all_args = list(args)
    scratch = ((abi.global_scratch_size, abi.global_scratch_align),
               (abi.profile_scratch_size, abi.profile_scratch_align))
    for i, _ in enumerate(abi.hidden_params):
        size, align = scratch[i]
        total = size * prod(dims) * abi.num_ctas
        if not total:
            ptr = Pointer(0)
        elif allocate is not None:
            ptr = allocate(i, total, align)
        else:
            ptr = arena.buffer(bytes(total), alignment=max(align, 128))
        all_args.append(ptr)
    for field, arg in zip(abi.params, all_args, strict=True):
        if (field.kind == "pointer") != isinstance(arg, Pointer):
            raise TypeError(f"pointer classification mismatch for {field.declaration}")
        params[field.offset:field.offset + field.size] = pack_scalar(
            field.ptx_type, field.size, arg)
    cluster = tuple(abi.cluster_dims)
    if abi.num_ctas != prod(cluster):
        if prod(cluster) != 1:
            raise ValueError(f"inconsistent cluster {cluster} vs {abi.num_ctas}")
        cluster = (abi.num_ctas, 1, 1)
    # The launch grid counts programs. Each clustered program schedules
    # a full CTA cluster. Dynamic shared addresses start after the reserved KB.
    blocks = tuple(a * b for a, b in zip(dims, cluster))
    return Launch(arch, abi.name, blocks, abi.block, cluster,
                  abi.shared + 1024 if abi.shared else 0, params.hex(),
                  arena.segments, scratch_start, cooperative_grid=abi.launch_cooperative_grid,
                  launch_pdl=abi.launch_pdl)


def compare_fp32(desc, expected, actual):
    """Compare measured tensor reductions. Leave byte-exact segments intact."""
    result = bytearray(actual)
    maximum = 0.0
    differences = 0
    for segment in desc.fast_fp32:
        offset, size = desc.segments[segment]
        if offset < 0 or size % 4 or offset + size > len(actual):
            raise ValueError(f"invalid FP32 segment {segment}")
        for i in range(offset, offset + size, 4):
            want, = struct.unpack_from("<f", expected, i)
            got, = struct.unpack_from("<f", actual, i)
            if not isclose(want, got, rel_tol=1e-6, abs_tol=1e-5):
                raise AssertionError(f"buffer {segment}[{(i-offset)//4}] got {got}, want {want}")
            if got != want:
                differences += 1
                maximum = max(maximum, abs(got - want))
        result[offset:offset+size] = expected[offset:offset+size]
    return result, dict(max_absolute_error=maximum, unequal_values=differences)


def _run(cli, desc, cubin, mode, extra, timeout, memory, pass_fds=()):
    dims = [str(n) for d in zip(desc.grid, desc.block, strict=True) for n in d]
    cmd = [str(cli), "run", f"--{mode}", "--summary",
           *(["--cooperative"] if desc.cooperative_grid else []),
           f"--param-hex={desc.params}", f"--shared-size={desc.shared}",
           "--cluster=" + ",".join(map(str, desc.cluster)),
           *memory, *(f"--array={a}" for a in desc.arrays), *extra,
           str(cubin), desc.kernel, *dims]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, pass_fds=pass_fds)
    if not proc.stdout:
        raise RuntimeError(proc.stderr.strip() or f"exit {proc.returncode}")
    report = json.loads(proc.stdout)
    if proc.returncode or "fault" in report:
        raise RuntimeError(report.get("fault", proc.stderr))
    if report["architecture"] != f"sm{desc.arch}" or report["execution_mode"] != mode:
        raise RuntimeError("backend returned the wrong architecture or execution mode")
    return report


def execute(cli, desc, cubin, initial, mode="precise", extra=(), timeout=60):
    """Run a prepared image, returning the complete bytes and structured report."""
    with tempfile.TemporaryDirectory(prefix="semu-result-") as tmp:
        output = Path(tmp) / "actual.bin"
        report = _run(cli, desc, cubin, mode, extra, timeout,
                      [f"--global-file={initial}", f"--global-out={output}"])
        return output.read_bytes(), report


@cache
def _supports_memfd(cli):
    if not sys.platform.startswith("linux"):
        return False
    help_text = subprocess.run([str(cli), "--help"], capture_output=True, timeout=10).stdout
    return b"--global-shared-fd=" in help_text


def _shared_image(stack, before):
    from semu.tools import shared_image

    image = stack.enter_context(shared_image.create())
    image.write(before)
    shared_image.seal_extent(image)
    fd = image.fileno()
    data = stack.enter_context(mmap.mmap(fd, 0, access=mmap.ACCESS_READ))
    return fd, data


@contextmanager
def execute_image(cli, desc, cubin, before, mode, extra, timeout, transport="auto"):
    """Borrow the output through guard checks and tensor restoration.

    The parent always retains an independent input, including for failed
    launches. Only image setup may fall back. Never retry a running kernel.
    """
    with ExitStack() as stack:
        shared = None
        if transport != "files" and _supports_memfd(cli):
            try:
                shared = _shared_image(stack, before)
            except OSError:
                if transport == "shared":
                    raise
        if shared is not None:
            fd, data = shared
            report = _run(cli, desc, cubin, mode, extra, timeout,
                          [f"--global-shared-fd={fd}"], (fd,))
        elif transport == "shared":
            raise RuntimeError("shared transport requires Linux memfd seals and --global-shared-fd")
        else:
            tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="semu-image-")))
            initial = tmp / "initial.bin"
            initial.write_bytes(before)
            data, report = execute(cli, desc, cubin, initial, mode, extra, timeout)
        yield data, report


def replay(cli, directory, mode="precise", extra=(), timeout=60):
    """Replay one self-contained case. Compare inputs, outputs and guards."""
    directory = Path(directory)
    desc = Launch.load(directory)
    data, report = execute(cli, desc, directory / "kernel.cubin", directory / "initial.bin",
                           mode, extra, timeout)
    expected = (directory / "expected.bin").read_bytes()
    if len(data) != len(expected):
        raise AssertionError("incorrect global image size")
    if mode == "fast" and desc.fast_fp32:
        data, report["fp32_comparison"] = compare_fp32(desc, expected, data)
    if data != expected:
        scratch = [(off, off + length) for off, length in desc.segments
                   if off >= desc.scratch_start]
        for i, (a, b) in enumerate(zip(data, expected)):
            if a == b or any(lo <= i < hi for lo, hi in scratch):
                continue
            start = i // 4 * 4
            segment = next((f"buffer {k}+{i - lo}" for k, (lo, length) in
                            enumerate(desc.segments) if lo <= i < lo + length),
                           "guard")
            raise AssertionError(f"{segment} at byte {i}, "
                                 f"got {data[start:start+4].hex()}, "
                                 f"want {expected[start:start+4].hex()}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path, help="one saved case or a tree of captured launches")
    parser.add_argument("--cli", type=Path, default=Path("semu/build/cli/semu"))
    parser.add_argument("--mode", choices=("fast", "precise", "mechanism"), action="append",
                        help="repeat to run more than one mode (default precise)")
    parser.add_argument("--backend", choices=("scalar", "simd", "llvm"))
    parser.add_argument("--hazards", choices=("report", "stale", "trap"))
    args = parser.parse_args()
    modes = args.mode or ["precise"]
    if args.backend and "fast" not in modes:
        parser.error("--backend requires --mode fast")
    if args.hazards and "mechanism" not in modes:
        parser.error("--hazards requires --mode mechanism")
    cases = ([args.case] if (args.case / "launch.json").is_file()
             else sorted(path.parent for path in args.case.rglob("launch.json")))
    if not cases:
        parser.error(f"no launch.json under {args.case}")
    count = 0
    for case in cases:
        for mode in modes:
            extra = []
            if args.backend and mode == "fast":
                extra.append(f"--fast-backend={args.backend}")
            if args.hazards and mode == "mechanism":
                extra.append(f"--hazards={args.hazards}")
            try:
                result = replay(args.cli, case, mode, extra)
            except (AssertionError, KeyError, OSError, RuntimeError, ValueError,
                    subprocess.TimeoutExpired) as exc:
                print(f"FAIL {case} {mode} {exc}", file=sys.stderr)
                continue
            if len(cases) == len(modes) == 1:
                print(json.dumps(result, indent=2))
            else:
                detail = result.get("fp32_comparison", {})
                delta = f" max_abs={detail['max_absolute_error']:.7g}" if detail else ""
                print(f"PASS {case.relative_to(args.case)} {mode}{delta}")
            count += 1
    total = len(cases) * len(modes)
    if total != 1:
        print(f"passed={count} failed={total-count}")
    return int(count != total)


if __name__ == "__main__":
    sys.exit(main())

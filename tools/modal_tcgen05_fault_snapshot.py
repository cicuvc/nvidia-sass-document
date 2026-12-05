#!/usr/bin/env python3
"""Run isolated B200 probes for ATEXIT_PC and tcgen05 TMEM snapshots.

Each case runs in a fresh child process and CUDA context.  The child publishes
small stage records into UVA host-pinned memory, so a faulted context can still
leave a concrete stage marker for the parent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import modal


ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests/asm_construct/probe_sm100_tcgen05_fault_snapshot.py"
DATA = ROOT / "notes/sm100/arch/data/tcgen05_fault_snapshot_b200_20261118"

IMAGE = (
    modal.Image.from_registry(
        "nvidia/cuda:12.8.1-devel-ubuntu22.04", add_python="3.11"
    )
    .entrypoint([])
    .add_local_dir(ROOT / "assembler", "/repo/assembler")
    .add_local_file(ROOT / "sm100.json", "/repo/sm100.json")
    .add_local_file(PROBE, "/repo/tests/asm_construct/probe_sm100_tcgen05_fault_snapshot.py")
)
app = modal.App("b200-tcgen05-fault-snapshot", image=IMAGE)


CHILD = r"""
import ctypes
import base64
import json
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "/repo")
import assembler.runner as _ar
from assembler import CudaModule


def cuda_error(code):
    lib = ctypes.CDLL("libcuda.so.1")
    name = ctypes.c_char_p()
    desc = ctypes.c_char_p()
    lib.cuGetErrorName(code, ctypes.byref(name))
    lib.cuGetErrorString(code, ctypes.byref(desc))
    return {
        "code": code,
        "name": name.value.decode() if name.value else None,
        "description": desc.value.decode() if desc.value else None,
    }


def error_code(exc):
    text = str(exc)
    marker = "CUDA error "
    if marker in text:
        try:
            return int(text.split(marker, 1)[1].split()[0])
        except (IndexError, ValueError):
            pass
    return None


cubin_path, function_name, host_size_text, block_size_text = sys.argv[1:5]
host_size = int(host_size_text)
block_size = int(block_size_text)
out = {
    "function": function_name,
    "host_size": host_size,
    "stages": [],
    "launch_ok": False,
    "sync_ok": False,
    "cuda_error": None,
    "host_hex": None,
    "post_fault_device_read": None,
}
host = 0
host_cp = None
mod = None
try:
    out["stages"].append("module_before")
    cuda = ctypes.CDLL("libcuda.so.1")
    CUdevice = ctypes.c_int
    primary = ctypes.c_void_p()
    cuda.cuInit(0)
    cuda.cuDeviceGet.argtypes = [
        ctypes.POINTER(CUdevice), ctypes.c_int,
    ]
    device = CUdevice()
    code = cuda.cuDeviceGet(ctypes.byref(device), 0)
    if code:
        raise RuntimeError(f"CUDA error {code} (cuDeviceGet)")
    cuda.cuDevicePrimaryCtxRetain.argtypes = [
        ctypes.POINTER(ctypes.c_void_p), CUdevice,
    ]
    code = cuda.cuDevicePrimaryCtxRetain(
        ctypes.byref(primary), device)
    if code:
        raise RuntimeError(f"CUDA error {code} (cuDevicePrimaryCtxRetain)")
    cuda.cuCtxSetCurrent.argtypes = [ctypes.c_void_p]
    code = cuda.cuCtxSetCurrent(primary)
    if code:
        raise RuntimeError(f"CUDA error {code} (cuCtxSetCurrent)")
    # Reuse the primary context in the repository runner rather than asking
    # it to create a non-primary context.
    _ar._CTX[0] = primary
    mod = CudaModule(Path(cubin_path).read_bytes())
    out["device"] = mod.device_name
    CUdeviceptr = ctypes.c_uint64
    cuda.cuMemHostAlloc.argtypes = [
        ctypes.POINTER(ctypes.c_void_p), ctypes.c_size_t, ctypes.c_uint,
    ]
    cuda.cuMemHostGetDevicePointer_v2.argtypes = [
        ctypes.POINTER(CUdeviceptr), ctypes.c_void_p, ctypes.c_uint,
    ]
    cuda.cuMemFreeHost.argtypes = [ctypes.c_void_p]
    host_cp = ctypes.c_void_p()
    devptr = CUdeviceptr()
    code = cuda.cuMemHostAlloc(ctypes.byref(host_cp), host_size, 0x3)
    if code:
        raise RuntimeError(f"CUDA error {code} (cuMemHostAlloc)")
    code = cuda.cuMemHostGetDevicePointer_v2(
        ctypes.byref(devptr), host_cp, 0)
    if code:
        raise RuntimeError(f"CUDA error {code} (cuMemHostGetDevicePointer)")
    host = host_cp.value
    device_host = devptr.value
    ctypes.memset(host_cp, 0xA5, host_size)
    out["host_ptr"] = hex(host)
    out["host_device_ptr"] = hex(device_host)
    out["stages"].append("host_alloc")
    mod.launch(
        function_name, grid=(1,), block=(block_size,), args=[device_host])
    out["launch_ok"] = True
    out["stages"].append("launch_ok")
    mod.synchronize()
    out["sync_ok"] = True
    out["stages"].append("sync_ok")
except Exception as exc:
    out["exception"] = str(exc)
    code = error_code(exc)
    if code is not None:
        out["cuda_error"] = cuda_error(code)
    else:
        out["cuda_error"] = {"exception": str(exc)}
finally:
    if host:
        raw = ctypes.string_at(host_cp, host_size)
        out["host_zlib_b64"] = base64.b64encode(
            zlib.compress(raw, 9)).decode()
    if host:
        try:
            code = cuda.cuMemFreeHost(host_cp)
            if code:
                out["host_free_error"] = f"CUDA error {code}"
        except Exception as exc:
            out["host_free_error"] = str(exc)
print(json.dumps(out, separators=(",", ":")))
"""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _run_child(cubin: bytes, function_name: str, host_size: int,
               block_size: int, timeout_s: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="tcgen05-fault-") as td:
        cubin_path = Path(td) / "probe.cubin"
        child_path = Path(td) / "child.py"
        cubin_path.write_bytes(cubin)
        child_path.write_text(CHILD)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-u", str(child_path), str(cubin_path),
                 function_name, str(host_size), str(block_size)],
                cwd="/repo",
                env=dict(os.environ, PYTHONPATH="/repo",
                         ASSEMBLER_ARCH="sm100a"),
                text=True,
                capture_output=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return {
                "returncode": 124,
                "elapsed_ms": elapsed_ms,
                "timeout": True,
                "stdout_tail": (exc.stdout or "")[-2048:],
                "stderr_tail": (exc.stderr or "")[-2048:],
                "parse_ok": False,
            }
        elapsed_ms = int((time.monotonic() - started) * 1000)
        line = next(
            (x for x in reversed(proc.stdout.splitlines()) if x.startswith("{")),
            None,
        )
        if line is None:
            return {
                "returncode": proc.returncode,
                "elapsed_ms": elapsed_ms,
                "stdout_tail": proc.stdout[-2048:],
                "stderr_tail": proc.stderr[-2048:],
                "parse_ok": False,
            }
        parsed = json.loads(line)
        parsed.update(
            returncode=proc.returncode,
            elapsed_ms=elapsed_ms,
            stderr_tail=proc.stderr[-2048:],
            parse_ok=True,
        )
        return parsed


@app.function(gpu="B200", timeout=60)
def run_case(cubin: bytes, function_name: str, host_size: int,
             block_size: int, timeout_s: int = 20) -> dict[str, object]:
    gpu = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,uuid",
            "--format=csv,noheader",
        ],
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    return {
        "gpu": gpu,
        "cubin_sha256": _sha256(cubin),
        "result": _run_child(
            cubin, function_name, host_size, block_size, timeout_s),
    }


def _build(mode: str, td: Path) -> tuple[bytes, str, str]:
    cubin = td / f"{mode}.cubin"
    source_path = td / f"{mode}.sass"
    subprocess.run(
        [
            sys.executable,
            str(PROBE),
            "--mode",
            mode,
            "--output",
            str(cubin),
            "--source-output",
            str(source_path),
        ],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    name = f"tcgen05_fault_{mode.replace('-', '_')}"
    return cubin.read_bytes(), name, source_path.read_text()


def _record(result: dict[str, object], mode: str, cubin: bytes,
            source: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": "tcgen05-fault-snapshot/v1",
        "started_unix": time.time(),
        "mode": mode,
        "host": "Modal B200, CUDA 12.8.1 image",
        "cubin_sha256": _sha256(cubin),
        "source_sha256": _sha256(source.encode()),
        "source": source,
        "result": result,
        "evidence_kind": "measured",
    }
    out = DATA / f"{mode}.json"
    out.write_text(json.dumps(record, indent=2) + "\n")
    (DATA / f"{mode}.cubin").write_bytes(cubin)
    (DATA / f"{mode}.sass").write_text(source)
    print(f"saved {out}")


@app.local_entrypoint()
def main(stage: str = "host-store", timeout_s: int = 20,
         reps: int = 1) -> None:
    modes = {
        "host-store": ("host-store-test", 32),
        "atexit-write": ("write-test", 32),
        "handler-normal": ("handler-normal", 32),
        "valid": ("valid", 128),
        "valid-a-tmem": ("valid-a-tmem", 128),
        "fault-a": ("fault-a", 128),
        "fault-b": ("fault-b", 128),
        "fault-b-a-tmem": ("fault-b-a-tmem", 128),
        "fault-b-far-a-tmem": ("fault-b-far-a-tmem", 128),
        "fault-b-far-a-tmem-handler-fwd": (
            "fault-b-far-a-tmem-handler-fwd", 128),
        "fault-b-far-a-tmem-handler-rev": (
            "fault-b-far-a-tmem-handler-rev", 128),
        "valid-handler": ("valid-handler", 128),
        "fault-a-handler-fwd": ("fault-a-handler-fwd", 128),
        "fault-a-handler-rev": ("fault-a-handler-rev", 128),
        "fault-b-handler-fwd": ("fault-b-handler-fwd", 128),
        "fault-b-handler-rev": ("fault-b-handler-rev", 128),
    }
    if stage == "boundary-smoke":
        selected = [
            "valid",
            "fault-a",
            "fault-b",
            "valid-handler",
            "fault-a-handler-fwd",
            "fault-a-handler-rev",
            "fault-b-handler-fwd",
            "fault-b-handler-rev",
        ]
    elif stage == "boundary-min":
        selected = ["valid", "fault-a", "fault-b"]
    elif stage in modes:
        selected = [stage]
    else:
        raise ValueError(
            f"stage must be boundary-smoke, boundary-min, or {sorted(modes)}")
    if reps < 1:
        raise ValueError("reps must be positive")
    for sample in range(reps):
        for selected_stage in selected:
            mode, block_size = modes[selected_stage]
            with tempfile.TemporaryDirectory(
                    prefix="tcgen05-fault-local-") as td:
                cubin, function_name, source = _build(mode, Path(td))
            result = run_case.remote(
                cubin, function_name, 0x4000, block_size, timeout_s)
            name = selected_stage if reps == 1 else f"{selected_stage}.r{sample}"
            _record(result, name, cubin, source)
            print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

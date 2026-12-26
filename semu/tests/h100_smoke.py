"""Opt-in short H100 differential, invoked with Modal, never run by CTest.

Compile five synthetic Triton workloads locally. Send only the generated
cubins, small input buffers, launch metadata and the CUDA driver adapter to
a single H100 function. The function makes one launch per case, no repeats.
Use a fresh --out directory to retain the actual GPU results for replay.
"""

from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[2]
app = modal.App("semu-h100-smoke", image=modal.Image.debian_slim(), include_source=False)


@app.function(gpu="H100", memory=4096, timeout=40, serialized=True)
def run_samples(payload):
    import ctypes as ct

    cuda = ct.CDLL("libcuda.so.1")

    def call(operation, *args):
        status = getattr(cuda, operation)(*args)
        if status:
            message = ct.c_char_p()
            cuda.cuGetErrorString(status, ct.byref(message))
            raise RuntimeError(f"{operation} returned {status} ({message.value!r})")

    call("cuInit", 0)
    context = ct.c_void_p()
    device = ct.c_int()
    call("cuDeviceGet", ct.byref(device), 0)
    call("cuDevicePrimaryCtxRetain", ct.byref(context), device)
    call("cuCtxSetCurrent", context)
    results = []
    for cubin, name, grid, block, shared, params, initial in payload:
        module, kernel = ct.c_void_p(), ct.c_void_p()
        call("cuModuleLoadData", ct.byref(module), cubin)
        call("cuModuleGetFunction", ct.byref(kernel), module, name.encode())
        base = ct.c_uint64()
        size = ct.c_size_t(len(initial))
        call("cuMemAlloc_v2", ct.byref(base), size)
        try:
            call("cuMemcpyHtoD_v2", base, initial, size)
            args = []
            for pointer, data in params:
                if pointer:
                    offset = int.from_bytes(data, "little")
                    if offset >= len(initial):
                        raise ValueError("unmapped buffer")
                    args.append(ct.c_uint64(base.value + offset if offset else 0))
                else:
                    args.append(ct.create_string_buffer(data, len(data)))
            addresses = (ct.c_void_p * len(args))(*(ct.addressof(arg) for arg in args))
            call("cuLaunchKernel", kernel, *grid, *block, shared, None, addresses, None)
            call("cuCtxSynchronize")
            output = ct.create_string_buffer(len(initial))
            call("cuMemcpyDtoH_v2", output, base, size)
            results.append(output.raw)
        finally:
            call("cuMemFree_v2", base)
            call("cuModuleUnload", module)
    call("cuDevicePrimaryCtxRelease_v2", device)
    return results


@app.local_entrypoint()
def main(out: str, cli: str = "semu/build/cli/semu"):
    import sys
    sys.path.insert(0, str(ROOT))
    from semu.tools.triton_replay import replay
    from semu.tests.h100_reference import prepare_samples

    directory = Path(out)
    directory.mkdir(parents=True, exist_ok=False)
    cases = list(prepare_samples(directory))
    if len(cases) != 5:
        raise RuntimeError("unexpected selection")
    results = run_samples.remote([payload for _, payload in cases])
    failed = 0
    for (case, _), native in zip(cases, results, strict=True):
        expected = case / "expected.bin"
        if not case.name.startswith("dot_") and expected.read_bytes() != native:
            print(f"FAIL {case.name} NumPy vs H100")
            failed += 1
        expected.write_bytes(native)
        for mode in ("precise", "fast", "mechanism"):
            try:
                replay(cli, case, mode)
                print(f"PASS {case.name} {mode} {len(native)} bytes")
            except (AssertionError, RuntimeError) as exc:
                print(f"FAIL {case.name} {mode} {exc}")
                failed += 1
    if failed:
        raise RuntimeError(f"{failed} comparisons failed")

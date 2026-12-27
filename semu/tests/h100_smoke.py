"""Opt-in short H100 differential, invoked with Modal, never run by CTest.

Compile five synthetic Triton workloads locally, pass --tma to select
three single-CTA CUDA tensor-map loads, --sparse for one 128-thread
CTA with 30 sparse WGMMA operations or --sfu for one 320-thread CTA
with 26 MUFU instructions. --barrier runs seven converged B2R controls.
--permute repeats eight one-CTA SM90 register GATHER/SCATTER controls.
--metadata repeats eight one-CTA metadata controls and two sparse MMA chains.
Send only the generated cubins, small input buffers, launch metadata and
the CUDA driver adapter to a single H100 function. The function makes one
launch per case, no repeats.
Use a fresh --out directory to retain the actual GPU results for replay.
"""

from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[2]
app = modal.App("semu-h100-smoke", image=modal.Image.debian_slim(), include_source=False)


@app.function(gpu="H100", memory=4096, timeout=40, serialized=True)
def run_samples(payload, tma=False):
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
            if tma:
                # The first argument points at a tensor map. Its first
                # qword points at the single input row in the same arena.
                desc = int.from_bytes(params[0][1], "little")
                row = int.from_bytes(initial[desc:desc + 8], "little")
                if desc + 128 > len(initial) or row + 128 > len(initial):
                    raise ValueError("unmapped TMA input")
                relocated = (base.value + row).to_bytes(8, "little")
                initial = initial[:desc] + relocated + initial[desc + 8:]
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
            data = output.raw
            if tma:
                if data[desc:desc + 8] != relocated:
                    raise RuntimeError("TMA load modified the descriptor")
                data = data[:desc] + row.to_bytes(8, "little") + data[desc + 8:]
            results.append(data)
        finally:
            call("cuMemFree_v2", base)
            call("cuModuleUnload", module)
    call("cuDevicePrimaryCtxRelease_v2", device)
    return results


@app.local_entrypoint()
def main(out: str, cli: str = "semu/build/cli/semu", tma: bool = False,
         sparse: bool = False, sfu: bool = False, barrier: bool = False,
         permute: bool = False, metadata: bool = False):
    import sys
    sys.path.insert(0, str(ROOT))
    from semu.tools.triton_replay import replay

    if sum((tma, sparse, sfu, barrier, permute, metadata)) > 1:
        raise ValueError("choose one of --tma, --sparse, --sfu, --barrier, --permute or --metadata")
    directory = Path(out)
    directory.mkdir(parents=True, exist_ok=False)
    if tma:
        from semu.tests.tma_float import h100_samples as prepare_samples
        expected_count = 3
    elif sparse:
        from semu.tests.h100_sparse_layout import prepare_samples
        expected_count = 1
    elif sfu:
        from semu.tests.probe_sfu import h100_samples as prepare_samples
        expected_count = 1
    elif barrier:
        from semu.tests.named_barrier import h100_samples as prepare_samples
        expected_count = 7
    elif permute:
        from semu.tests.register_permute import h100_samples as prepare_samples
        expected_count = 8
    elif metadata:
        from semu.tests.sparse_metadata import h100_samples as prepare_samples
        expected_count = 10
    else:
        from semu.tests.h100_reference import prepare_samples
        expected_count = 5
    cases = list(prepare_samples(directory))
    if len(cases) != expected_count:
        raise RuntimeError("unexpected selection")
    if sfu:
        case, payload = cases[0]
        if payload[2:4] != ((1, 1, 1), (320, 1, 1)) or len(payload[-1]) != 110784:
            raise RuntimeError("unexpected SFU probe size")
        replay(cli, case)
        print("The H100 MUFU probe uses a single launch of one CTA with 320 threads")
    if sparse:
        # Validate both compiled forms offline before spending a GPU launch.
        for case in (directory / 'tid', cases[0][0]):
            replay(cli, case)
        payload = cases[0][1]
        if payload[2:4] != ((1, 1, 1), (128, 1, 1)) or len(payload[-1]) != 47424:
            raise RuntimeError("unexpected sparse probe size")
        print("The sparse H100 probe uses one 128-thread CTA, 30 WGMMA operations and 47424 bytes")
    if metadata:
        for case, payload in cases:
            if payload[2] != (1, 1, 1) or len(payload[-1]) > 1 << 19:
                raise RuntimeError("unexpected metadata probe size")
            replay(cli, case, "mechanism", ["--hazards=trap"])
    results = run_samples.remote([payload for _, payload in cases], tma)
    failed = 0
    for (case, _), native in zip(cases, results, strict=True):
        label = case.relative_to(directory) if permute or metadata else case.name
        expected = case / "expected.bin"
        if not case.name.startswith("dot_") and expected.read_bytes() != native:
            print(f"FAIL {label} reference vs H100")
            failed += 1
        expected.write_bytes(native)
        for mode in ("precise", "fast", "mechanism"):
            try:
                replay(cli, case, mode)
                print(f"PASS {label} {mode} {len(native)} bytes")
            except (AssertionError, RuntimeError) as exc:
                print(f"FAIL {label} {mode} {exc}")
                failed += 1
    if failed:
        raise RuntimeError(f"{failed} comparisons failed")

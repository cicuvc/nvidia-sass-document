"""Run the SM90 radix probes. Submit generated cubins and synthetic inputs only."""

from pathlib import Path
import json
import zlib
import modal

ROOT = Path(__file__).resolve().parents[1]
app = modal.App(
    "h100-binary-radix", image=modal.Image.debian_slim(), include_source=False
)


@app.function(gpu="H100", memory=4096, timeout=180, serialized=True)
def measure(compressed_cases):
    import json
    import zlib
    import subprocess
    import tempfile
    import sys
    import pickle

    worker = """
import ctypes as ct
import sys, struct, pickle, traceback

cases = pickle.load(sys.stdin.buffer)
cuda = ct.CDLL("libcuda.so.1")


def call(op, *args):
    err = getattr(cuda, op)(*args)
    if err:
        msg = ct.c_char_p()
        cuda.cuGetErrorString(err, ct.byref(msg))
        raise RuntimeError(f"{op} returned {err}: {msg.value!r}")


call("cuInit", 0)
ctx = ct.c_void_p()
call("cuDevicePrimaryCtxRetain", ct.byref(ctx), 0)
call("cuCtxSetCurrent", ctx)
name = ct.create_string_buffer(128)
call("cuDeviceGetName", name, 128, 0)
for label, cubin, func, threads, buffers, repeats in cases:
    try:
        mod, fn = ct.c_void_p(), ct.c_void_p()
        call("cuModuleLoadData", ct.byref(mod), cubin)
        call("cuModuleGetFunction", ct.byref(fn), mod, func.encode())
        args = []
        for buf in buffers:
            p = ct.c_uint64()
            call("cuMemAlloc_v2", ct.byref(p), ct.c_size_t(len(buf)))
            args.append(p)
            call("cuMemcpyHtoD_v2", p, buf, ct.c_size_t(len(buf)))
        params = (ct.c_void_p * len(args))(*(ct.addressof(p) for p in args))
        dest = ct.create_string_buffer(len(buffers[0]))
        samples = []
        for i in range(abs(repeats)):
            call("cuLaunchKernel", fn, 1, 1, 1, threads, 1, 1, 0, None, params, None)
            call("cuCtxSynchronize")
            call("cuMemcpyDtoH_v2", dest, args[0], ct.c_size_t(len(dest)))
            raw = dest.raw
            if repeats < 0:
                samples.append(raw.hex())
            if repeats > 1:
                samples.append(
                    [
                        struct.unpack_from("<QQQQ", raw, t * 32)
                        for t in range(0, threads, 32)
                    ]
                )
        for p in args:
            call("cuMemFree_v2", p)
        call("cuModuleUnload", mod)
        result = dict(device=name.value.decode(), samples=samples, output=raw.hex())
    except Exception:
        result = dict(error=traceback.format_exc())
    pickle.dump(result, sys.stdout.buffer)
    sys.stdout.flush()
    if "error" in result:
        break
"""
    import io

    cases = pickle.loads(zlib.decompress(compressed_cases))
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        # An asynchronous CUDA fault may invalidate the entire context.
        # Keep finished cases and give the remaining ones a fresh process.
        while cases:
            try:
                pr = subprocess.run(
                    [sys.executable, "-c", worker],
                    cwd=tmp,
                    input=pickle.dumps(cases),
                    capture_output=True,
                    timeout=25,
                )
                stream = io.BytesIO(pr.stdout)
                while stream.tell() < len(pr.stdout):
                    results[cases[0][0]] = pickle.load(stream)
                    cases = cases[1:]
                if pr.returncode and cases:
                    results[cases[0][0]] = dict(
                        error=pr.stderr.decode() or str(pr.returncode)
                    )
                    cases = cases[1:]
            except subprocess.TimeoutExpired:
                results[cases[0][0]] = dict(error="worker timeout")
                cases = cases[1:]
    return zlib.compress(json.dumps(results).encode())


def inputs(folder):
    for path in sorted(folder.glob("*/launch.json")):
        d = path.parent
        spec = json.loads(path.read_text())
        raw = (d / "initial.bin").read_bytes()
        yield (
            d.name,
            (d / "kernel.cubin").read_bytes(),
            spec["kernel"],
            spec["block"][0],
            [raw[x : x + n] for x, n in spec["segments"]],
            1,
        )


@app.local_entrypoint()
def main(folder: str, suite: str = "functional", copies: int = 1):
    import sys

    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tests/asm_construct"))
    from probe_h100_radix import timings, encoded, baseline, cdf, report
    from probe_h100_bmma_reuse import (
        cases as reuse,
        report as reuse_report,
        schedule_cases,
        sweep,
    )

    path = Path(folder)
    if (path / "h100.json").exists() or copies < 1:
        raise ValueError("Use a fresh directory and positive number of copies")
    if suite == "functional":
        cases = [(*c[:-1], -copies if copies > 1 else 1) for c in inputs(path)]
    else:
        generators = {
            "timing": timings,
            "bm": lambda d: timings(d, sweep=True),
            "encode": encoded,
            "base": baseline,
            "cdf": cdf,
            "reuse": reuse,
            "schedule": schedule_cases,
            "sweep": sweep,
        }
        if suite not in generators or copies != 1:
            raise ValueError(
                "Use timing/bm/encode/base/cdf/reuse/schedule/sweep. Only functional accepts --copies"
            )
        cases = list(generators[suite](path))
    if not cases:
        raise ValueError("No replay folders found")
    print(f"Running {len(cases)} cases")
    import pickle

    results = json.loads(
        zlib.decompress(measure.remote(zlib.compress(pickle.dumps(cases))))
    )
    (path / "h100.json").write_text(json.dumps(results))
    (reuse_report if suite in ("reuse", "schedule", "sweep") else report)(path)

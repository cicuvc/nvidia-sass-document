# Testing semu with Triton and Gluon

Three tools answer different questions. Pick the source of expected results
before interpreting a replay.

| Tool | Expected results | Requires a GPU |
|---|---|---|
| [triton_check.py](../tools/triton_check.py) | Per-case host reference | No |
| [pytest_offline](../tools/pytest_offline.py) | Original pytest assertions on the simulator's output. Saved images contain the simulator's own bytes | No |
| [pytest_capture](../tools/pytest_capture.py) | Device memory after a real launch | Yes, during capture only |

## Offline quick start

Run from the repository root. Use a Python environment with Triton 3.7.1,
NumPy, PyTorch and pytest. Triton's CUDA backend needs a ptxas that supports
the requested target. The examples below hide CUDA devices. Use a Release
build for larger kernels.

```bash
export CUDA_VISIBLE_DEVICES="" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
SEMU="$PWD/semu/build-rel/cli/semu"
OUT=$(mktemp -d)
python3 semu/tools/triton_check.py --cli "$SEMU" --arch 100 --case affine --keep "$OUT"
python3 semu/tools/triton_replay.py --cli "$SEMU" \
  --mode precise --mode fast --mode mechanism "$OUT/sm100/affine"
```

The first command compiles a CUDA kernel and compares all three modes against
the reference. The second replays the saved launch. The replay tool only needs
the Python standard library, the case directory and the simulator. Use
`--mode fast --backend llvm` with an LLVM-enabled build and
`--mode mechanism --hazards trap` to stop at a modeled issue hazard.

## Existing pytest kernels

```bash
python3 -m pytest -q -p semu.tools.pytest_offline \
  --semu-target=sm90 --semu-bin="$SEMU" --semu-map-cuda --semu-pointer-tables \
  --semu-dump="$OUT/pytest" semu/tests/triton_offline.py
```

The plugin installs a synchronous Triton launch driver for a virtual CUDA
target. It obtains the launch ABI from PTX and cubin metadata, preserves
aliased host storages, redirects the device fixture to CPU and copies back
the executed image. `--semu-map-cuda` additionally handles explicit PyTorch
device arguments in tests. The driver retains Triton's launch resource
checks. Tests of driver pointer rejection, pinned memory, asynchronous
streams or device timing need a real CUDA runtime.

Use `TRITON_SRC` for the root of a matching Triton source checkout. Start
with a selection and keep the upstream numerical comparisons intact.

```bash
TRITON_SRC="$PWD/../triton-3.7.1"
T="$TRITON_SRC/python/test"
opts=(-p semu.tools.pytest_offline --semu-bin="$SEMU" --semu-map-cuda --device=cpu)
python3 -m pytest -q "${opts[@]}" --semu-target=sm120 \
  "$T/unit/language/test_core.py" -k test_where
python3 -m pytest -q "${opts[@]}" --semu-target=sm100 \
  --semu-instruction-limit=50000000 --semu-workers=5 --semu-timeout=360 \
  "$T/unit/language/test_tensor_descriptor.py" -k 'not 8192-8192-8192'
python3 -m pytest -q "${opts[@]}" -p semu.tools.pytest_gluon \
  --semu-target=sm100 --semu-gluon-matrix --semu-execution=fast \
  --semu-workers=3 --semu-timeout=240 --semu-instruction-limit=10000000 \
  "$T/gluon/test_core.py"
```

The descriptor selector excludes the eight large 8192³ GEMMs on SM100.
Those cases need a larger instruction budget and significant time for both
the emulator and the PyTorch host reference. The [Gluon selector](../tools/pytest_gluon.py)
chooses one- and two-CTA matrix cases by actual test parameters.
`--semu-gluon-cluster16` selects larger clusters on SM90 or SM100.

To include the eight large descriptor cases separately, use a release build
and allow time for both the kernel and CPU reference. One run on SM100's
offline target took about two hours with one host reference thread.

```bash
python3 -m pytest -q "${opts[@]}" --semu-target=sm100 \
  --semu-execution=fast --semu-workers=8 --semu-timeout=3600 \
  --semu-instruction-limit=10000000000 "$T/unit/language/test_tensor_descriptor.py" \
  -k 'test_mxfp8_mxfp4_matmul_tma and 8192-8192-8192'
```

Triton 3.7.1 aborts the SM120 `test_batched_mxfp` lowering in
`TritonGPUAccelerateMatmul`. Its 3-D scale tensors reach the 2-D SM120
scale layout and trigger `ctaLayout.getNumOutDims() == rank` before PTX
generation. The separate [2-D control](../tests/triton_batched_mxfp.py)
loops over the batch in each CTA and checks all 36 size, stage and warp
combinations. It checks native block-scaled PTX and compares to a CPU FP32
product using explicit E8M0 scales. The small case uses exactly representable
products and sums. CTest runs that case on both SM100 and SM120.

```bash
python3 -m pytest -q -p semu.tools.pytest_offline --semu-bin="$SEMU" \
  --semu-target=sm120 --semu-execution=fast --semu-workers=8 \
  --semu-instruction-limit=4800000000 --semu-timeout=1200 \
  semu/tests/triton_batched_mxfp.py
```

### Repeating the CPU runs at the multi-architecture milestone

Use the same `opts`, `SEMU` and `T` as above. The full SM90 conversion
suite took about 46 minutes on the development machine. The offline plugin
packs host tensors as simulated memory. The two `test_pointer_arguments`
assertions about CUDA driver behavior require a different environment.
The first command retains both in the report.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for sm in sm90 sm100 sm120; do
  python3 -m pytest -q "${opts[@]}" --semu-target="$sm" \
    --semu-instruction-limit=5000000 "$T/unit/language/test_core.py" \
    -k 'not test_load_store_same_ptr'
  python3 -m pytest -q "${opts[@]}" --semu-target="$sm" \
    --semu-execution=fast --semu-workers=8 "$T/unit/language/test_core.py" \
    -k test_load_store_same_ptr
done

# Linux shared memory transport. Select sm100 or sm120 for the deferred runs.
python3 -m pytest -q "${opts[@]}" --semu-target=sm90 \
  --semu-execution=fast --semu-transport=shared --semu-workers=6 \
  --semu-instruction-limit=1900000000 --semu-timeout=300 \
  "$T/unit/language/test_conversions.py"
```

See the [milestone record](../../SIM_PLAN.md#多架构里程碑-m1) for the
original assertion results, resource failures and hardware checks.

## Driver options

- `--semu-pointer-tables` recognizes a read-only 1-D CPU `torch.int64` tensor
  built with `torch.tensor([tensor.data_ptr(), ...])`. All nonzero entries
  must come from CPU tensor storage observed while the mode was active.
  Sliced tables, nulls, repeated pointers and offsets into shared storage
  are supported. Writes to the pointees are copied back once per allocation.
  The saved table uses simulated addresses. The original host table keeps
  its addresses, and modifying a registered table raises an error.
  Arbitrary integers, address arithmetic and NumPy pointer buffers are
  outside this convention.
- `--semu-execution` defaults to `precise`. Use `fast` with `--semu-backend`
  or `mechanism` with `--semu-trap`. Race reports are separate from traps.
- `--semu-sm-count` controls the target device size visible to upstream grid
  calculations. `--semu-workers` requests CPU threads within each launch.
- `--semu-timeout` limits the duration of one simulator process.
  `--semu-instruction-limit` limits simulated warp instructions.
- Track compile failures, resource rejections, skips, assertions about the
  generated PTX and numerical mismatches separately. For a numerical
  discrepancy, use the same cubin and input bytes for an independent check.

## Warp specialization

Triton 3.7.1 leaves the BLAS reference unset on a CPU host.
[`pytest_warp_specialization`](../tools/pytest_warp_specialization.py) opts
into a CPU `A.float() @ B.float().T` reference cast to the requested output
type in that module. The original assertions still check the numerical
result and the generated TTGIR. This comparison does not measure cuBLAS
rounding. The grouped GEMM tests use their own PyTorch reference and pass
arrays of pointers to the kernel.

```bash
ws=("$T/unit/language/test_warp_specialization.py" -p semu.tools.pytest_warp_specialization
    --semu-execution=fast --semu-workers=4 --semu-sm-count=8
    --semu-timeout=480 --semu-instruction-limit=100000000)
for sm in sm90 sm100; do
  python3 -m pytest -q "${opts[@]}" "${ws[@]}" --semu-target="$sm" \
    -k '(32-32-32 or basic_ir or tmem_ir or warpgroup_reduction) and not consan'
done
python3 -m pytest -q "${opts[@]}" "${ws[@]}" --semu-target=sm100 \
  --semu-pointer-tables -k 'test_grouped_gemm and not (8192 or 4096 or 2048 or 1024)'
for sm in sm90 sm100; do
  python3 -m pytest -q "${opts[@]}" "${ws[@]}" --semu-target="$sm" \
    --semu-instruction-limit=1800000000 -k consan
done
```

## Passing host storage to semu

On Linux the offline driver can put the guarded image into an anonymous
memory file shared with the CLI. The CLI reads and updates that mapping
directly. The parent retains a separate input snapshot. It checks every
guard and read-only pointer table before restoring any host tensor.
The file is private to that launch and closed when restoration finishes.
The same alias handling, timeouts and dump format apply to both transports.

| Pytest option | Behavior |
|---|---|
| `--semu-transport=auto` (default) | Use shared memory when available. Fall back to files if setup is unavailable. |
| `--semu-transport=shared` | Require Linux memfd support and a matching semu CLI. |
| `--semu-transport=files` | Write the initial image and read the resulting file. |

Direct CLI users can pass `run --global-shared-fd=N` with an inherited
read/write memfd. Apply `F_SEAL_GROW | F_SEAL_SHRINK` before calling semu
and provide a nonempty image. Supply this option on its own without
`--global`, `--global-file` or `--global-out`. Treat a failed run's contents
as partially modified. The driver never retries an execution failure.

## What a case contains

`kernel.cubin` and `launch.json` identify the kernel, launch dimensions and
argument bytes. `initial.bin` and `expected.bin` hold the memory image with
guard regions. Global pointers are byte offsets in that image. Replay compares
the non-scratch buffers and guards byte for byte. A case can explicitly mark
FP32 regions for tolerant comparison in fast mode. The tool reports the first
unexpected byte by buffer and offset.

Use a new or empty directory for `--semu-dump`. Each launch receives a numbered
subdirectory. Its `origin.json` records the simulator as producer. Inputs are
saved before execution to aid fault diagnosis. A failed launch can lack
`expected.bin`, and a successful launch may have been followed by a failing
pytest assertion. Replaying a simulator dump checks reproducibility across
builds or modes. Only the original pytest assertion checks the upstream
reference.

### Diagnosing the SM100 scatter pipeline

Triton 3.7.1 compares this persistent kernel against a PyTorch half GEMM.
Cancellation can exceed the upstream tolerance. Keep that failure visible.
The following second command checks the saved output and both fresh replays
against an independent NumPy model of each K=16 accumulator update, followed
by one conversion to half. It uses the original inputs and cubin, with a
temporary expected image. It leaves the dump and upstream test untouched.

```bash
D=$(mktemp -d)
python3 -m pytest -q "${opts[@]}" --semu-target=sm100 \
  --semu-instruction-limit=100000000 --semu-dump="$D" \
  "$T/unit/language/test_pipeliner.py" -k test_scatter_pipeline
python3 semu/tests/matrix_scatter.py "$D/000001" --cli "$SEMU" \
  --mode precise --mode mechanism
```

One 1024³ offline run had 256 values outside PyTorch's tolerance. All
1,048,576 half encodings agreed with the accumulator model. Hardware
agreement for this SM100 case remains unverified.

## Small native captures

In a separate shell with an available GPU, select a **small** serial test.
The plugin copies full tensor storages before and after each launch. Keep
captures local and use only nonsensitive inputs. Capturing large suites
can consume substantial disk space and device time.

```bash
CASES=$(mktemp -d)
python3 -m pytest -q -p semu.tools.pytest_capture --semu-out="$CASES" \
  tests/triton/test_masked_add.py
python3 semu/tools/triton_replay.py --cli semu/build-rel/cli/semu \
  --mode precise "$CASES"
```

Keep native captures separate from offline dumps. For bit comparisons record
the GPU, compiler version, target, input generation and kernel configuration.
Consult the [matrix evidence](MATRIX.md) for the validated shapes and
rounding boundaries.

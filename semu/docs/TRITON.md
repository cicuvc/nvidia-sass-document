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
  --semu-target=sm90 --semu-bin="$SEMU" --semu-map-cuda \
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

## Driver options

- `--semu-execution` defaults to `precise`. Use `fast` with `--semu-backend`
  or `mechanism` with `--semu-trap`. Race reports are separate from traps.
- `--semu-sm-count` controls the target device size visible to upstream grid
  calculations. `--semu-workers` requests CPU threads within each launch.
- `--semu-timeout` limits the duration of one simulator process.
  `--semu-instruction-limit` limits simulated warp instructions.
- Track compile failures, resource rejections, skips, assertions about the
  generated PTX and numerical mismatches separately. For a numerical
  discrepancy, use the same cubin and input bytes for an independent check.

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

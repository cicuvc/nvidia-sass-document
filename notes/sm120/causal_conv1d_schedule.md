# causal-conv1d forward/backward rescheduling validation

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** high
**Last verified:** 2026-12-08
**Probe:** [`tests/causal_conv1d_custom_cubin.cu`](../../tests/causal_conv1d_custom_cubin.cu)
**Open items:** see below
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement execution plus CPU FP32 convolution reference

## Conclusion

A channel-first width-4 fp16 causal-convolution forward/backward pair from Tri
Dao's `causal-conv1d` can be compiled to sm_120 cubins and rescheduled by the
completion-event solver without supplied control words or scoreboard numbers.
Forward output, dx, dweight and dbias are bit-identical to native over four
repeated launches.

Source:

- repository: `https://github.com/Dao-AILab/causal-conv1d.git`;
- commit: `cd81f0413cad2fc1e6f17e785ac39f59aae690cd`;
- files: `csrc/causal_conv1d_fwd.cu`, `csrc/causal_conv1d_bwd.cu`.

## Selected kernels

Forward:

```text
causal_conv1d_fwd_kernel<
  Causal_conv1d_fwd_kernel_traits<
    128, 4, true, c10::Half, float>>
```

Backward:

```text
causal_conv1d_bwd_kernel<
  Causal_conv1d_bwd_kernel_traits<
    128, 4, false, true, c10::Half, float>,
  deterministic=false>
```

The selected shape:

```text
batch=1 dim=64 seqlen=128 width=4
input/output fp16, weight/bias float
silu_activation=false
channel-first contiguous layout
vector load/store path, seqlen divisible by 8
```

Both kernels use 128 threads. The forward grid is `(batch, dim) = (1, 64)`;
the backward grid is the same. A conservative 8192-byte dynamic shared-memory
allocation is used for both launches.

## Prerequisite fixes

### MUFU QNAN lifting

The forward source contains both the runtime Silu branch and its division slow
path even though the selected parameters set Silu false at runtime. The SASS
includes:

```sass
MUFU.RSQ R8, -QNAN
```

cuobjdump prints the 32-bit FP immediate in bits `[63:32]` as `-QNAN`.
`sassdbg.lift` previously normalized this spelling only for `FSEL`. It now
applies the same raw-immediate conversion to `MUFU`, producing the exact
`0fffc00000` operand. No instruction substitution is involved.

### FCHK scheduling

The forward kernel contains eight `FCHK.DIVIDE` predicate writers. `FCHK` is
already documented and silicon-tested as a decoupled MIO instruction that
writes a predicate through a scoreboard; it is now included in the automatic
scheduling supported set.

## Scheduling result

Forward:

- 472 SASS instructions;
- 51 native A/B/C reuse operands;
- reuse planner adds 11;
- 289 control words changed;
- all non-control words remain bit-exact.

Backward:

- 384 SASS instructions;
- 54 native A/B/C reuse operands;
- reuse planner adds 9;
- 267 control words changed;
- all non-control words remain bit-exact.

## Runtime validation

- native and replacement forward output are bit-identical;
- native and replacement dx are bit-identical;
- native and replacement dweight are bit-identical;
- native and replacement dbias are bit-identical;
- four repeated native/replacement launches pass;
- against a CPU FP32 reference:
  - max y error `6.10352e-05`;
  - max dx error `7.62939e-06`;
  - max dweight error `2.86102e-06`;
  - max dbias error `2.38419e-07`;
- compute-sanitizer memcheck reports zero errors.

## Reproduction

Compile the selected source translation unit to sm_120 cubins:

```bash
nvcc -std=c++17 -O3 -cubin causal_conv1d_fwd.cu \
  -o causal_conv1d_fwd.sm_120.cubin \
  -gencode arch=compute_120,code=sm_120 --expt-relaxed-constexpr \
  -I csrc -I "$TORCH_INCLUDE" -I "$TORCH_INCLUDE/torch/csrc/api/include" \
  -I /usr/local/cuda-13.4/include \
  -I /usr/local/cuda-13.4/targets/x86_64-linux/include/cccl
```

Use the same command for `causal_conv1d_bwd.cu`.

Reschedule:

```bash
python3 tests/asm_construct/probe_causal_conv1d.py fwd \
  causal_conv1d_fwd.sm_120.cubin causal_conv1d_fwd.rescheduled.sm_120.cubin
python3 tests/asm_construct/probe_causal_conv1d.py bwd \
  causal_conv1d_bwd.sm_120.cubin causal_conv1d_bwd.rescheduled.sm_120.cubin
```

Build and run the runtime harness:

```bash
nvcc -std=c++17 -O2 tests/causal_conv1d_custom_cubin.cu \
  -o /tmp/causal_conv1d_custom_cubin \
  -I "$CAUSAL_CONV1D_SRC/csrc" \
  -I /usr/local/cuda-13.4/include \
  -I /usr/local/cuda-13.4/targets/x86_64-linux/include/cccl -lcuda

/tmp/causal_conv1d_custom_cubin \
  causal_conv1d_fwd.sm_120.cubin causal_conv1d_fwd.rescheduled.sm_120.cubin \
  causal_conv1d_bwd.sm_120.cubin causal_conv1d_bwd.rescheduled.sm_120.cubin
```

## Open items

- Only width 4, seqlen 128, `silu_activation=false`, channel-first layout is
  covered.
- Widths 2/3, non-vector tails, channel-last layout, Silu activation,
  initial/final states, varlen `seq_idx`, and deterministic accumulation are
  untested.
- The update kernel was not probed.
- Performance was not measured.

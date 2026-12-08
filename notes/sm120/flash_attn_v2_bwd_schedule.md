# FlashAttention v2 backward rescheduling validation

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** high
**Last verified:** 2026-12-08
**Probe:** [`tests/flash_attn_v2_bwd_custom_cubin.cu`](../../tests/flash_attn_v2_bwd_custom_cubin.cu)
**Open items:** see below
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement execution plus CPU FP32 backward reference

## Conclusion

A fixed FlashAttention v2 backward main-loop kernel extracted from the
published sm_120 fatbin can be rescheduled by the completion-event solver.
The replacement dQ, dK and dV outputs are bit-identical to native in four
repeated launches and agree with an FP32 backward reference to a few fp16
ULPs.

Source:

- FlashAttention tag `v2.8.3`;
- commit `060c9188beec3a8b62b33a3bfa6d5d2d44975fab`;
- extracted sm_120 ELF:
  `flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.80.sm_120.cubin`.

## Selected kernel

```text
flash_bwd_dq_dk_dv_loop_seqk_parallel_kernel<
  Flash_bwd_kernel_traits<
    64, 64, 128, 8, 2, 4, 4, true, false, cutlass::half_t>,
  Is_dropout=0,
  Is_causal=0,
  Is_local=0,
  Has_alibi=0,
  Is_even_MN=1,
  Is_even_K=1,
  Is_softcap=0
>
```

This is the fp16, non-causal, full-Tile-MN/Tile-K path. It uses one
`flash_bwd_dq_dk_dv_loop_seqk_parallel_kernel` CTA for the selected shape and
the native `flash_bwd_convert_dq_kernel` to convert the FP32 dQ accumulator
to fp16.

Test configuration:

```text
batch=1 heads=1 seqlen_q=128 seqlen_k=128 head_dim=64
fp16 Q/K/V/O/dO, non-causal, no dropout
scale=1/sqrt(64)
main grid=(1,1,1), block=256, dynamic smem=73728
convert dQ grid=(2,1,1), block=256, dynamic smem=8192
```

The harness supplies forward-equivalent LSE, O and `D=sum(dO*O)` explicitly,
so the main backward kernel is tested without running the native forward or
`dot_do_o` kernels.

## Scheduling result

- 1280 SASS instructions;
- 154 native A/B/C reuse operands;
- reuse planner adds 5 operands;
- 939 control words changed;
- every non-control instruction word remains bit-exact;
- the kernel has no direct requirement on a particular control wording.

Preparing the backward kernel required adding `REDG` to the automatic
scheduling supported set. `REDG` is already modeled as an MIO-pipe,
fire-and-forget global atomic reduction with no result register and no write
scoreboard.

The selected kernel contains 16 `REDG.E.ADD.F32.FTZ.RN.STRONG.GPU`
instructions. The native schedule uses:

```text
stall=8: 14
stall=1:  2
```

The automatic schedule uses:

```text
stall=2: 14
stall=1:  2
```

The replacement still produces bit-identical output. Therefore the common
native `stall=8` is not a hard per-instruction `MIN_WAIT_NEEDED=8` rule for
this path; the configured `MIN_WAIT_NEEDED=1` plus normal pipe/dependency
constraints is sufficient here. Other `REDG` forms and longer dependency
chains remain to be measured.

## Runtime validation

- native and replacement dQ are bit-identical;
- native and replacement dK are bit-identical;
- native and replacement dV are bit-identical;
- four repeated native/replacement launches pass;
- against a CPU FP32 backward reference:
  - max dQ error `3.05176e-05`;
  - max dK error `3.05176e-05`;
  - max dV error `0.00012207`;
- compute-sanitizer memcheck reports zero errors.

The dQ comparison includes the native `flash_bwd_convert_dq_kernel`; only the
main backward-loop kernel has regenerated controls. This is intentional for
the first backward probe and isolates the 1280-instruction main kernel.

## ABI note

The installed wheel was compiled with a `torch::PhiloxCudaState` eight bytes
larger than the local torch headers. The cubin KPARAM size is `0x288`, while
the locally declared `flash::Flash_bwd_params` is `0x280`.

The harness creates a `0x288` ABI buffer, copies the local structure around
the Philox field, inserts the expected eight-byte gap, and passes that buffer
to `cuLaunchKernel`. This is a host-ABI compatibility adjustment and does not
alter the tested SASS.

## Reproduction

Reschedule:

```bash
python3 tests/asm_construct/probe_flash_attn_v2_bwd.py \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.80.sm_120.cubin \
  fa2-bwd64x128-noncausal-rescheduled.cubin
```

Compile the host harness against the matching FlashAttention checkout, CUDA
13.4 and the local torch headers:

```bash
nvcc -std=c++17 -O2 -DFLASH_NAMESPACE=flash \
  tests/flash_attn_v2_bwd_custom_cubin.cu \
  -o /tmp/flash_attn_v2_bwd_custom_cubin \
  -I$FA_SRC/csrc/flash_attn/src \
  -I$FA_SRC/csrc/cutlass/include \
  -I$FA_SRC/csrc/cutlass/tools/util/include \
  -I$TORCH_INCLUDE -I$TORCH_INCLUDE/torch/csrc/api/include \
  -I/usr/local/cuda-13.4/include \
  -I/usr/local/cuda-13.4/targets/x86_64-linux/include/cccl \
  -lcuda
```

Run:

```bash
/tmp/flash_attn_v2_bwd_custom_cubin \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.80.sm_120.cubin \
  fa2-bwd64x128-noncausal-rescheduled.cubin
```

## Open items

- Only one non-causal, even-shape fp16 backward specialization is covered.
- Causal masking, dropout, local attention, alibi, softcap, varlen and other
  head dimensions are untested.
- The native `dot_do_o` and `convert_dq` kernels were not rescheduled.
- Other `REDG` variants and their MIO spacing/dependency rules remain to be
  measured.
- Performance was not measured.

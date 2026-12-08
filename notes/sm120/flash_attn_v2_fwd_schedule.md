# FlashAttention v2 forward rescheduling validation

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** high
**Last verified:** 2026-12-08
**Probe:** [`tests/flash_attn_v2_fwd_custom_cubin.cu`](../../tests/flash_attn_v2_fwd_custom_cubin.cu)
**Open items:** see below
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement execution plus CPU attention reference

## Conclusion

A fixed FlashAttention v2 forward kernel extracted from the published sm_120
fatbin can be rescheduled by the completion-event solver without supplied
scoreboard numbers or forced control words. The replacement is bit-identical
to native and agrees with a CPU FP32 causal-attention reference.

Source:

- FlashAttention tag `v2.8.3`;
- commit `060c9188beec3a8b62b33a3bfa6d5d2d44975fab`;
- installed wheel `2.8.3+cu130torch2.13`;
- extracted sm_120 ELF:
  `flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.172.sm_120.cubin`.

## Selected kernel

```text
flash_fwd_kernel<
  Flash_fwd_kernel_traits<64, 128, 64, 4, false, false, cutlass::half_t>,
  Is_dropout=1,
  Is_causal=1,
  Is_local=0,
  Has_alibi=0,
  Is_even_MN=1,
  Is_even_K=1,
  Is_softcap=0,
  Return_softmax=0
>
```

The dropout specialization is used because it has the `EvenMN/EvenK` path that
eliminates the OOB fill `STS` branches. Runtime dropout keep probability is set
to 1.0; a valid two-word RNG state buffer is still supplied because the
specialization stores RNG state.

Test configuration:

```text
batch=1 heads=1 seqlen_q=128 seqlen_k=128 head_dim=64
fp16 Q/K/V/O, causal, no dropout, scale=1/sqrt(64)
```

## Scheduling result

- 3968 SASS instructions;
- 526 native A/B/C reuse operands;
- reuse planner adds 35 operands;
- 2140 control words changed;
- all non-control bits round-trip exactly;
- kernel has no indirect transfer.

FlashAttention required adding the existing isolated `HSET2` form to the
automatic scheduling profile.

## Runtime validation

- native and replacement O are bit-identical;
- native and replacement softmax LSE are bit-identical;
- against the CPU FP32 reference:
  - max O error `0.000488281` (one fp16 ULP at the checked magnitudes);
  - max LSE error `9.53674e-07`;
- 8/8 repeated launches pass;
- compute-sanitizer memcheck reports zero errors.

The noncausal fp16 specialization in ELF 176 uses traits `<64,128,128,4>`
with all eight kernel flags false. At sequence length 193 both the Q and K
dimensions end in a partial tile. Its 4,480 instructions rescheduled with
3,005 changed controls. O and softmax LSE matched native byte for byte in
8/8 launches. Maximum absolute errors against the CPU reference were
0.0000610352 and 0.000000953674 respectively. Memcheck reported zero errors
for each specialization. These runs use the same random inputs on each repeat.

Both kernels dedicate SB0 to copy commits (seven causal, five noncausal).
Neither has an ordinary native wait on that counter. The scheduler retains
the original DEPBAR thresholds. Shared loads and zero-fill stores no longer
introduce extra drains. The separate two-tile CFG regression exercises
`LE 1; LDS tile0; LE 0; LDS tile1` with distinct input values. Holding the
rest of its schedule fixed, stall 1 after each DEPBAR gave stale shared
values. Applying the target's DEPBAR dispatch interval of 4 passed for both
tiles. The claim-to-operand interval remains 1 cycle.
[Two-tile regression](../../tests/asm_construct/test_cfg_schedule.py)

## Reproduction

Clone source and submodules:

```bash
git clone --depth 1 --branch v2.8.3 \
  https://github.com/Dao-AILab/flash-attention.git
git -C flash-attention submodule update --init --recursive
```

Extract sm_120 ELFs from the installed fatbin:

```bash
mkdir fa2-elf
cd fa2-elf
cuobjdump -xelf all \
  $CONDA_PREFIX/lib/python3.12/site-packages/flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.so
```

Reschedule:

```bash
python3 tests/asm_construct/probe_flash_attn_v2_fwd.py \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.172.sm_120.cubin \
  fa2-fwd64-causal-rescheduled.cubin
```

Run native/replacement comparison:

```bash
/tmp/flash_attn_v2_fwd_custom_cubin \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.172.sm_120.cubin \
  fa2-fwd64-causal-rescheduled.cubin
```

For the noncausal case select the matching specialization in ELF 176 and
pass `--noncausal` to the runtime harness.

```bash
python3 tests/asm_construct/probe_flash_attn_v2_fwd.py \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.176.sm_120.cubin \
  fa2-fwd64-noncausal.cubin --symbol 'Li128ELi128ELi4ES3_EELb0ELb0ELb0ELb0ELb0ELb0ELb0ELb0EEE'
/tmp/flash_attn_v2_fwd_custom_cubin \
  flash_attn_2_cuda.cpython-312-x86_64-linux-gnu.176.sm_120.cubin \
  fa2-fwd64-noncausal.cubin --noncausal
```

## Open items

- Other head dimensions/templates and split-KV forward kernels are untested.
- Performance was not measured.

# CUTLASS 79a NVFP4 rescheduling validation

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-12-07  
**Probe:** [`tests/cutlass_79a_custom_cubin.cu`](../../tests/cutlass_79a_custom_cubin.cu) on RTX 5090 (GB202, sm_120)  
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement cubin execution and CUTLASS host reference

## Conclusion

CUTLASS 79a NVFP4 BF16 GEMM can be imported into Machine IR, rescheduled,
verified and launched successfully on sm_120. Both the solver's first pass and
the final pass with native protocol waits unioned into the solved masks match
the native kernel bit-for-bit across the tested shapes.

The fixture contains 2872 SASS instructions and 64 block-scaled OMMA operations:

```text
OMMA.SF.16864.F32.E2M1.E2M1.UE4M3.4X
```

## New scheduler coverage

- `OMMA` is now a supported `INST_TYPE_COUPLED_MATH` form.
- `WARPSYNC.COLLECTIVE Rmask, target` is a supported manual-form instruction.
- `ENDCOLLECTIVE` is a supported CBU wait carrier and an execution boundary.
- cuobjdump's `BRXU UR4 -imm` spelling is lifted to the explicit
  `{UR4,UR5}, -imm` pair.
- `WARPSYNC.COLLECTIVE`'s absolute target is lifted to a label and re-encoded
  as a relative displacement.
- OMMA `.reuse` is treated as a reschedulable control hint; the final
  non-control word comparison masks only its encoded reuse bit.

## BRXU targets

The kernel uses:

```text
LDCU UR4, c[0x2][UR4]
USHF.R.S32.HI UR5, URZ, 0x1f, UR4
BRXU UR4 -0x11f0
```

Its `.nv.constant2` table contains:

```text
0x4170, 0x2370, 0x11f0
```

Since the BRXU anchor is `next_pc = 0x11f0`, the exact in-kernel targets are
instruction indices:

```text
1047, 567, 287
```

## Scheduling result

[`probe_cutlass_79a_schedule.py`](../../tests/asm_construct/probe_cutlass_79a_schedule.py)
imports the native cubin, preserves caller-owned external scoreboard fields,
and schedules the remaining controls.

Representative run:

```text
2226 / 2872 controls changed
native req added at 150 instructions
```

The first pass and final pass both passed encoded schedule verification and
kept all non-control instruction bits unchanged apart from OMMA reuse hints.

## Runtime validation

The harness runs the statically linked native kernel first, poisons D, loads the
replacement cubin through the CUDA driver API, launches it with the same Params,
grid, block, shared memory and cluster dimensions, then compares all output
elements bit-for-bit. It also runs the CUTLASS CPU reference.

Passed shapes:

| M | N | K | alpha/beta | elements |
|---:|---:|---:|---|---:|
| 128 | 128 | 128 | default | 16384 |
| 256 | 128 | 256 | default | 32768 |
| 256 | 256 | 384 | default | 65536 |
| 384 | 256 | 384 | default | 98304 |
| 512 | 256 | 512 | default | 131072 |
| 256 | 128 | 256 | alpha=2, beta=0.5 | 32768 |

Additional checks:

- first-pass: 10/10 repeated main-shape launches passed;
- final-pass: 10/10 repeated main-shape launches passed;
- compute-sanitizer memcheck: 0 errors.

## Reproduction

```bash
python3 tests/asm_construct/probe_cutlass_79a_schedule.py \
  /tmp/cutlass79a_cubins/cutlass_79a.2.sm_120a.cubin \
  /tmp/cutlass79a_new.cubin \
  --first-pass-output /tmp/cutlass79a_new_first.cubin

/tmp/cutlass_79a_custom_cubin /tmp/cutlass79a_new.cubin \
  --m=256 --n=128 --k=256 --iterations=0
```

## Open questions

- OMMA admission-throughput and reuse-specific timing have not been isolated
  beyond the native-cubin validation.
- Shapes rejected by the sample's `can_implement` alignment checks were not
  tested through the replacement path.

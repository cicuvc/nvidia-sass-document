# CUTLASS 87b/87c rescheduling bring-up

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** medium  
**Last verified:** 2026-12-08  
**Probe:** [`tests/cutlass_87b_custom_cubin.cu`](../../tests/cutlass_87b_custom_cubin.cu),
[`tests/cutlass_87c_custom_cubin.cu`](../../tests/cutlass_87c_custom_cubin.cu)  
**Open items:** both reported scheduling blockers closed  
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement cubin execution and scheduler traces

## Conclusion

All three sm120a GEMM functions complete the two-pass reschedule with planned
reuse. The two 87b functions were replaced together in one cubin. The 87c
grouped kernel was replaced in its own cubin. On RTX 5090 all three match
native output bit-for-bit and pass the CUTLASS host reference. The probe pins
caller-owned protocol controls in pass one and unions native wait masks with
the inferred register waits in pass two.

## Fixtures

CUTLASS commit: `fec108a57c92430cf2802ca970302ba12fe01e5d`

| example | function | instructions | native reuse | planner adds |
|---|---|---:|---:|---:|
| 87b | cooperative | 3008 | 239 | 3 |
| 87b | pingpong | 2824 | 255 | 5 |
| 87c | grouped cooperative | 4256 | 304 | 5 |

87b contains both cooperative and pingpong kernels in one cubin. 87c contains
one grouped kernel and has no indirect transfer; 87b uses an exact three-target
BRXU table in each function.

## New scheduler coverage

87c required enabling forms that already had latency/catalog data:

- `IABS`, `BREV`, `F2I`, `UF2I`, `UI2F`, `VOTE`, `ATOMG`, `RET`;
- `CCTL.E.C.LDCU.IV.DEEP [URn]`.

The static regression in
[`test_auto_schedule.py`](../../tests/asm_construct/test_auto_schedule.py)
now covers the arithmetic/conversion/vote forms and the new CCTL form.

## Earlier isolated cooperative validation

The full two-pass reschedule completed and verified. It preserved 239 native
reuse operands and added three `FFMA.Rb`/`FSETP.Ra` reuse hints.

Runtime harness results:

- native and cooperative replacement outputs are bit-identical;
- CUTLASS host reference passes;
- 8/8 repeated main-shape launches pass;
- `(256,128,128,1)`, `(256,128,512,1)`, `(384,256,256,2)`,
  `(512,256,512,1)`, and `(512,512,1024,1)` pass;
- compute-sanitizer memcheck reports zero errors.

For these earlier runs the pingpong function retained native controls in the
same cubin. This isolated replacement loading and the cooperative result.

## Resolution of the two search blockers

The first diagnostic from overlaying pins on an automatic schedule was
`UTMACCTL -> LDCU` on UR10/UR11 in 87b pingpong and `SYNCS -> S2UR` on UR6
in 87c. Those are real register obligations. The batch allocator subsequently
encountered a different conflict. DFS spent over 25 and 12 minutes,
respectively, trying to complete the old model.

| Function | Adjacent native instructions (zero-based PC) | Relevant native controls |
|---|---|---|
| 87b pingpong | i1111 `@!P0 SYNCS.ARRIVE…` then i1112 `SYNCS.PHASECHK… P0` | ARRIVE claims rd=1 with stall=1. PHASECHK overwrites P0 with an empty req mask and claims wr=2. The next guarded BRA waits on SB2. |
| 87c grouped | i1314 `@P0 STS.128 [UR9+0x13ef0], {R4,R5,R6,R7}` then i1315 `ELECT P0, URZ, PT` | STS claims rd=2 with stall=1. ELECT overwrites P0 with an empty req mask. |

The old source-release event included every read word, so both sequences
required an impossible extra wait at the adjacent pinned consumer. The sm120
profile now identifies `Pg` and `UPg` as issue-time connectors. Predicate
reads stay in the numeric WAR graph. MIO `Pg` has a 1-cycle ANTI gap to the
predicate writers above. Uniform guards use their own table cells, including
the 2-cycle `SYNCS.UPg -> VOTEU.UPu` gap. Late address and data reads retain
their read-release obligations. A PHASECHK result feeding a branch guard
still requires its write scoreboard. [sm120 latency tables](../../sm120_latencies.txt)

A second conflict concerned the color of LDC/LDCU claims. For example, in
87b cooperative, i334 loads R2 and its first reader at i337 has a pinned
`{5}` mask. The intervening instructions do not access R2. An ordinary
completion wait can be placed there, but the first-use rule still requires
SB5 at i337. Batch coloring now tests a candidate board for the producer's
own events with all unpinned wait bits provisionally available. This exposes
incompatible masks on reachable paths before committing the color. Actual
wait placement and final encoded verification still run with the hard pins.
[Focused regressions](../../tests/asm_construct/test_pinned_schedule.py)

## Full replacement validation on RTX 5090

| Function | Instructions with changed control / total | Native waits added back in pass two (sites) |
|---|---:|---:|
| 87b cooperative | 2,275 / 3,008 | 170 |
| 87b pingpong | 2,120 / 2,824 | 149 |
| 87c grouped cooperative | 3,373 / 4,256 | 316 |

All three schedules completed in the batch path, with no DFS fallback. The
probe checked static schedule validity and every instruction's non-control
bits. For both replacement images, the main shape (256,128,256) passed 8/8
independent harness runs, using L=1 for 87b and three groups for 87c.
Each row below also passed native bitwise comparison and the host reference
for both images. Compute Sanitizer memcheck reported zero errors for each
replacement harness at the main shape.

The changed-instruction counts refer to one run of the reproduction command.
A separate scheduling run differed only in the stall and END_GROUP fields
at 9 cooperative, 19 pingpong and 44 grouped sites. Both resulting image
pairs were checked on the GPU.

| M | N | K | 87b L | 87c groups |
|---:|---:|---:|---:|---:|
| 256 | 128 | 128 | 1 | 1 |
| 256 | 128 | 512 | 1 | 2 |
| 384 | 256 | 256 | 2 | 4 |
| 512 | 256 | 512 | 1 | 3 |
| 512 | 512 | 1024 | 1 | 5 |

## Reproduction

Build native cubins:

```bash
nvcc -std=c++17 -arch=sm_120a --expt-relaxed-constexpr \
  -I$CUTLASS/include -I$CUTLASS/tools/util/include \
  -I$CUTLASS/examples/common \
  -I$CUTLASS/examples/87_blackwell_geforce_gemm_blockwise \
  -cubin $CUTLASS/examples/87_blackwell_geforce_gemm_blockwise/87b_blackwell_geforce_fp8_bf16_gemm_groupwise.cu \
  -o cutlass_87b.sm_120a.cubin
```

Schedule one function or all functions:

```bash
python3 tests/asm_construct/probe_cutlass_87bc_schedule.py \
  cutlass_87b.sm_120a.cubin 87b-replacement.cubin \
  --first-pass-output 87b-first.cubin --reuse planned
```

Validate both functions in the full 87b replacement:

```bash
/tmp/cutlass_87b_custom_cubin 87b-replacement.cubin \
  --m=256 --n=128 --k=256 --l=1 --iterations=0
```

Repeat the scheduling command with the 87c native cubin and validate the grouped replacement:

```bash
/tmp/cutlass_87c_custom_cubin 87c-replacement.cubin \
  --m=256 --n=128 --k=256 --groups=3 --iterations=0
```

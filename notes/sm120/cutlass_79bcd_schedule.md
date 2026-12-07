# CUTLASS 79b/79c/79d rescheduling validation

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** high
**Last verified:** 2026-12-08
**Probe:** [`tests/cutlass_79bc_custom_cubin.cu`](../../tests/cutlass_79bc_custom_cubin.cu),
[`tests/cutlass_79d_custom_cubin.cu`](../../tests/cutlass_79d_custom_cubin.cu)
**Open items:** see below
**Audit:** `tools/notes_audit.py` · basis: native-vs-replacement execution, CUTLASS host reference and compute-sanitizer

## Conclusion

CUTLASS 79b, 79c and 79d can be imported into Machine IR, rescheduled by the
completion-event solver, encoded and executed on sm_120 without supplying
forced control words or scoreboard numbers. All tested replacements are
bit-identical to their native kernels and pass the CUTLASS host reference.

The fixtures use the same CUTLASS commit as 79a/87a:

```text
fec108a57c92430cf2802ca970302ba12fe01e5d
```

## Fixtures

| example | function | instructions | native A/B/C reuse | planner adds | controls changed |
|---|---|---:|---:|---:|---:|
| 79b | pingpong NVFP4/NVFP4 | 4336 | 437 | 26 | 2824 |
| 79c | cooperative mixed MXFP8/MXFP6 | 2976 | 160 | 9 | 1943 |
| 79d | cooperative grouped NVFP4 | 4912 | 239 | 23 | 3592 |
| 79d | pingpong grouped NVFP4 | 6448 | 452 | 18 | 4556 |

79b and 79c each contain one exact three-target BRXU dispatch:

- 79b site 349 -> targets 350, 649, 1049;
- 79c site 280 -> targets 281, 537, 994.

79d has no indirect dispatch and both schedules live in one cubin.

OMMA's separately encoded bit-51 reuse remains treated as a reschedulable hint:
the non-control comparison masks only that bit. The A/B/C planner adds only
independently proven operand-cache hints.

## Solver integration

The probes use `schedule_native_protocol()` rather than any native-scoreboard
pin:

- native memory-protocol waits are lifted to logical
  `(producer, claim-field)` completion events;
- all scoreboard numbers and control fields are allocated by the new solver;
- native operand reuse may be preserved or extended by the Machine IR planner.

This is the first full CUTLASS family validation after removal of forced
control-word and scoreboard support.

## Runtime validation

79b and 79c:

- native and replacement outputs are bit-identical;
- CUTLASS host reference passes;
- main shape passes 5/5 repeated launches;
- `(256,128,512)`, `(384,256,256)` and `(512,256,512)` pass;
- compute-sanitizer memcheck reports zero errors.

79d:

- cooperative and pingpong replacements both pass;
- both D and SFD outputs are bit-identical per group;
- CUTLASS host reference passes;
- main shape with 3 groups passes 5/5 repeated launches;
- the same three additional shapes pass for both schedules;
- compute-sanitizer memcheck reports zero errors.

## New scheduler coverage

79d's block-scaled output path required enabling the generic `ST` form
(`INST_TYPE_DECOUPLED_RD_SCBD`). The static regression now includes:

```sass
ST.E.U8 desc[{UR52,UR53}][{R2,R3}], R24;
```

## Reproduction

Schedule each fixture:

```bash
python3 tests/asm_construct/probe_cutlass_79bcd_schedule.py \
  cutlass_79b.sm_120a.cubin 79b-replacement.cubin --reuse planned
python3 tests/asm_construct/probe_cutlass_79bcd_schedule.py \
  cutlass_79c.sm_120a.cubin 79c-replacement.cubin --reuse planned
python3 tests/asm_construct/probe_cutlass_79bcd_schedule.py \
  cutlass_79d.sm_120a.cubin 79d-replacement.cubin --reuse planned
```

Runtime checks:

```bash
/tmp/cutlass_79b_custom_cubin 79b-replacement.cubin \
  --m=256 --n=128 --k=256 --iterations=0
/tmp/cutlass_79c_custom_cubin 79c-replacement.cubin \
  --m=256 --n=128 --k=256 --iterations=0
/tmp/cutlass_79d_custom_cubin 79d-replacement.cubin \
  --m=256 --n=128 --k=256 --groups=3 --iterations=0
```

## Open items

- The grouped fixtures were validated with identical M/N/K per group; varied
  per-group problem sizes remain untested.
- OMMA bit-51 reuse was dropped or preserved independently of the A/B/C planner;
  its performance effect was not isolated here.

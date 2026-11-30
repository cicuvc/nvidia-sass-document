## Semantics

**FP32 min/max with a comparison predicate output:** `Rd = MIN(Ra, Rb)` or `MAX(Ra, Rb)`.  The
sense is carried by the *predicate write* polarity — `PT` selects MIN, `!PT` selects MAX — and
`Pp` records which operand was selected (`Pp=PT` discards it).  Both sources accept `-`/`||`.
Modifiers: `ftz` [80]; `nan` [81], where the default is IEEE-754-2008 `minNum`/`maxNum` and
`.NAN` switches to IEEE-754-2019 minimum/maximum; and `xorsign` [82], which keeps the min/max
magnitude but forces `sign(Ra) XOR sign(Rb)`.

The `isA` bit [65] plus an input predicate `Pu` [68:66] selects the `_pred` form
(`FMNMX Rd, Pu, Ra, Rb, Pp`).  The sm120 dump has 6 CLASS — `RRR` 0x209, `RIR` 0x809 and `RUR`
0x1c09, each with a base and a `_pred` class; the sm_90 const-bank classes (`RCR`, `RCxR`) are
absent (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the bit-level run reports the sense rule (`PT` = MIN,
  `!PT` = MAX), the NaN split and `.XORSIGN` explicitly: `min(NaN,1) = 1` and
  `min(NaN,NaN) = NaN` for the default (minNum) mode, canonical `0x7fffffff` when either
  operand is NaN under `.NAN`, `min(+0,-0) = -0`, `max(+0,-0) = +0`,
  `min(-1,-2).XORSIGN = +2`, `max(1,-2).XORSIGN = -1`
  ([`sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Verified (SM120 bit-level
  verification, 2026-08)).
- **RTX 5090** — `.FTZ` flushes denormal inputs and a denormal result; ptxas emits
  `FMNMX Rd, |Rb|, !PT` for abs-max, and the cublas clamp idiom is the pair
  `FMNMX R0, R0, 255, PT` followed by `FMNMX R0, RZ, R0, !PT`.
- **RTX 5090 (pipe level)** — ALU Lite: the GPR result is ready at gap 2 to ALU Lite, ALU
  Heavy and FMA Lite consumers, and gap 1 reads the old destination
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — FMNMX belongs to the five-credit ALU-Lite class (with `FSEL`, `FSET`,
  `FSETP`, `IMNMX`, `ISETP`, `IADD32I`, `MOV32I` …), not the ~3-credit register
  `IADD`/`MOV`/`SEL` class ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths).
- **Not measured**: the `_pred` (`isA=1`) forms and the const-bank forms have no silicon
  vector, and whether a 3-input `max.f32 d, a, b, c` maps onto `_pred` is unresolved
  ([`sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — `.IS_A` predicate output (`FMNMX.IS_A R11, P1, R8, R9, PT`) verified on ordered and NaN inputs ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

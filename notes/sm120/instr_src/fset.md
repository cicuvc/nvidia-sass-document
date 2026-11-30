## Semantics

**FP32 compare written to a boolean register:** `Rd = (Ra FCMP Rb) BOP Pp`, where the single
`Pp` operand serves both roles — the compare writes it and the Bop reads it (`Pp=PT` discards
the write).  `FCMP` is the 16-value enum in `fcomp` [79:76]
(`F LT EQ LE GT NE GE NUM NAN LTU EQU LEU GTU NEU GEU T`), `BOP` is `bop` [75:74] =
AND/OR/XOR; sources accept `-`/`||` and `ftz` [80] flushes denormal inputs.

The dumped sm120 form always carries the `.BF` (BFONLY) prefix together with FCMP and Bop —
there is no `.BF`-less spelling.  6 CLASS: `fset__RRR_RRR` 0x20a, `fset__RIR_RIR` 0x80a,
`fset__RUR_RUR` 0x1c0a plus the three `fset_simple_*` alternates over the same opcodes, which
drop the Bop and the `Pp` output.  The sm_90 const-bank classes (`RCR`, `RCxR`) are absent
from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — output-format correction: FSET writes `0x3f800000` (1.0f)
  for TRUE and 0 for FALSE, not `0x00000000`/`0xFFFFFFFF`; the full form needs the `.BF`
  prefix plus FCMP and Bop, e.g. `FSET.BF.LT.AND R4, R10, R11, PT`
  ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Verified (SM120 bit-level verification,
  2026-08)).  `tests/asm_construct/test_fmnmx_fset.py` drives 7 FSET cases including
  `.BF.LT.OR` and `.BF.LT.XOR` with `!PT`.
- **RTX 5090** — FCMP and Bop semantics are the same as FSETP: the six ordered ops are FALSE
  when either operand is NaN, the six `*U` ops are TRUE on NaN, `NUM` = neither NaN,
  `NAN` = either NaN.
- **RTX 5090 (pipe level)** — ALU Lite: the GPR result is ready at gap 2 to ALU Lite, ALU
  Heavy and FMA Lite consumers, gap 1 reading the old destination
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results); FSET is one of the
  five-credit ALU-Lite forms, not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — the predicate FSET also writes follows the local predicate boundary: 3 fine
  / 4 safe to a selector or `P2R`, 7 fine / 12 coarse to an instruction guard or CBU branch
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **Not measured**: whether `.FTZ` exists in silicon or is always lowered to FSETP, and the
  `_simple` alternates ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: both `FSET.BF` and bare `FSET` write FP32 `1.0` / `0.0` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

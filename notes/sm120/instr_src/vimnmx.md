## Semantics

**Vector integer min/max:** `Rd = min(Ra, Rb)` or `max(Ra, Rb)`, the direction taken from
the `Pp` operand — `PT` selects min, `!PT` selects max — while `fmt` only selects the
domain and width (`U32`, `S32`, `U16x2`, `S16x2`, `U8x4`, `S8x4`).  `.RELU` clamps the
result to ≥ 0 and is legal only for a signed `fmt`.  Fields on sm_120: `fmt` [74:72],
`relu` [76], `Pp` [89:87] with `Pp@not` [90].

The sm_120 dump has exactly the 4-operand shape, 3 CLASS: `RRR` `0x248`, `RIR` `0x848`,
`RUR` `0x1c48` (no const-bank `RCR`/`RCxR`, no `vimnmx_pred_*`), and it pins the predicate
*output* fields `Pu` [83:81] and `cop` [86:84] to 7 — the `Pp` slot is direction-only and
does **not** write a predicate.  With a real destination predicate in that slot the sense
flips: `P0`..`P6` compute **max**, `!P0`..`!P6` compute **min**, and the predicate is left
unchanged ([`sm90/instr/vimnmx.md`](../../sm90/instr/vimnmx.md) § Semantics, § SM120
verification).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 15-case battery passes: `U32`/`S32` min-max including
  negatives, `.RELU` clamp-to-0, the `RIR` immediate, the `RUR` uniform register, `U16x2`
  packed min/max, the real-predicate direction flip, and `Pp` not being written by the
  4-operand form — a pre-set `P0=1` survives the instruction
  ([`sm90/instr/vimnmx.md`](../../sm90/instr/vimnmx.md) § SM120 verification
  (`tests/asm_construct/test_vimnmx.py`, RTX 5090),
  [`../../../tests/asm_construct/test_vimnmx.py`](../../../tests/asm_construct/test_vimnmx.py)).
- **RTX 5090** — the assembler reproduces the ptxas encodings bit-for-bit, including the
  direction bit: `VIMNMX.S32 R9, R2, R5, PT` / `!PT` scheduled as `[7:7:{2}:5:1]` (same
  section).
- **RTX 5090** — dynamic leaf is **ALU Lite**, like `IMNMX`: it appears in the measured
  ALU-Lite `int_pipe` group of the scalar-math catalog
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — admission: `VIMNMX` is in the **5**-credit class with `IADD32I`, `ISETP`,
  `IMNMX` (shallow curve `47,48,49,50,51,52,54,56,…`, transition after N=5), not the
  ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: no bypass/forwarding row and no sustained
  issue-to-use stream of its own; nothing exercises the `Pu`/`cop` fields either, since the
  sm_120 encoding pins them to 7.

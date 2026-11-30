## Semantics

**Packed FP16x2 min/max:** `Rd.F16x2 = minmax(Ra.F16x2, Rb.F16x2)` — one min or max per halfword
lane on two packed registers, the two-input counterpart of the three-input `VHMNMX`.  Which of
the two is returned is the `Pg` guard's own polarity (`PT` selects min, `!PT` max); there is no
`cmp`-style condition field.  Modifiers are `ofmt` (`F16_V2`/`BF16_V2` in the sm_120 dump),
`ftz`, `nan` (`.NAN` propagate vs. treat-NaN-as-the-other-operand), `xorsign`, and independent
`iswzA`/`iswzB` swizzles plus negate/absolute on `Ra` and `Rb`.

Four mode families share the base opcode 0x240: plain, `fixed` (fixed bound operand), `pred`
(adds the per-lane selection predicates `Pu`/`Pv` on top of the `Pp` output) and `pred_fixed`.
The mode distinction lives in modifier bits, not in the opcode, so the dump lists `RRR`,
`RIR` and `RUR` forms across the four families = 12 CLASS.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole semantics set is verified on the RRR form
  ([`test_hset_hmnmx.py`](../../../tests/asm_construct/test_hset_hmnmx.py)).  min (`PT`) / max
  (`!PT`) on `(2,5)` vs `(3,7)` gives min `(2,5)` and max `(3,7)`, with mixed lanes verified
  ([`sm90/instr/hmnmx2.md`](../../sm90/instr/hmnmx2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.XORSIGN` selects by *signed value*, then returns `|selected|` with
  `sign = sign(a) XOR sign(b)`: `min(5,−3)→−3`, `min(−5,−3)→+5`, `max(5,−3)→−5`,
  `max(−5,3)→−3`.
- **RTX 5090** — `.NAN` propagates NaN (NaN input → NaN output); the default (nonan) treats NaN
  as the "other" operand, so `min(NaN,2)→2`.  ISWZ on both operands and negate/absolute on
  `Ra`/`Rb` both work.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**: packed compare/minmax
  executes on ALU Heavy, so the static `FP16_OPS` latency row is a separate conservative
  classification rather than the execution pipeline
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — as an ALU-Heavy GPR producer HMNMX2 is visible to a same-leaf (`IADD3`)
  consumer at **gap 2**, to an ALU-Lite consumer at 3 fine / **4 safe coarse**, and to an
  FMA-Lite consumer at **2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).

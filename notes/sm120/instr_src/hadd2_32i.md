## Semantics

**Immediate-addend packed FP16x2 add:** the `_32I` form of `HADD2`,
`Rd.hN = Ra.hN + imm.hN`.  The addend is a pair of 16-bit fields at [63:48] and [47:32] instead
of an `Rc` register, so `Ra` is the only register source — it keeps negate/absolute and its
`iswzA` swizzle.  There is no `iswzB`-as-`C` slot and hence no second-operand sign control, and
no accumulate-side swizzle.

`ftz` [80] and `sat` [77] are selectable; `ofmt` exists as a field but is hard-wired to `0`
(source `0` in the dump's bit map), so the output is always F16x2 and the register form's
`.F32` widening mode does not exist in this CLASS.  Opcode 0x430; the sm_120 dump adds a
`hadd2_32i_fixed_` ALT CLASS beside `hadd2_32i_` (2 CLASS, against 1 in the sm_90 dump), the two
differing only in modifier fields.

## Measured behaviour

- No measurement exists for `HADD2_32I` itself: its note is still `Evidence: spec`, probe
  `sm_90_instructions.txt` via `sm90.json`, with no hardware run recorded
  ([`sm90/instr/hadd2_32i.md`](../../sm90/instr/hadd2_32i.md)).
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that applies is the one for the whole
  immediate packed-add form: it follows the uniform packed matrix, so the ALU-Lite, ALU-Heavy,
  FMA-Lite and FMA-Heavy consumers all see the settled architectural packed result at gap 2,
  with gap 1 reading the old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — it is explicitly *not* one of the immediate forms with an exposed
  early-input node: the ordinary register packed forms and immediate `HADD2_32I` do not expose
  the `Ra`-at-gap-2 behaviour that `HMUL2_32I`/`HFMA2_32I` show at ALU Heavy
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **Not measured on the sm_120 part**: the register form of the same family is verified
  ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Verified: semantics verified (SM120)),
  but its non-`.F32` packed-output encodings — including this immediate one — have no verified
  vector yet: ptxas lowers `add.f16x2` to `HFMA2.MMA`, so they need hand-built ELFs.
- **RTX 5090 (GB202, sm_120)** — dual-F16 immediate form (`0x430`) verified: first immediate adds to lane `H1`, second to lane `H0`, and `.SAT` clamps both lanes to `[0.0, 1.0]` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

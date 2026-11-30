## Semantics

**Immediate-multiplier HMUL2:** the `_32I` form of the packed FP16x2 multiply,
`Rd.hN = Ra.hN * imm.hN`.  The 16-bit immediate pair at [63:48]/[47:32] replaces the `Rb`
register, so `Ra` is the only register source; it keeps negate/absolute and its `iswzA`
swizzle.  There is no accumulator and no `iswzB`, and no second-operand sign control.
`fmz` uses the `FMZ_hfma2` enum and `sat` is a single bit, both selectable; the dump carries no
`ofmt`, so the output is always `F16_V2` and there is no `.F32` widening.

Opcode 0x832, shared with `hmul2__RI`.  The sm_120 dump adds a `hmul2_32i_fixed_` ALT CLASS
beside `hmul2_32i_` (2 CLASS, against 1 in the sm_90 dump); the two differ only in modifier
fields.

## Measured behaviour

- No measurement exists for `HMUL2_32I` itself: its note is still `Evidence: spec`, probe
  `sm_90_instructions.txt` via `sm90.json`, with no hardware run recorded
  ([`sm90/instr/hmul2_32i.md`](../../sm90/instr/hmul2_32i.md)).
- **RTX 5090 (GB202, sm_120)** — the ALU-Lite, FMA-Lite and FMA-Heavy consumers all see the
  packed result at gap 2, but the two immediate multiply forms are the only packed producers
  with a malformed ALU-Heavy schedule: final 3 fine / **4 coarse**.  At gap 2 that consumer
  reads `Ra` exactly (`0x3f803c00` in the probe), not an arithmetic intermediate
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — that early-input node is the one also seen for `IMAD`/`IMUL`/`IDP`, and
  it is operand-form-sensitive: the ordinary register packed forms and immediate `HADD2_32I` do
  not expose it ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — coupled packed FP16, which this form belongs to, exposes approximately
  **12** outstanding credits per subcore with an approximately `0.5`-inst/clock service rate
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090 (GB202, sm_120)** — dual-F16 immediate form (`0x832`) verified: first immediate multiplies lane `H1`, second multiplies lane `H0`, and `.SAT` clamps both lanes to `[0.0, 1.0]` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## Semantics

**Immediate-multiplier HFMA2:** the `_32I` form of the packed FP16x2 fused multiply-add,
`Rd.hN = Ra.hN * imm.hN + Rc.hN`.  The two 16-bit fields at [63:48] and [47:32] hold the packed
halfword multiplier in place of the `Rb` register, so only `Ra` and the accumulator `Rc` are
read from the register file.  `Ra` keeps negate/absolute and its `iswzA` swizzle; `Rc` keeps
negate/absolute plus `iswzC`.  There is no `iswzB` — the multiplier is a literal.

The modifier set is washed out relative to the register form: `ofmt` is hard-wired (`0`) so the
output is always `F16_V2`, `satrelu` is hard-wired `nosat`, and only `.FMZ`/`.FTZ` remain
selectable; `.iswzA`/`.iswzC` may not be `.F32`.  Opcode 0x831 is shared with
`hfma2__RIR`.  The sm_120 dump adds a `hfma2_32i_fixed_` ALT CLASS beside `hfma2_32i_` (2
CLASS, against 1 in the sm_90 dump); the two differ only in modifier fields.

## Measured behaviour

- No measurement exists for `HFMA2_32I` itself: its note is still `Evidence: spec`, probe
  `sm_90_instructions.txt` via `sm90.json`, with no hardware run recorded
  ([`sm90/instr/hfma2_32i.md`](../../sm90/instr/hfma2_32i.md)).
- **RTX 5090 (GB202, sm_120)** — at the pipe level the immediate multiply form is fast to three
  of the four scalar leaves: the ALU-Lite, FMA-Lite and FMA-Heavy consumers all see the packed
  result at gap 2.  Only ALU Heavy is late, final 3 fine / **4 coarse**, and at gap 2 that
  consumer reads `Ra` exactly (`0x3f803c00` in the probe), not an arithmetic intermediate
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — it shares the packed-FP admission domain rather than a leaf of its own:
  coupled packed FP16 exposes approximately **12** outstanding credits per subcore and an
  approximately `0.5`-inst/clock service rate
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090 (GB202)** — the early-input observation above is operand-form-sensitive: the
  ordinary register packed forms and immediate `HADD2_32I` do not expose it, so it cannot be
  generalised to the whole packed family ([`fp16_latency.md`](../fp16_latency.md) § Ordinary
  register forms).
- **RTX 5090 (GB202, sm_120)** — dual-F16 immediate form (`0x831`) verified: first immediate multiplies lane `H1`, second multiplies lane `H0`, then adds `Rc` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

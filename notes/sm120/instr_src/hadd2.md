## Semantics

**Packed FP16x2 add:** `Rd.h0 = Ra.h0 + Rc.h0` and `Rd.h1 = Ra.h1 + Rc.h1` — two
independent binary16 additions on the halfword pairs of two registers.  `iswzA`/`iswzB`
select which halfword of `Ra`/`Rc` feeds each output lane (`H1_H0`, `H0_H0`, `H1_H1`), with
the `C`-side swizzle carried in the `iswzB_as_C` slot.  Negate/absolute apply per operand.
`.SAT` applies standard PTX/IEEE floating-point unit-interval saturation `clamp(x, 0.0, 1.0)`
per lane (`NaN → +0.0`, `-∞ → +0.0`, `+∞ → 1.0`).

The `.F32` output form is a different operation: it writes one binary32 accumulator
`Rd.f32 = float(Rc.h{sel})`, with `Ra` constrained to `RZ` + negate = 1 (the cublas widening
idiom `HADD2.F32 Rd, -RZ, Rs.H0_H0`); `.BF16_V2` selects the bf16x2 datapath and forbids
`.FTZ`/`.SAT`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — per-lane add, negate, absolute and `iswz` on both operands
  verified in a hand-built ELF: `(2,5)+(3,7) = (5,12)`, `-2+3 / -5+7 = (1,2)`,
  `Ra.H0_H0 → (5,9)`, `Rc.H0_H0 → (5,8)`
  ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.FTZ` flushes denormal inputs, the plain form preserves them.
- **RTX 5090 (GB202, sm_120)** — `.SAT` is standard unit-interval clamping `clamp(x, 0.0, 1.0)`
  per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`, `(1.0, 1.5) → (1.0, 1.0)`,
  `(NaN, -inf) → (0.0, 0.0)`, and `65500 + 100 → 1.0` (not an erratum; an earlier note only
  tested values outside `[0.0, 1.0]`;
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **Compiler behaviour (ptxas on the sm_90 dump)** — plain `HADD2` is never emitted: PTX
  `add.f16x2` lowers to `HFMA2.MMA Rd, Ra, 1, 1, Rc`, and `.sat`/`.ftz` only change that
  instruction's suffixes.  `HADD2.F32` *is* emitted, for FP16→FP32 widening.
- **Scheduling** — the static table gives `FP16_OPS` true latency 5–8, output 1–2 and
  anti 1–2 ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Latency); the measured
  coupled-FP model is a universal t+2 result broadcast with the `.F32` form crossing into
  the FP32 datapath ([`fp16_latency.md`](../fp16_latency.md)).

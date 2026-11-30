## Semantics

**Packed FP16x2 fused multiply-add:** `Rd.h0 = Ra.h0 * Rb.h0 + Rc.h0` and the same on the `.h1`
halfwords — two independent binary16 FMAs on packed register pairs.  Every source takes
negate/absolute and its own halfword swizzle: `iswzA` on `Ra`, `iswzB` on `Rb`, `iswzC` on `Rc`.
`H0_H0`/`H1_H1` broadcast the named halfword to both output lanes, `H1_H0` passes them through.
`ofmt` allows `F16_V2`/`BF16_V2` only — `.F32` is illegal on HFMA2, and `BF16_V2` forbids
`.FMZ`/`.FTZ`/`.SAT`.  `.SAT` applies standard PTX/IEEE floating-point unit-interval saturation
`clamp(x, 0.0, 1.0)` per lane (`NaN → +0.0`, `-∞ → +0.0`, `+∞ → 1.0`).

Two ALT families reuse the opcode: `HFMA2.MMA` keeps the arithmetic but forces all three ISWZ
fields to `H1_H0`, narrows `ofmt` to `F16_V2`/`BF16_V2` and uses the `FMZ_hfma2` flush enum (no
`OOB`); the `relu` families replace `sat` with `RELU` and add a per-lane activation predicate.

The sm_120 dump carries `RRR` 0x231, `Sc`-immediate `RRI` 0x431, `Sb`-immediate `RIR` 0x831,
uniform-read `RUR` 0x1c31 and uniform-`C` `RRU` 0x1e31, each with a `fixed` ALT CLASS (30 CLASS);
the sm_90 const-bank forms `RRC` 0x631, `RCR` 0xa31, `RCxR` 0x1631, `RRCx` 0x1a31 are absent.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — per-lane FMA and every sign modifier verified in a hand-built
  RRR encoding ([`test_hfma2.py`](../../../tests/asm_construct/test_hfma2.py)): the distinct-lane
  case `(2,5)*(3,2)+(1,1) = (7,11)` is exact, and `-Ra`, `-Rb`, `-Rc`, `|Ra|`, `|Rb|`, `-|Ra|` all
  give the expected signed FMA (`-2*3+1=-5`, `2*3-1=5`, `|-2|*3+1=7`) — see
  [`sm90/instr/hfma2.md`](../../sm90/instr/hfma2.md) § Verified: semantics verified (SM120).
- **RTX 5090** — `.FTZ`/`.FMZ` flush denormal inputs (`denorm×2+1 → 1.0`); `.RELU` is
  `max(0, Ra*Rb+Rc)` per lane (`2*3−10 → 0`, `2*3+1 → 7`); overflow is genuine fp16 overflow
  after an fp32 intermediate — `65500*1+1 = 65504`, while `1000*100+1 = inf`.
- **RTX 5090 (GB202, sm_120)** — `.SAT` is standard unit-interval clamping `clamp(x, 0.0, 1.0)`
  per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`, `(1.0, 1.5) → (1.0, 1.0)`,
  `(NaN, -inf) → (0.0, 0.0)` (retracting the earlier "broken `.SAT`" claim, which only tested
  values outside `[0.0, 1.0]`;
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — the ISWZ swizzles are per-operand broadcasts.  With `a=(2,5) b=(3,7) c=(1,4)`
  the baseline is `(7, 39)`, `Ra.H0_H0 → (7, 18)`, `Ra.H1_H1 → (16, 39)`, `Rb.H1_H1 → (15, 39)`,
  `Rc.H0_H0 → (7, 36)`, and all three operands combine.  `iswzB=F32` and `H0_NH1` reach
  `CUDA_ERROR_ILLEGAL_INSTRUCTION` on this part.
- **RTX 5090** — the pipe is *coupled*: each HFMA2 increments `fmalite` **and** `fmaheavy` and
  stays at `2.00` clocks/instruction after a reuse leaves only `1E+1O` sources, so `0.5` inst/clock
  is an admission limit ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) §
  Source-bank controls); the result still reaches ALU Lite, ALU Heavy, FMA Lite and FMA Heavy all
  at t+2, with gap 1 reading the settled old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).

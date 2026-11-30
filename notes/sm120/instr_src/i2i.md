## Semantics

**Integer to narrower integer, single result:** `Rd = saturate(truncate(Rb, dstfmt))` — source
always S32, destination U8, S8, U16 or S16.  `.SAT` enables clamping to the destination range;
without it the behaviour is plain truncation/wrap-around, and `I2I` produces one value, not a
packed register (`I2IP` is the packed form)
([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Semantics).

`dstfmt` is a 2-bit field at [77:76] — 0 = `U8`, 1 = `S8`, 2 = `U16`, 3 = `S16` — and it is the
only format field in the sm_120 layout (`op`); the source side has no selector
([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Modifiers).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x238, `RUR` 0x1c38 (uniform `URb`) and
`RsIR` 0x838 (32-bit immediate).  The sm_90 `RCR`/`RCxR` const-bank forms have no sm120 CLASS.
The dump keeps `INST_TYPE_COUPLED_MATH`, `ISRC_B/IDEST_SIZE = 32` and `MIN_WAIT_NEEDED = 0`
(this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the saturation model is silicon-verified in
  `tests/asm_construct/test_conversions.py`: `I2I.SAT.<U8|S8|U16|S16>` clamps to [0,255],
  [-128,127], [0,65535] and [-32768,32767] for negative inputs, overflow and INT_MIN/INT_MAX —
  clamp, no wrap — with `dstfmt` at instruction bits [77:76]
  ([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — `int_pipe` is `COUPLED`, so a consumer of an `LDC`-loaded input must wait the
  load's scoreboard through `req`; a plain stall gap is not enough (the first hand-written
  attempt read the stale value)
  ([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — the result is one of only three narrow ALU-Heavy classes with an early ALU-Lite
  crossing: gap 2 to another ALU-Heavy instruction *and* gap 2 to an ALU-Lite consumer (`IABS`,
  `I2I`, `I2IP`), while an FMA-Lite consumer needs 3 fine / **4 safe coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § ALU-Lite consumer, § FMA-Lite consumer).
- **RTX 5090** — I2I adds exactly +128 to the `aluheavy` NCU counter and nothing to FMA/MIO,
  at about 0.5 inst/clock ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **Not measured**: the non-`.SAT` (truncating) encoding — every silicon case used `I2I.SAT`, so
  wrap-around behaviour for an explicit no-saturation form is unverified.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.SAT` sign-extends to 32-bit (`-200 → 0xffffff80`) and `U8.SAT` zero-extends (`300 → 0x000000ff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

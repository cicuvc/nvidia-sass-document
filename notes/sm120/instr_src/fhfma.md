## Semantics

**Scalar half-format fused multiply-add:** `Rd = Ra * Rb + Rc` with one rounding, where the
two multiplicands are single 16-bit elements and the destination is one 32-bit register.
`mode16` [82] (`DSTFMT_F16_BF16`, `.F16` default, `.BF16` alternative) selects the format,
and an `EXTRACT` token picks the source halfword on each multiplicand — [83] for `Ra` and
[84] for `Rb`, both defaulting to `H0`.  The addend `Rc` has no extract field and is a plain
32-bit source label, and there is no `iswzA`/`iswzB` output-lane swizzle, so this is a scalar
half-input operation and not the packed-two-lane `HFMA2`.

All three sources take negate `-` and absolute `||`.  Arithmetic modifiers are `rnd` [79:78]
(`Round1`, RN default), `sat` [77] (`SAT`) and the two-bit `fmz` field [80],[76], which all
three dumped CLASSes fix to 0 — no `.FMZ`/`.FTZ` suffix is spellable on sm_120.  The dumped
encoding has three CLASSes: register `Rc`, uniform `URc` and uniform `URb`; const-bank and
immediate forms are absent, and `sm_90` has no `FHFMA` at all (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — measured FMA-Lite producer in both `.F16` and `.BF16`
  modes; the probe writes `FHFMA.F16 R40, R24, R27, R28`
  ([`fmalite_latency.md`](../fmalite_latency.md) § Scope).
- **RTX 5090** — a format conversion sits between the arithmetic result and the register
  write: the formatted FP32 result (`0x3f800000` for the probe's half 1.0) reaches ALU Lite,
  FMA Lite and FMA Heavy at gap 2, while the ALU-Heavy consumer reads the raw 16-bit payload
  (`0x00003c00` `.F16`, `0x00003f80` `.BF16`) at gap 2 and is final at gap 3 fine / gap 4
  coarse ([`fmalite_latency.md`](../fmalite_latency.md) § Scalar FP16/BF16 result has two
  observable representations).
- **RTX 5090** — leaf counter: FMA Lite, +128 per 128-instruction stream
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite), i.e. the
  same leaf as the register `FFMA`, not the packed FP16 pipe.
- **Not measured**: `.SAT`, the `H1` extract selection, the two uniform-source CLASSes and
  any throughput curve of its own.  The gap-2 ALU-Heavy value is read as the raw 16-bit
  payload on GB202 and as `Ra` on the B200 part
  ([`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) § FMA
  Heavy and Lite); the probe's inputs do not separate the two readings.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` `Ra * Rb + F32 Rc → F32 Rd` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

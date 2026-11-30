## Semantics

**Scalar half-format add:** one 16-bit element from `Ra` plus `Rc`, with a single 32-bit
destination.  The dump names the format selector `mode16` [82] (`DSTFMT_F16_BF16`, `.F16`
default, `.BF16` alternative) and puts an `EXTRACT` token on `Ra` ([83], `H0` default) that
selects which halfword of that source feeds the operation; `Rc` has no extract field and is a
plain 32-bit source label.  Both sources take negate `-` and absolute `||`.  This is not the
packed-two-lane `HADD2` shape: there is no `iswzA`/`iswzB` output-lane swizzle and
`IDEST_SIZE` is 32, i.e. one scalar write.

Arithmetic modifiers are `rnd` [79:78] (`Round1`, RN default) and `sat` [77] (`SAT`).  The
`ftz` bit [80] is fixed to 0 for both dumped CLASSes, so the sm_120 form has no `.FTZ`
spelling.  The dumped encoding has a register (`Rc`) and a uniform-source (`URc`) CLASS; no
const-bank or immediate form exists, and `sm_90` has no `FHADD` at all (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FHADD` is one of the dynamically measured FMA-Lite
  producers, exercised in both `.F16` and `.BF16` modes; the probe writes
  `FHADD.F16 R40, R24, R27` and `FHADD.BF16 R40, R24, R27`
  ([`fmalite_latency.md`](../fmalite_latency.md) § Scope).
- **RTX 5090** — the architectural result is the formatted FP32 value (`0x3f800000` for half
  1.0 added to 0) and reaches ALU Lite, FMA Lite and FMA Heavy at gap 2.  The ALU-Heavy
  consumer is different: at gap 2 it reads the raw 16-bit payload (`0x00003c00` `.F16`,
  `0x00003f80` `.BF16`) and only becomes final at gap 3 with fine fillers / gap 4 with one
  coarse filler ([`fmalite_latency.md`](../fmalite_latency.md) § Scalar FP16/BF16 result has
  two observable representations).
- **RTX 5090** — the leaf counter places `FHADD` on FMA Lite (+128 per 128-instruction
  stream), explicitly not on the packed-two-lane FP16 pipe
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite).
- **Not measured**: `.SAT`, the `H1` extract selection and the uniform-source CLASS have no
  probe, and only the default RN form appears in the measured set.  The gap-2 ALU-Heavy value
  is read as the raw 16-bit payload here and as `Ra` on the B200 part
  ([`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) § FMA
  Heavy and Lite); the probe's inputs, where the half input equals the half result, do not
  separate the two readings.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` (`H0`/`H1` extract of `Ra`) + `F32` `Rc` → `F32` `Rd`, plus `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## Semantics

**Uniform-datapath FP32 fused multiply-add:** `URd = URa * URb + URc`.  Three uniform-register
sources, or one replaced by a 32-bit self-encoded immediate (the dumped `Sb`/`Sc` forms,
[63:32]); the `-`/`||` pair belongs to the sources, never to `URd`.  Modifier fields: `fmz`
[80],[76] (nofmz_hfma2 / FMZ / FTZ — the dump names this field family after the packed-half
form), `rnd` [79:78] (`Round1`, default RN), `sat` [77]; an invalid `fmz` value is an
`ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, pipe `udp_pipe` (`INST_TYPE_COUPLED_MATH`).

`UFFMA` has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  The half-precision sibling
`UFHFMA` reuses the same opcode and sets [81] = 1 / [82] = `mode16`; that attribute pair, not
a different opcode, selects the F16/BF16 arithmetic.

It is the uniform twin of the GPR `FFMA`, but not interchangeable evidence: fusion into one
rounding is established for `FFMA` on RTX 5090 (`0x56800003` as one rounding vs `0x56800002` as
`FMUL`+`FADD`, [`../../sm90/instr/ffma.md`](../../sm90/instr/ffma.md)), never for the uniform form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — in the 46-form sweep `UFFMA` takes exactly 261 clocks for
  256 independent operations, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — its `yield=0` one-warp figure is 0.975 inst/clock, and it is one of the eight
  mnemonics in the integer/logic/float/conversion/predicate mixed stream that takes the same
  261 clocks: "switching among integer, float, conversion and predicate functions introduces
  no observable mode-change bubble".
- **RTX 5090** — the probe spelling is `UFFMA URd, UR8, UR9, UR10`, all three sources inside the
  single row UR8--UR11; with cross-row sources the shared 128-bit row read, not the fused
  arithmetic, becomes the limiter (same note § INT, FP, and MIO consumers meet at the same URF
  read service).
- **Not measured on the sm_120 part** — the arithmetic: single rounding, `.SAT`, `.FMZ`/`.FTZ`
  and NaN handling are unverified for `UFFMA`, and no dependent latency is recorded
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) never reads a
  result).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: genuine single-rounding fusion (`(1+2^-23)*(1-2^-23)-1 = -2^-46 = 0xa8800000`, non-fused would be `0`), `.FMZ` (`inf*0+1 → 1.0`), and `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

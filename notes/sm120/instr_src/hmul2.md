## Semantics

**Packed FP16x2 multiply:** `Rd.h0 = Ra.h0 * Rb.h0` and `Rd.h1 = Ra.h1 * Rb.h1` — two
independent binary16 multiplies.  Unlike `HFMA2`/`HADD2` there is no accumulator
(`ISRC_C_SIZE = 0`): a clean two-source op with negate/absolute on both operands and a 2-bit
`ISWZA` swizzle on each (`H0_H0`/`H1_H1` broadcast the named halfword, `H1_H0` passes the lanes
through).  `ofmt` is `F16_V2`/`BF16_V2`, `fmz` uses the `FMZ_hfma2` enum, `sat` is a single bit
applying standard PTX/IEEE unit-interval clamping `clamp(x, 0.0, 1.0)` per lane (`NaN → +0.0`),
and `BF16_V2` forbids `.FMZ`/`.FTZ`/`.SAT`.  There is no MMA and no RELU variant.

The encoding is a stripped HFMA2: the `Rc` register at [71:64], `iswzC` at [82:81] and the `Rc`
negate/absolute bits [84]/[83] are gaps, and HFMA2's 3-bit `iswzB` collapses to a 2-bit `ISWZA`
at [61:60], so `Ra`/`Rb`/`Rd` sit at exactly the HFMA2 bit positions.  ptxas emits it directly
instead of lowering through an FMA: PTX `mul.f16x2` → `HMUL2 Rd, Ra, Rb`.

The sm_120 dump has `RR` 0x232, `RI` 0x832 and `RU` 0x1c32, each with a `fixed` ALT copy (6
CLASS); the sm_90 const-bank forms `RC` 0xa32 and `RCx` 0x1a32 are missing from it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the RRR form (opcode 0x232) is functionally verified
  ([`test_hadd2_hmul2.py`](../../../tests/asm_construct/test_hadd2_hmul2.py)): per-lane
  multiply `(2,5)*(3,7) = (6,35)`, negate/absolute on `Rb` giving `(-6,-35)`, and the swizzles
  `Ra.H1_H1 → (15,35)`, `Rb.H0_H0 → (6,15)`
  ([`sm90/instr/hmul2.md`](../../sm90/instr/hmul2.md) § Verified: semantics verified (SM120)).
- **RTX 5090 (GB202, sm_120)** — `nofmz` preserves denormal results (`denorm 0x1 × 2 = 0x2`,
  still denormal) while `.FTZ` flushes to 0; `.SAT` is standard unit-interval clamping
  `clamp(x, 0.0, 1.0)` per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`,
  `(1.0, 1.5) → (1.0, 1.0)`, `(NaN, -inf) → (0.0, 0.0)`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — the family counts once on `fmalite` **and** once on `fmaheavy` per instruction,
  about `0.5` inst/clock, and predicated-off forms still hold substantial math throttle
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Nsight Compute cross-check).
- **RTX 5090** — the packed result is broadcast to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy
  all at t+2; gap 1 reads the settled old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **Compiler behaviour (ptxas on the sm_90 dump)** — `mul.f16x2` and `__half2 a * b` stay
  `HMUL2 Rd, Ra, Rb`, unlike `add.f16x2` which becomes `HFMA2.MMA`; cublas-disassembled code
  emits the `.H0_H0`/`.H1_H1` swizzle suffixes directly.

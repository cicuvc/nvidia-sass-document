## Semantics

**Uniform-datapath integer→float conversion:** one 32-bit uniform source — a register `URb`, or a
32-bit immediate in [63:32] (`ui2f__IS_32b`, `ui2f__IU_32b`) — into one 32-bit uniform
destination. `dstfmt` [77:75] is `DSTFMT_F16_F32_BF16` (F16, F32, BF16; default F32), `srcfmt`
[85:84]+[74] is `SRCFMT_U32_S32` (U32/S32; default S32, hard-wired S32 in `IS_32b`), and `rnd`
[79:78] is `Round1` (RN, RM, RP, RZ; default RN). The remaining two of the five CLASSes,
`UR_16b` and `UR_8b`, convert one 16-bit half (`hsel`, H0/H1) or one 8-bit byte (`bsel`,
B0--B3) of the source uniform register. `IDEST_SIZE` 32, `ISRC_B_SIZE` 32, `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: `UI2F` has no sm_90 note and is absent from the sm_90 dump — the
sm_90 uniform ALU has no FP half ([`../index.md`](../index.md) § Blackwell-only instructions).
The scalar `I2F` reuses the `sz`/`stride` bit positions and its `Round1` set is silicon-verified
on SM120 for S32/U32/S16/U16 → F32 (RN default, `.RZ` = rnd=3)
([`../../sm90/instr/i2f.md`](../../sm90/instr/i2f.md) § Verified: silicon-verified semantics
(SM120)) — for the scalar instruction only, and not for the F16/BF16 destinations.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary, and "all tested conversion forms" keep that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2F.F32.S32 URd, UR8`, source in the single row
  UR8--UR11, so the figure is admission and not collection; three distinct source rows drop such
  a stream to about 0.333 inst/clock (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **Not measured on the RTX 5090 part** — no converted value of `UI2F` is read back: rounding
  modes, the F16 and BF16 destinations, the `hsel`/`bsel` sub-word selects and out-of-range
  inputs are unverified for this mnemonic, and the probe never waits for a result
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S32`/`U32 → F32`/`F16` under `.RN` (`0x7fffffff → 0x4f000000`) and `.RZ` (`0x7fffffff → 0x4effffff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

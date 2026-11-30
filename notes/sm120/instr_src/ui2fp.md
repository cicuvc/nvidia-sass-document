## Semantics

**Uniform-datapath integer→float conversion restricted to two rounding modes:** one 32-bit
uniform source (register `URb`, or a 32-bit immediate in [63:32] in the two `IR` classes) into a
32-bit uniform destination. Three CLASSes (`ui2fp__UUU`, `ui2fp__URsIR`, `ui2fp__URuIR`), and the
same `dstfmt` [77:75] / `srcfmt` [85:84]+[74] slots as `UI2F`, but `rnd` [79:78] is `RND_RN_RZ`:
only RN and RZ are legal, RM and RP have no legal encoding, and an invalid `dstfmt` or `rnd` is
an `ILLEGAL_INSTR_ENCODING_ERROR` in all three CLASSes. `IDEST_SIZE` 32, `ISRC_B_SIZE` 32,
`udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `I2FP` uses the same
`rnd` slot with the same two-mode set ("Rounding mode is RN (round-to-nearest) or RZ
(round-to-zero)") and the same `srcfmt` bit positions, and treats its `P` as packing that does
not apply to a single conversion
([`../../sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Semantics) — so `UI2FP` reads as the
two-mode sibling of `UI2F` rather than a different conversion. The dump states no arithmetic for
either mnemonic beyond the modifier names.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2FP.F32.S32 URd, UR8`; like every other conversion form
  in that sweep it keeps the one-op/clock slope, which the note reads as "no tested internal
  function has an initiation interval above one clock"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no converted value of `UI2FP` is read back: the RN vs
  RZ rounding difference, the F16/BF16 destinations and out-of-range inputs are unverified, and
  the probe never waits for a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S32 → F32` under `.RN` (`0x4f000000`) and `.RZ` (`0x4effffff`); patching missing `RM` (`1`) or `RP` (`2`) values faults `715` (`CUDA_ERROR_ILLEGAL_INSTRUCTION`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

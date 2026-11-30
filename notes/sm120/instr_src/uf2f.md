## Semantics

**Uniform-datapath float↔float format conversion:** one uniform source (a register, or a
32-bit self-encoded immediate) converted to one uniform destination, with both formats named
by a single 6-bit `dstfmt.srcfmt` field at [86:84]+[77:75].  The dump splits it into
`f32_downconvert`, `f32_upconvert` and `f32_upconvert_swap` — six CLASSes, the swap family
marked ALT — so the direction comes from the CLASS variant, not from the mnemonic.  Modifiers:
`ftz` [80] (noftz/FTZ), `rnd` [79:78] (`Round1`, default RN), and `hsel` (`HSEL`, default `H0`)
on the upconvert register class, which picks the half of the source word.  `IDEST_SIZE` is 32,
`ISRC_B_SIZE` is 16 or 32 depending on the class, and the only pipe is `udp_pipe`
(`INST_TYPE_COUPLED_MATH`).

`UF2F` has no sm_90 note and is absent from the sm_90 dump — the sm_90 uniform ALU has no FP
half ([`../index.md`](../index.md) § Blackwell-only instructions).  It is the uniform-register
counterpart of the MIO `F2F`, not a variant of it: the fixed uniform lane absorbs conversions at
one per clock, whereas 32-bit `F2F/F2I/I2F` sit on `mio_pipe`/`VQ_MUFU` at about 0.125
inst/clock ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family
admission and execution pipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2F` is in the conversion row of the 46-form sweep, and
  the note records that "`UIADD3.64` and the two-word-result `UIMAD.WIDE` retain that slope,
  as do two-UP-output `UPLOP3` and all tested conversion forms": 256 operations in exactly
  261 clocks, one per clock after a five-clock boundary
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2F.F16.F32 URd, UR8`, a single source in the
  UR8--UR11 row; cross-row sources change the measured rate through the shared 128-bit row
  read, not through the converter (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **Not measured on the sm_120 part** — the conversion itself: no rounding, `.FTZ`, NaN,
  denormal, `HSEL` or src/dst-format combination of `UF2F` has been checked on silicon.  The
  probe keeps "independent, dead UR destinations and never waits for their results"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `F32 → F16/BF16` writes low 16 bits with upper 16 bits zeroed (`0x00003e00`), and `F16/BF16 → F32` extracts `.H0`/`.H1` and widens to `F32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

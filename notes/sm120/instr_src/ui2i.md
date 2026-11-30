## Semantics

**Uniform-datapath integer→integer narrowing conversion:** `URd = truncate(URb)` from the fixed
source format S32 to a narrow destination, with saturation always on — the modifier slot is
`SATONLY` and the encoding carries no `SAT` bit. `op` [77:76] is only two bits wide and
`DSTFMT_i2i` has exactly four values (U8, S8, U16, S16), so the uniform form has no U32/S32
destination and no `_64` body; `srcfmt` is `S32ONLY`. Two CLASSes: register source
(`ui2i__URURUR_UUU`) and 32-bit immediate in [63:32] (`ui2i__URsIUR_URIR`). `IDEST_SIZE` 32,
`ISRC_B_SIZE` 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `I2I` has the same
shape — destination `insert` at [77:76], source always S32, saturation always on — and its
clamps were silicon-verified on SM120: U8 clamps to [0,255], S8 [-128,127], U16 [0,65535], S16
[-32768,32767], with no wrap
([`../../sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics
(SM120)). Those are the scalar instruction's numbers; the uniform form was never read back.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2I.S16.S32 URd, UR8`, one source in the single row
  UR8--UR11, so the timed body measures admission only (same note § Uniform RF is organized as
  20 rows of four 32-bit words); the body is at or below 256 instructions, which that note
  requires to stay away from the front-end/fetch increment
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no converted value of `UI2I` is read back: the clamp
  values, the four destination formats and out-of-range inputs are unverified for this mnemonic,
  and the probe never waits for a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.SAT` sign-extends `S8`/`S16` to 32-bit (`-200 → 0xffffff80`) and zero-extends `U8` (`300 → 0x000000ff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

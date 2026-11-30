## Semantics

**Uniform-datapath float→integer conversion:** one uniform source (a register, or an immediate
in the `Ib_*` classes — `Ib_16b` constrains it to `F16Imm(64)`) into one 32-bit uniform
destination.  Three format controls: `dstfmt` ([76:75]+[72], `DSTFMT_U8_S8_U16_S16_U32_S32`,
default S32), `srcfmt` (`cop` [86:84]; the 16-bit/bf16 CLASSes leave it implicit, and the
register ones carry `hsel`, default `H0`, instead), and `rnd` (`Round3` [79:78], default `ROUND`).
`ntz` [77] and `ftz` [80] are independent flags.  The 12 CLASSes are six operand shapes (`IU_32b`,
`Ib_16b`, `Ib_bf16`, `URb_32b`, `URb_16b`, `URb_bf16`) plus their `_swap` alternates; an invalid
`hsel` is an `ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, `ISRC_B_SIZE` 16 or 32, `udp_pipe`.

The bit layout ([86:84] `cop`, [80] `ftz`, [79:78] `stride`, [77] `ntz`, [76:75]‖[72] `dstfmt`)
is the one the scalar `F2I` uses, and the sm_90-side note documents the four `rnd` values as
ROUND = nearest-even, FLOOR, CEIL, TRUNC — verified there for the scalar form on SM120
([`../../sm90/instr/f2i.md`](../../sm90/instr/f2i.md) § Verified: silicon-verified semantics
(SM120)).  `UF2I` itself has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  ptxas emits it in descriptor
and TMA lowering as `UF2I.U32.CEIL.NTZ` ([`../../sm90/instr/ldg.md`](../../sm90/instr/ldg.md)
§ Semantics) and as `UF2I.U32.TRUNC.NTZ` after a `UFMUL`
([`../../sm90/arch/cache_descriptor.md`](../../sm90/arch/cache_descriptor.md) § When is the
descriptor generated dynamically?).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2I` is in the conversion row of the 46-form sweep: 256
  independent operations in exactly 261 clocks, one per clock after a five-clock timing
  boundary, and "all tested conversion forms" keep that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2I.S32.F32.TRUNC URd, UR8`, one source in the
  UR8--UR11 row, so the figure is admission rather than conversion latency (same note § Uniform
  RF is organized as 20 rows of four 32-bit words).
- **Not measured on the sm_120 part** — no conversion result of `UF2I` has been checked on
  silicon: rounding modes, `.NTZ`, `.FTZ`, out-of-range and NaN behaviour are unverified for this
  mnemonic, and no UF2I→consumer latency is recorded (the probe never reads a result,
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `ROUND` (RN-even), `FLOOR`, `TRUNC`, `.NTZ` (`NaN → 0`), and `U8` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

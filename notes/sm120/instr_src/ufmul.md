## Semantics

**Uniform-datapath FP32 multiply:** `URd = URa * URb`, with the second source replaceable by a
32-bit self-encoded immediate ([63:32]).  Two dumped CLASSes, both `IDEST_SIZE` 32 with a
uniform-register destination only, `INST_TYPE_COUPLED_MATH` on `udp_pipe`.  Modifier fields:
`fmz` [80],[76] (nofmz_hfma2 / FMZ / FTZ), `scale` (`cop` [86:84], default `noscale`), `rnd`
[79:78] (`Round1`, default RN), `sat` [77] (nosat); invalid `fmz` or `scale` values are
`ILLEGAL_INSTR_ENCODING_ERROR`s.

`scale` is the scalar `FMUL`'s power-of-two field at the same position: that note documents the
`cop` [86:84] enum as ÷2/÷4/÷8 and ×2/×4/×8 scaling defaulting to `noscale`, exact on sm_120
silicon ([`../../sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Modifiers / § Verified (SM120
bit-level verification, 2026-08)); no equivalent test exists for `UFMUL`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions); the F16/BF16 sibling `UFHADD` reuses
the `UFADD` opcode, so there is no half-precision `UFMUL` spelling in the dump.  ptxas emits it as
`UFMUL UR4, fr, 15.99` to scale a `createpolicy` fraction, then `UF2I.U32.TRUNC.NTZ`, `<<4`, `&0xf0`
([`../../sm90/arch/cache_descriptor.md`](../../sm90/arch/cache_descriptor.md)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations take
  exactly 261 clocks, i.e. `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — with `yield=0` one warp reaches 0.975 inst/clock on `UFMUL` (measured alongside
  `UFADD`, `UFFMA`, `UIMNMX`), and the 261 clocks "contain a five-clock timing boundary rather
  than a 1.0195-clock initiation interval".
- **RTX 5090** — the probe spelling is `UFMUL URd, UR8, UR9`, both sources in the single row
  UR8--UR11; a two-row source pair costs about 0.5 inst/clock and three rows about 0.333, so row
  count is the read-side limit (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the sm_120 part** — the arithmetic: no rounding, `.SAT`, `.FMZ`/`.FTZ`,
  denormal or NaN result of `UFMUL` has been checked on silicon, and no dependent UFMUL→consumer
  latency is recorded ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)
  never reads a result).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `inf*0 → 0x7fffffff` (canonical qNaN), `.FMZ` (`inf*0 → 0.0`), and `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

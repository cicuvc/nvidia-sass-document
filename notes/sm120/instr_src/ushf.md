## Semantics

**Uniform funnel shift** — the uniform twin of `SHF`:
`USHF[.L|.R][.C|.W][.LO|.HI][.U32|.S32|.U64|.S64] URd, URa, URb|imm, URc` shifts the funnel
`{URc high, URa low}`.  `.LO`/`.HI` select which of the two result words is written, so a
plain `USHF` is a 32-bit operation over a wider funnel.  `.C` clamps the count to
`min(k, 32)`, `.W` wraps it (`k & 31`), and `.S32` sign-fills an arithmetic right shift.

The sm120 dump has three CLASSes: `URd, URa, URb, URc`; the same with an immediate count; and
one whose count is a register with the other source taken from the immediate `Sa` field.
Modifier fields: `dir` [76] (L/R), `cw` [75] (C/W), `fmt` [74:73] (U32/S32/U64/S64), `hilo`
[80] (LO/HI); the guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the two outer result words drop the cross-word funnel bits,
  unlike regular `SHF`: `L.LO = URa << n` (no `URc` bits shifted in) and `R.HI = URc >> n`
  (no `URa` bits), while `L.HI`/`R.LO` are full funnels.  Verified across `n=0..31`,
  discriminators, `.W` wrap, `.S32` and the immediate-shift form
  ([`sm90/instr/ushf.md`](../../sm90/instr/ushf.md) § Semantics,
  [`test_ushf.py`](../../../tests/asm_construct/test_ushf.py)).
- **RTX 5090 (GB202)** — pipe level: `USHF` is one of the logic/shift forms in the 46-form
  coupled-UDP sweep, where every representative takes exactly 261 clocks for 256 independent
  operations — one instruction per clock per subcore
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

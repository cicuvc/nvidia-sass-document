## Semantics

**Uniform-datapath FP32 compare written to a uniform register:** `@UPg
UFSET.BF.<fcomp>[.<bop>] URd, URa, URb, [!]UPp` compares two uniform sources and writes the
boolean; its operand and modifier layout is the GPR [`FSET`](../../sm90/instr/fset.md)'s
transplanted onto uniform registers and predicates.  `fcomp` [79:76] is the 16-value FP
compare enum, `bop` [75:74] (field name `iswzA`) is AND/OR/XOR with INVALID3 illegal, `ftz` is
[80], the sources carry `-`/`||`, and the single `UPp` slot [89:87]/[90] is where `FSET`'s `Pp`
sits — the one predicate operand the Bop reads and the compare writes, so `UFSET … , UPT`
discards the predicate write.  `.BF` (BFONLY) has no bit of its own: as for
`FSET`, the dump has no `.BF`-less spelling.

Four CLASS: register/immediate × full/`_simple`, where `_simple` drops the Bop and `UPp`
altogether and the immediate replaces `URb` in `Sb` [63:32].  `IDEST_SIZE` 32, pipe `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.  Blackwell-only ([`index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, the shared `T(N) = N + 5` slope, in the sweep's "floating point" row next
  to `UFADD`, `UFMUL`, `UFFMA`, `UFMNMX` and `UFSEL`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSET.EQ URd, UR8, UR9`: both sources in one row and no
  predicate read back
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — the boolean output format is measured only for the GPR form: `FSET` writes
  **1.0f (`0x3f800000`)** for TRUE and 0 for FALSE, with FCMP/Bop semantics identical to
  `FSETP` ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Verified (SM120 bit-level
  verification)).  It was not repeated for `UFSET`.
- **Not measured on the sm_120 part** — every `UFSET`-specific result: the register polarity,
  the `fcomp`/`bop` matrix, `.FTZ`, the `Sb` form and the `_simple` alternates.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: always writes FP32 `1.0` (`0x3f800000`) / `0.0` (both `UFSET` and `UFSET.BF`), combining `cmp <bop> UPp` across `AND`/`OR`/`XOR` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

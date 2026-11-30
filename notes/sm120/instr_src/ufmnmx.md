## Semantics

**Uniform-datapath FP32 min/max:** compares two uniform sources and writes both the selected
value to `URd` and the comparison result to a uniform predicate — `:URd … URa, URb, [!]:UPp`,
the second source replaceable by a 32-bit immediate ([63:32]).  The predicate slot is `Pp`
[89:87] with a negate bit at [90] (`[!]`); nothing in the dump says which polarity is min.  The
two `_pred` CLASSes add a *second* uniform-predicate output (`UPu`, gated by `/is_A`) ahead of
the sources.  Modifiers: `ftz` [80], `nan` [81] (nonan/NAN), `xorsign` [82]; `IDEST_SIZE` 32,
`udp_pipe` (`INST_TYPE_COUPLED_MATH`).

Blackwell-only in this repo: `UFMNMX` has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  The scalar GPR `FMNMX` is a
different instruction, but it shares this modifier vocabulary and *is* verified on sm_120
silicon — `PT` = MIN, `!PT` = MAX, default `nonan` behaves as IEEE-754-2008 minNum/maxNum,
`.NAN` propagates a canonical `0x7fffffff`, `min(+0,-0) = -0`, `max(+0,-0) = +0`, `.XORSIGN`
forces `sign(Ra) XOR sign(Rb)`, `.FTZ` flushes denormal inputs and results
([`../../sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Verified (SM120 bit-level
verification)).  None of it was repeated for the uniform form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFMNMX URd, UR8, UR9, UPT`: predicate destination
  disabled with `UPT`, both sources in the single row UR8--UR11, so the timed body measures
  admission only.  It sits in the sweep's "floating point" row next to `UFADD`, `UFMUL`,
  `UFFMA`, `UFSEL` and `UFSET`.
- **RTX 5090** — as a UDP consumer it pays the shared row service: one 128-bit URF row per clock
  per subcore, with same-subcore `IADD3`/`FFMA`/MIO UR sources delaying a three-row sensor even
  when false-predicated (same note § INT, FP, and MIO consumers meet at the same URF read service).
- **Not measured on the sm_120 part** — min/max sense selection, the predicate result, NaN and
  ±0 handling, `.XORSIGN` and the `_pred` two-predicate classes are unverified for `UFMNMX`; the
  probe never reads a result
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `UPT` = MIN, `!UPT` = MAX, default ignores NaN, `.NAN` propagates canonical `0x7fffffff`, and `.IS_A` sets `UPu = 1` iff `URa` was selected ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

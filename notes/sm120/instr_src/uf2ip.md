## Semantics

**Uniform-datapath packed float→integer conversion:** three uniform sources — `URa`, `URb`
([71:64]) and a third operand that is either a register `URc` or a 32-bit immediate `Sc`
([63:32]) — into one 32-bit uniform destination.  Three dumped CLASSes (`RRI`, `URIUR`,
`UUU`) and no const-bank or uniform-GPR source form.  Format controls: `dstfmt` is only 2 bits
wide here (`op` [77:76]) and the dump gives `UF2IP` *no* `srcfmt` field at all — the source
format is not selectable.  Modifiers: `rnd` (`Round3` [79:78], default `ROUND`), `ntz` [74],
`relu` [75], `extract` [72] (HSEL, default `H0`).  The legality table is informative about the
destination set: `.RELU cannot be specified for unsigned destination type` is a dumped
`ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, all three sources 32-bit, `udp_pipe`.

The `P` is packing rather than a wider datapath: the scalar sibling `F2IP` documents that its
three-register variants "support packing: merge two 8-bit values into the 32-bit destination"
([`../../sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics), and `UF2IP` has the same
three-source shape.  The uniform form is otherwise unexplained by the dump; it has no sm_90
note and is absent from the sm_90 dump ([`../index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2IP` is in the conversion row of the 46-form sweep (256
  independent operations in exactly 261 clocks, one per clock after a five-clock boundary), and
  it is additionally one of the eight mnemonics in the integer/logic/shift/float/conversion/
  predicate mixed stream that takes the same 261 clocks — no mode-change bubble
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2IP.S8.F32.TRUNC URd, UR8, UR9, UR10`, the three-source
  form with everything in the UR8--UR11 row; placing the same sources in three rows drops the
  shared row service to about 0.333 inst/clock (same note § Uniform RF is organized as 20 rows
  of four 32-bit words).
- **Not measured on the sm_120 part** — no conversion or packing result of `UF2IP` has been
  checked on silicon (rounding, `.NTZ`, `.RELU`, `.EXTRACT` lane selection, saturation,
  out-of-range and NaN inputs are all unverified); the probe keeps "independent, dead UR
  destinations and never waits for their results"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: identical packing order to `UI2IP` (`URa` in `[15:8]`, `URb` in `[7:0]`, `URc.H0`/`H1` in `[31:16]`), `S8`/`U8`, `ROUND`/`TRUNC`, and `.RELU` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

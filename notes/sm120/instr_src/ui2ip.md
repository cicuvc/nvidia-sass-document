## Semantics

**Uniform-datapath packed integer→integer conversion:** three uniform source slots — `URa`
[31:24], `URb` [39:32] (replaceable by a 32-bit immediate in [63:32]) and `URc` [71:64] — into
one 32-bit uniform destination. `dstfmt` [78:76] is `DSTFMT_i2i` (U8, S8, U16, S16 only),
`satrelu` (slot `iswzA`, [75:74]) has three legal values (nosatrelu, SAT, SATRELU/RELU), and
`extract_limited` (slot `memType`, [73:72]) selects the H0/H1 half. Two legality rules are
dumped: `EXTRACT` is only allowed with an 8- or 16-bit destination, and `.RELU` is not allowed
with an unsigned destination. Six CLASSes: the base family plus `_24` and `_28`, each in a
three-register and an immediate form. `IDEST_SIZE` 32, all sources 32-bit, `udp_pipe`.

The `_24`/`_28` families are the 4-bit and 2-bit packing densities of the scalar `I2IP`, which
packs several destination elements into one 32-bit register from a single S32 source, and the
`P` is that packing ([`../../sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics). The
uniform form widens the source to three slots; which slot supplies the value and what the other
two contribute is *not* stated by the dump and no test assigns it. Blackwell-only here: no
sm_90 note, absent from the sm_90 dump ([`../index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2IP.S8.S32 URd, UR8, UR9, UR10`, the three-source form
  with every source in the UR8--UR11 row; the same three sources in three distinct rows cost
  about 0.333 inst/clock, so a three-UR operand pitch is what makes packed conversion expensive,
  not the conversion body (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the RTX 5090 part** — no packed result of `UI2IP` is read back: packing
  order, saturation, `.RELU`, the `EXTRACT` half and the `_24`/`_28` densities are all unverified
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).

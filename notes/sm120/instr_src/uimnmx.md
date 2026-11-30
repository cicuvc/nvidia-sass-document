## Semantics

**Uniform-datapath integer min/max with two predicate results:** `UPu, UPv, URd, URa, (URb|Sb),
[!]UPp, [!]UPq`. Field map: two leading predicate slots `Pu` [83:81] and `cop` [86:84], destination
`URd` [23:16], sources `URa` [31:24] and `URb` [39:32] or a 32-bit immediate in [63:32], the
min/max selector `Pp` [89:87] with a negate bit at [90], and the force-select input `Pq` [79:77]
with a negate bit at [80]. `fmt` (slot `space`, [74:73]) picks the width — U32/S32 in the 32-bit
CLASSes (default S32), U64/S64 in the `_64` ones — giving eight CLASSes: {32-bit, `_64`} ×
{three-register, immediate} × {two-predicate, `_nopred`}; `_64` raises `IDEST_SIZE`/`ISRC_*` to 64
and adds the dump's own `MISALIGNED_REG_ERROR` conditions for aligned uniform pairs. `udp_pipe`.

The operand list mirrors the 6-operand scalar `IMNMX` that Blackwell added, and *that* form was
measured on RTX 5090 silicon (66-case battery, all pass): `comp = (Ra <= Rb)`, then `comp |= Pq`;
`Pp = PT` (min) gives `Rd = comp ? Ra : Rb`, `Pp = !PT` (max) gives `Rd = comp ? Rb : Ra`; `Pu`
reports "`Ra` is the result source" and `Pv = (Ra != Rb) OR Pq`
([`../../sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 (Blackwell+) extended
form) — the scalar model, not a `UIMNMX` measurement.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one op/clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — it is one of the four forms the fixed-throughput table measures at 0.975
  inst/clock (`UFADD`, `UFFMA`, `UFMUL`, `UIMNMX`), and its source-number/destination-parity
  sweeps belong to the URF row model: two distinct source rows give about 0.5 inst/clock, three
  about 0.333 (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **RTX 5090** — the probe spelling is `UIMNMX URd, UR8, UR9, UPT`, both sources in the single row
  UR8--UR11 with the predicate destination disabled, so the timed body isolates the compare from
  operand collection; `UIMNMX` is also an `OPS` entry of the row/actor probe
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py),
  [`probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py)).
- **Not measured on the RTX 5090 part** — the min/max sense, the `Pu`/`Pv` results, the `_64` and
  `_nopred` CLASSes and the `[!]` polarities are unverified for `UIMNMX`; no result is read back.

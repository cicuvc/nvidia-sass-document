## Semantics

**Uniform warp vote / ballot.**  `VOTEU[.ALL|.ANY|.EQ] URd, UPu, [!]Pp` performs the same
warp reduction as `VOTE` over the per-lane predicate `Pp`, but lands the results in uniform
storage: the 32-bit ballot mask (bit `L` = lane `L`'s effective `Pp`) in uniform register
`URd`, and the vote boolean in uniform predicate `UPu`.  `voteop`[73:72] picks the reduction
(ALL=0 AND, ANY=1 OR, EQ=2 all-active-equal; 3 is illegal, `ILLEGAL_INSTR_ENCODING_ERROR`),
`URd` defaults to URZ, the PTX `membermask` is dropped, and `Pp` may be negated.  ptxas
chooses it only when the ballot/vote result is warp-uniform: `__activemask()` lowers to
`VOTEU.ANY URd, UPT, PT` (source `Pp`=PT, so every active lane votes true).

Single CLASS `voteu_`, opcode `0x886` (`VOTE` 0x806 + bit7), `udp_pipe`,
`INST_TYPE_COUPLED_MATH` with scoreboards pinned to 7 (fixed latency).  `voteop`/`Pu`/`Pp`/
`Pp`-negate sit at the same bit positions as VOTE; only the destination field changes —
uniform register `URd`[21:16] (6-bit) instead of the 8-bit `Rd`, and uniform predicate `UPu`
instead of `Pu`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the ballot is a per-lane mask, *not* the VOTE-style
  0xFFFFFFFF/0 reduction mirror: `P0 = (tid<8)` gives 0x000000FF with ANY/ALL/EQ reductions
  UP0 = 1/0/0, `!P0` gives 0xFFFFFF00, and all-true/all-false/EQ-half cases were checked
  ([`sm90/instr/voteu.md`](../../sm90/instr/voteu.md) § Conclusion; probe
  [`test_voteu.py`](../../../tests/asm_construct/test_voteu.py)).
- **RTX 5090** — real code confirms the `__activemask()` lowering: `VOTEU.ANY UR4, UPT, PT`;
  round-trip encodings cover the ALL/EQ modes and the omitted-`URd` (URZ) text form
  (decoder [`decode_voteu.py`](../../../tools/decode_voteu.py)).
- **RTX 5090** — `UPu` really writes the uniform predicate register file: a preceding
  `VOTEU.ANY UP2, PT` makes `UP2UR` read bit 2 set (mask 4), so the two instructions compose
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics).
- **Not measured on the sm_120 part** — no latency or cadence probe exists for VOTEU; the
  1-cycle `UPu` producer row is the ISA latency-table claim, and the RTX 5090 fixed-`udp_pipe`
  throughput figure (0.975 inst/clock) must not be extended to VOTEU merely because it shares
  the pipe name ([`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes).

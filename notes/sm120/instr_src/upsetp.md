## Semantics

**Uniform predicate-set-predicate: predicate logic of uniform predicates alone.**  `upsetp_`
combines three uniform predicates `UPp`, `UPq`, `UPr` — each with optional `!` inversion —
through two boolean ops (`bop0`, `bop1`, each AND/OR/XOR) left-associatively and writes `UPu`
[83:81] and `UPv` [86:84]:

- `UPu = (([!]UPp) <bop0> ([!]UPq)) <bop1> ([!]UPr)`
- `UPv = (!([!]UPp) <bop0> ([!]UPq)) <bop1> ([!]UPr)`

`upsetp_simple_` drops `bop1`, `UPr`, and `UPv` (`UPu = ([!]UPp) <bop0> ([!]UPq)`).  Neither a
register source nor a register destination exists — the class declares no
`ISRC_*_SIZE`/`IDEST_SIZE` — so its only data field is the 16-bit `lop` at
[76:72]+[66:64]+[23:16], filled from `TABLES_op_4(bop0,bop1,UPp@not,UPq@not,UPr@not)`.
Predicate fields: `Pp` [89:87], `Pq` [79:77], `UPr` [70:68], `cop` [86:84], `Pu` [83:81].

Two CLASS over one opcode (`0x89c`), `udp_pipe`, `INST_TYPE_COUPLED_MATH`, and `SIDL_NAME` is
`SIDL_NAMES@UPLOP3_0` — the encoder lowers it onto the 0-register `UPLOP3` hardware.  The sm_90
dump carries the same two CLASS with the same operand shapes and opcode
([`sm90/instr/upsetp.md`](../../sm90/instr/upsetp.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 9 `(bop0, bop1)` combinations in `{AND, OR, XOR}²` across
  the full 8-state `(UPp, UPq, UPr)` truth table, `!` operand inversion, and all 3 `_simple`
  forms are silicon-verified against the left-associative two-output equations above
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — `UPSETP` is one of the 46 coupled-UDP forms for which 256
  independent operations take exactly 261 clocks, `T(N) = N + 5` after a five-clock timing
  boundary — one operation per clock, in the sweep's "uniform predicate" row with `UISETP`,
  `UFSETP`, two-output `UPLOP3` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

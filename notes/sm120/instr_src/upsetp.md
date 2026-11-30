## Semantics

**Uniform predicate-set-predicate: predicate logic of uniform predicates alone.**  `upsetp_`
combines three uniform predicates `UPp`, `UPq`, `UPr` — each with `!` inversion — through two
boolean ops (`bop0`, `bop1`, each AND/OR/XOR) and writes `UPu` [83:81] and `UPv` [86:84];
`upsetp_simple_` drops the second op and the `UPv` output.  Neither a register source nor a
register destination exists — the class declares no `ISRC_*_SIZE`/`IDEST_SIZE` — so its only
data field is the 16-bit `lop` at [76:72]+[66:64]+[23:16], filled from
`TABLES_op_4(bop0,bop1,UPp@not,UPq@not,UPr@not)`.  The dump does not spell out how the two ops
nest and no measured note settles it, so read the emitted `lop` rather than assuming a
left-to-right form; this is the same caution the GPR twin [`PSETP`](psetp.md) carries.
Predicate fields: `Pp` [89:87], `Pq` [79:77], `UPr` [70:68], `cop` [86:84], `Pu` [83:81].

Two CLASS over one opcode, `udp_pipe`, `INST_TYPE_COUPLED_MATH`, and `SIDL_NAME` is
`SIDL_NAMES@UPLOP3_0` — the encoder treats it as the 0-register form of the uniform
predicate-logic hardware.  The sm_90 dump carries the same two CLASS with the same operand
shapes and opcode ([`sm90/instr/upsetp.md`](../../sm90/instr/upsetp.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing `UPSETP`-specific is measured: no test drives its
  `bop0`/`bop1` combinations or reads a resulting predicate; the silicon evidence is pipe-level
  only.
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that does apply: `UPSETP` is one of the 46
  coupled-UDP forms for which 256 independent operations take exactly 261 clocks, `T(N) = N + 5`
  after a five-clock timing boundary — one operation per clock, and it sits in the sweep's
  "uniform predicate" row with `UISETP`, `UFSETP`, two-output `UPLOP3` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UPSETP.AND UP0, UP2, UP3`, with non-overlapping fixed
  input/output uniform predicates so the timed body has no predicate RAW chain
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)); no result
  is read back.

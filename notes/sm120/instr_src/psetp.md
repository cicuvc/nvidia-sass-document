## Semantics

**Predicate-set-predicate: predicate logic of predicates alone.**  `psetp_` combines three
input predicates `Pp`, `Pq`, `Pr` — each with `!` inversion — using two boolean ops
(`/bop0`, `/bop1`, each `AND`/`OR`/`XOR`) and writes `Pu` and `Pv`.  `psetp_simple_` drops the
second op and the `Pv` output (only `Pu`, `Pp`, `Pq`); `psetp_uniform_` takes its third input
from a uniform predicate `UPr` [70:68] instead of a regular one.  There is neither a register
source nor a register destination — `ISRC_*_SIZE` and `IDEST_SIZE` are all 0 — so the dump's
only data field is the 16-bit `lop` at [76:72]+[66:64]+[23:16], filled from
`TABLES_op_4(bop0, bop1, Pp@not, Pq@not, Pr@not)`.  The dump does not spell the nesting of the
two ops; no measured note establishes it either, so read the emitted `lop` value rather than
assuming a left-to-right form.

The dumped sm120 form is the same 3 CLASS as sm_90 over the single opcode `0x81c`
(`psetp_`, `psetp_simple_`, `psetp_uniform_`) and the two dumps' shapes/opcodes are
**identical** (*sm_90 ↔ sm_120*), so the sm_90 encoding tables apply unchanged
([`sm90/instr/psetp.md`](../../sm90/instr/psetp.md)).  Its `SIDL_NAME` is `SIDL_NAMES@PLOP3_0`
— the encoder treats it as the 0-register form of the same predicate-logic hardware.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `PSETP` on **ALU Heavy** (with
  `P2R`/`R2P`/`PLOP3`), while the compare-and-set predicate producers `FSETP`/`ISETP` are
  ALU Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite
  hierarchy).
- **RTX 5090** — as an arithmetic ALU-Heavy predicate producer: gap 2 into the ALU-Heavy
  `P2R` predicate-file read (the local loopback), 3 fine / 4 coarse into an ALU-Lite selector,
  and 7 fine / 12 coarse into an instruction guard or a CBU branch
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — no semantic battery exercises the `bop0`/`bop1` combinations themselves: the
  measured facts are the class-level predicate timings, shared with `IADD3.Pu`, `PLOP3` and
  `HSETP2` ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).

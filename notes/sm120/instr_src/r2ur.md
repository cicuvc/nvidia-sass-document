## Semantics

**GPR → uniform register, with a nonconformity mask:** `R2UR [Pu,] URd, Ra` moves one per-lane GPR
into a uniform register by capturing the value of the **first active lane**
([`sm90/instr/r2ur.md`](../../sm90/instr/r2ur.md) § Semantics); producing one uniform value from 32
lanes is why it is coupled and slow, and `Pu[83:81]` is the optional destination predicate (`PT`).

4 CLASS over one opcode `0x2ca`: `r2ur__noOR`/`r2ur__OR` (`OR` at [84]) plus the sm_120-only
`r2ur_nonconformity__*` pair adding `nonconformity`[87:86] = FILL (1) / BROADCAST (2).  `URd` is
8-bit at [23:16] (6-bit on sm_90), `Ra` at [31:24], `src_rel_sb`/`dst_wr_sb` pinned `*7`,
`MIN_WAIT_NEEDED` 0 — nothing scoreboards the result, so consumers pad statically.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the capture is the first active lane: a full warp yields lane 0's
  value, `@P0` with lanes 8..31 active lane 8's (9), `@!P0` (lanes 0..7) lane 0's
  ([`sm90/instr/r2ur.md`](../../sm90/instr/r2ur.md) § Semantics).
- **RTX 5090** — `.OR`, `.FILL`, `.BROADCAST` and `.OR.FILL` are **not** reductions: all behave
  identically to the plain form on uniform and divergent sources and full or partial masks; the
  real cross-lane OR is `REDUX.OR` (control probe `OR(1..32) = 0x3F`).
- **RTX 5090** — `Pu` is a per-lane, write-1-only "differs from the captured value" mask: a
  divergent source with `P0` preset 0 gives `Pu = (0, 1×31)` (the elected lane keeps its bit),
  preset 1 gives `1×32`, and `(laneid&8) ? 0xAA : 0x55` gives `0×8, 1×8, 0×8, 1×8`; a uniform
  readback collapses it to the elected lane's bit, so it must be read per-lane (`P2R` + store).
- **RTX 5090** — the `Pu` RAW path needs static padding: `WAIT1..3_END_GROUP` is stale,
  `WAIT4`/`WAIT5_END_GROUP` is correct at zero filler, `usched=0` (`OFF_DECK_DRAIN`) always
  correct, the `yield`/`trans` flavours change nothing, and `usched=16` is rejected as illegal.
- **RTX 5090** — the GPR source is collected **early** while `URd` takes the slow coupled path:
  latency-table gaps of 6 for `IADD3`/`FADD`/`HADD2` give first reliable fresh gaps of 2, 3 and 3,
  overwriting `Ra` right after `R2UR` leaves the old value in every run, and the UR result takes
  the full 13–15 cycles ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed GPR producers
  forward into the R2UR entrance).

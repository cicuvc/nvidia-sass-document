## Semantics

**Special register → uniform register:** `S2UR URd, SRa` writes the special register selected by
the 8-bit index `SRa[79:72]` into uniform register `URd`; it is the uniform-datapath sibling of
`S2R`, used when the SR value is warp-uniform (`blockIdx`, `SR_CgaCtaId`) and consumed on the
uniform datapath ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).  It is decoupled
— `INST_TYPE_DECOUPLED_RD_WR_SCBD` on `udp_pipe`, `VIRTUAL_QUEUE = $VQ_SR2UR` — so a consumer
waits the write scoreboard instead of padding; `IDEST_SIZE`/`ISRC_A_SIZE` are 32 and
`MIN_WAIT_NEEDED` is 1.

1 CLASS in the sm120 dump (`s2ur_`, one opcode), `URd` 8-bit at [23:16] and `SRa` at [79:72], with
`dst_wr_sb` the write scoreboard; conditions are a `URd` range check and the rule that special
registers 84/85 (`SR_ESR_PC`/`_HI`) must not be read in user mode.  In the sm_90 latency file
`S2UR` sits in `R2UR_S2UR`/`OP_R2UR` with URd-producer latency 1 (`VQ_SR2UR`), so unlike `R2UR` it
needs nothing beyond its scoreboard.  Not every SR read uses it: `clock()`/`clock64()` lower to
`CS2R`, and `blockDim`/`gridDim` usually come from the constant bank.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `SR_CTAID.X` tracks the block index and is identical to the `S2R`
  read in every probed configuration, `SR_CTAID.Y` is 0 at grid Y=1, `SR_CLOCKLO` is nonzero, and
  `SR_LANEID` reads a per-warp value
  ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).
- **RTX 5090** — a harness caveat rather than an instruction fact: the per-block store had to use
  a fixed address because the GPR-pipe `S2R`/`IMAD` addressing path races, `IMAD`'s result
  scoreboard being pinned `*7`.
- **RTX 5090** — no throughput number covers `S2UR`: the one-op/clock uniform sweep in
  [`../udp_urf_topology.md`](../udp_urf_topology.md) is stated for the coupled scalar UDP class,
  and the note says its results must not be applied to the decoupled producers (`R2UR`,
  `S2UR`/`CS2UR`, `REDUX`, `LDCU`) merely because their pipe label is `udp_pipe`.
- **RTX 5090** — the result value is what is silicon-verified; dependent-latency behaviour comes
  from the latency tables and is not re-measured, and no host has measured `S2UR` on sm_90 silicon.

## Semantics

**Warp-wide integer reduction into a uniform register.**  `REDUX URd, Ra` reduces the
per-lane source `Ra` across the warp's *active* lanes in one instruction and writes the
warp-uniform result to `URd`; it is the SASS lowering of PTX `redux.sync`
(`__reduce_{add,min,max,and,or,xor}_sync`).  `op`[80:78] selects AND=0 (the default, so a
bare `REDUX` means AND), OR=1, XOR=2, SUM=3, MIN=4, MAX=5; 6 and 7 are illegal
(`ILLEGAL_INSTR_ENCODING_ERROR`).  `sz`[73] = U32=0 (hidden) / S32=1 is only meaningful for
MIN/MAX, where it picks the signed versus unsigned compare.  The PTX `membermask` is
dropped — there is no mask operand, only the hardware active-lane mask.

Single CLASS `redux_`, opcode `0x3c4`, `URd`[21:16] (6-bit uniform dest), `Ra`[31:24]
(per-lane source, ≠ R254), `dst_wr_sb`[112:110].  It is `INST_TYPE_DECOUPLED_RD_WR_SCBD`
with `VIRTUAL_QUEUE = $VQ_REDUX`, so the `udp_pipe` label is nominal: the producer is
decoupled and its consumer must wait the write scoreboard, not stall cycles.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — direct SASS verification with lane values 1..32 gives
  AND = 0, OR = 0x3F, XOR = 32, SUM = 528, MIN.U32 = 1, MAX.U32 = 32; a 16-lane warp SUMS to
  136 and a `@P1`-guarded reduction over 8 live lanes SUMS to 492, i.e. only active lanes
  contribute ([`test_redux.py`](../../../tests/asm_construct/test_redux.py), comment
  "Direct SASS verification on sm_120 / RTX 5090").
- **RTX 5090** — signedness lives in `sz`, not in `op`: with lane 0 = 0x80000000 and the
  other lanes = their lane ids, MIN.U32 = 1 and MAX.U32 = 0x80000000 while MIN.S32 =
  0x80000000 and MAX.S32 = 31.
- **RTX 5090** — the result is delivered through the write scoreboard, not fixed latency:
  the probe claims SB2 on the REDUX and makes the first `MOV Rd, UR16` consumer wait it with
  `req={2}`.
- **No latency or cadence measurement is recorded** for REDUX: the sm_90 reference note is
  encoding-only and rated low confidence, and the RTX 5090 `udp_pipe` throughput results
  (0.975 inst/clock) are explicitly stated **not** to apply to decoupled REDUX merely because
  of the shared pipe name ([`sm90/instr/redux.md`](../../sm90/instr/redux.md) § Conclusion;
  [`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes).  Decoder:
  [`decode_redux.py`](../../../tools/decode_redux.py).

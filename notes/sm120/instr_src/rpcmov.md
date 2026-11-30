## Semantics

**The only door to the return-PC register.**  `RPCMOV` moves between a GPR or uniform register and `RPC`,
the otherwise-unreachable return-PC slot that `CALL`/`RET` maintain.  Six CLASSes in the sm_120 dump: read
one half into a GPR — `RPCMOV.32 Rd, Rpc.LO|Rpc.HI`, opcode `0x353`, `IDEST_SIZE = 32`; write one half from
a GPR, a uniform register or an immediate (`0x352` and the `URb`/immediate siblings); or write the whole
`Rpc` from an immediate (`0x954`, `Sb` = 55 bits at [80:34]+[23:16] with `SCALE 4`, the same shape as
`CALL.ABS`) or from a uniform-register pair (`0x1d54`).  The 64-bit destination is `RPCONLY`: there is no
64-bit read CLASS, so a 64-bit read is two 32-bit `Rpc.LO`/`Rpc.HI` reads
([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Semantics).  `INST_TYPE_COUPLED_MATH` on `int_pipe`, with
`src_rel_sb`/`dst_wr_sb` pinned `*7` and `MIN_WAIT_NEEDED` 0/6 — RPC is not itself a scoreboarded register.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `CALL.ABS` with a GPR target writes `RPC` = the VA of the `CALL`
  instruction itself, so the return address is `RPC + 0x10`; a callee returns with
  `RET.ABS.NODEC {RpcPair}, 0x10` (skip the call) or `, 0x0` (re-execute the site)
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — the ABS uniform-register and immediate target forms execute the call but do **not** populate
  `RPC`: `RPCMOV` in their callee reads changing launch residue on sm_120 and stable zero on H20/sm_90,
  independent of INC/NOINC; `CALL.REL` likewise never writes it
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — `RPC` is a single register, not a stack: nesting overwrites it (`RET_DEPTH.DEC` restores no
  outer value), a half-warp-divergent `CALL.ABS` gives each executing group its own view (the same site VA,
  both return correctly), and with no active call `RPCMOV.32` reads `0` or residue without trapping
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — visible writers, measured with a `0x12345000` sentinel, one candidate op, 16 NOPs and one
  `Rpc.LO` read: `WARPSYNC.ALL`, `BSYNC`, `BRX R`, `JMX R`, `RET R` and `CALL.ABS R` leave `RPC` = that
  instruction's PC; `BREAK`, `YIELD` and `NANOSLEEP 0` leave the next instruction's PC; `BRA`, `JMP imm`,
  `BRXU`, `JMXU`, `RET UR`, `CALL.ABS UR` and `CALL.ABS imm` preserve the sentinel.  Scheduling must honour
  the whole `RPC_WRITERS` set and its 9-cycle resource dependency
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § `RPC_WRITERS` latency set).
- **RTX 5090** — results are consumed like any `int_pipe` result: re-claiming an already-used barrier
  (`wr=0` on top of an outstanding `LDCU`) lets one `req={0}` cover all outstanding claims on it, which is
  how the breakpoint handler waits both ([`AGENTS.md`](../../../AGENTS.md) § Assembler).

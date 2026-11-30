## Semantics

**Front-end no-operation:** `NOP` is the one instruction with no operands at all — the sm_120
dump has a single CLASS `nop_` = `0x918` whose FORMAT is literally `-` (no source, no
destination, no data modifier), on `fe_pipe`, `INST_TYPE_COUPLED_MATH`, with `MEM_SCBD = NONE`
and `MIN_WAIT_NEEDED = 0` ([`sm90/instr/nop.md`](../../sm90/instr/nop.md) § Semantics,
§ Variants).  Its only legal-encoding condition is the scheduler one —
`ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` for an invalid `batch_t`/`usched_info` pair.

What is left on the instruction is the control word: `Pg` [14:12]/`Pg_not` [15], the wait mask
`req_bit_set` [121:116], `opex` [124:122]∥[109:105], `pm_pred` [103:102], with
`src_rel_sb`/`dst_wr_sb` pinned to 7.  `fe_pipe` writes **no register** — NOP, DEPBAR, PMTRIG,
STP and CSMTEST are consumers only, so there is no forwarding edge into or out of the pipe
([`pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) § Pipes in scope).  That
makes the wait mask NOP's one functional use: ptxas emits `ld.acquire.cta` as a strong `LDG`
immediately followed by a `NOP` whose `req_bit_set` is the load's own write scoreboard, turning
the no-op into an issue-order fence
([`memory_order_cta.md`](../../sm90/arch/memory_order_cta.md) § Acquire load — exact
implementation (resolved)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the wait-mask form really stalls the warp: `ld.acquire.cta`
  lowers to `LDG.E.STRONG.SM` + `NOP`, and the NOP's wait bit equals the load's `wr_sb` in every
  kernel (`SB3` → `001000`, `SB2` → `000100`); it holds the entire warp's instruction issue until
  that scoreboard drains, so independent relaxation loads *and* stores behind it also wait
  ([`memory_order_cta.md`](../../sm90/arch/memory_order_cta.md) § Acquire load — exact
  implementation (resolved)).
- **RTX 5090 (GB202, sm_120)** — a NOP stream is the issue-floor reference of the latency probes:
  independent FFMA/FMUL/FADD chains measure 6.18 cyc/op, "identical to the NOP baseline"
  ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Empirical latency & throughput (SM120,
  2026-08)).
- **RTX 5090 (GB202, sm_120)** — NOP filler is the code-size unit of the icache probes: 16 bytes
  per instruction and a 128-byte request granularity, so a 62.5 KiB loop of 3997 NOP + 3
  loop-control instructions is 132000 dynamic instructions in 16612 `sm__icc_requests` cycles,
  i.e. 7.95 instructions per request ([`icache_topology.md`](../icache_topology.md) § Line size).
- **RTX 5090 (GB202, sm_120)** — a same-subcore NOP contender is not a compute contender: it
  barely slows an arithmetic victim, which is why the conflict probe replaces it with a
  never-written-predicate-guarded copy of the same instruction
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Why NOP alone is not an
  adequate control).
- **H100 (GH100, sm_90)** — NOP sustains 1.01 clocks/instruction with `yield=0` and 2.01 with
  `yield=1` (`fe_pipe`, no datapath); the yield switch costs the same one cycle as FFMA
  ([`h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).
- **Not measured** on either host: the marginal cost of a NOP that carries `req`/scoreboard waits
  against a bare NOP — the rates above are NOP-only streams whose NOPs carry no wait mask.

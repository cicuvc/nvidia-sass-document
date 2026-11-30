## Semantics

**Thread terminator:** `@Pg EXIT{.KEEPREFCOUNT|.PREEMPTED}{.NO_ATEXIT} [Pp]` puts the guarded
lanes into the `MEXITED` state and stops them fetching; exiting lanes also leave the
convergence-barrier participant sets, so a later `BSYNC` no longer waits on them.  There is no
target and no register operand: `Pg` [14:12]/[15] is the distributed guard and `Pp`
[89:87]/[90] an optional predicate operand, printed only when it is not `PT`.  The `mode`
field [85:84] selects `.KEEPREFCOUNT` (exit without decrementing the CGA/resource refcount),
`.PREEMPTED` (the preemption exit path) or is invalid at 3; `no_atexit` [86] suppresses the
optional per-warp at-exit handler (`ATEXIT_PC`, a `CBU_STATE` slot).

The sm120 dump keeps the single `exit_` CLASS on `cbu_pipe` with
`INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, `BRANCH_TYPE = BRT_BRANCHOUT`,
`MEM_SCBD_TYPE = BB_ENDING_INST`, and pins `src_rel_sb`/`dst_wr_sb` to 7 (fixed latency, no
variable scoreboard).  On the sm_90 side EXIT is a member of both `GMMA_SCOREBOARD_READERS` and
`CGABAR_READERS`, so a thread cannot retire while its warpgroup-MMA or cluster-barrier work is
outstanding ([`sm90/instr/exit.md`](../../sm90/instr/exit.md) § Latency / scheduling).

## Measured behaviour

- **SM120 (2026-08)** — a partial-warp `@P0 EXIT` (tid<16) leaves the survivors reading
  `MACTIVE = 0xFFFF0000` with the exited lanes in `MEXITED = 0xFFFF`; `MATEXIT` stays
  `0xFFFFFFFF` and the other lane-state slots (`MKILL`, `MCOLLECTIVE`) stay `0x0`
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: CBU_STATE slots empirically).
- **SM120 (2026-09)** — an ordinary compute launch has no readable at-exit target: `ATEXIT_PC`
  reads `0x0000000000000000` both before *and* after lanes 0..15 exit, while `MEXITED` moves
  `0x00000000` → `0x0000ffff`; `.NO_ATEXIT` therefore suppresses a path whose PC is only
  meaningful when privileged driver machinery installed it
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: ordinary compute `EXIT` has
  no readable ATEXIT target).
- **SM120** — that handler slot is hardware write-protected from user SASS:
  `BMOV ATEXIT_PC.LO, src` faults ILLEGAL_INSTRUCTION (715) although the encoding is legal
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: TRAP_RETURN_PC /
  ATEXIT_PC are WRITE-PROTECTED).
- **GB20x (sm_120)** — in a graphics shader the operand-less `EXIT` commits the GPR-staged
  colour/depth through fixed-function state: no SASS epilogue follows (the next slots were
  padding `BRA 0x0; NOP`), replacing it with `EXIT.NO_ATEXIT` did not change pixels, and
  patching the post-EXIT slots to store still did not affect the result; a dynamic
  `gl_FragDepth` is consumed after `EXIT` from a compiler-selected GPR (`R5` with one colour
  output, `R9` with two) ([`sm75/instr/exit.md`](../../sm75/instr/exit.md) § Graphics-observed
  semantics).

## Semantics

**Pixel-shader discard:** `@Pg KILL [Pp]` kills the guarded lanes (fragment discard, state
`MKILL`).  There are no register operands and no modifier fields — a single `kill_` CLASS,
opcode `0x95b`, on `cbu_pipe` with `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`,
`BRANCH_TYPE = BRT_BRANCHOUT`, `MEM_SCBD_TYPE = BB_ENDING_INST`, and `src_rel_sb`/`dst_wr_sb`
pinned to 7.  `Pg` [14:12]/[15] guards the instruction and `Pp` [89:87]/[90] is an optional
predicate operand printed only when it is not `PT`, so the canonical form is a predicated
`@!P0 KILL`.

`VALID_IN_SHADERS` is pixel-shader plus trap only and the dump's legality condition is flatly
"Can only be used with PS", so compute-only shaders never emit KILL.  Killed lanes are removed
from convergence-barrier participation, exactly like exiting lanes, which is why
`BSSY`/`BSYNC` correctly skip them
([`sm90/instr/kill.md`](../../sm90/instr/kill.md) § Semantics).  The sm120 dump's operand shape
and opcode are identical to the sm90 ones, so the sm_90 field description carries over
unchanged.

## Measured behaviour

- **GB20x (sm_120)** — GLSL `discard` lowers to a predicated `@!P0 KILL` placed before the
  final `EXIT`: the shader may already have staged colour/depth values, but the killed
  fragment is suppressed before the normal fixed-function commit.  Unlike colour output (an
  implicit export at `EXIT`), the discard is explicit in SASS
  ([`sm75/instr/kill.md`](../../sm75/instr/kill.md) § Graphics-observed semantics).
- **SM120 (2026-08)** — no probe has been found that observes `MKILL` asserted by KILL itself;
  the closest measured fact is the CBU lane-state capture, where `MKILL` reads `0x0` at
  baseline and still `0x0` after a partial `@P0 EXIT` (only `MEXITED` moved, to `0xFFFF`)
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: CBU_STATE slots
  empirically).  KILL timing (early versus late discard) is unmeasured, and no
  KILL-specific latency or throughput number exists on any part.

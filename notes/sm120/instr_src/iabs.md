## Semantics

**32-bit integer absolute value:** `Rd = |Rb|` in two's complement, so `INT_MIN` wraps to
itself; the operation is strictly 32-bit with no saturation, no format and no size modifier, and
no predicate output.  64-bit `llabs` does not use it — ptxas lowers that to an `IADD3`-based
negate plus select ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Semantics).

The sm_120 dump carries 3 CLASS — register (`RRR`), signed immediate (`RsIR`) and
uniform-register (`RUR`) — and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); ptxas emits
only the `RRR` spelling and loads a constant or uniform source into a GPR first (*sm_90 ↔
sm_120* below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_iabs.py` verifies 11 cases across
  all three source forms: `Rd = |Rb|` with `INT_MIN` wrapping to itself, `INT_MIN+1` giving
  `0x7FFFFFFF`, `0xDEADBEEF` giving `0x21524111`, and the immediate forms agreeing with the
  register form ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Verified: RUR form
  silicon-verified (SM120),
  [`../../../tests/asm_construct/test_iabs.py`](../../../tests/asm_construct/test_iabs.py)).
- **RTX 5090** — dynamic leaf is **ALU Heavy**: 128 instances increment
  `smsp__inst_executed_pipe_aluheavy`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — `IABS` is one of three narrow/unary ALU-Heavy classes (`IABS`, `I2I`, `I2IP`)
  that reach an ALU-Lite consumer through an early path at **gap 2**, while the normal ALU-Heavy
  crossing needs 3 fine / **4 safe coarse**; a same-leaf `IADD3` consumer still sees it at
  **gap 2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — two hand-assembler hazards from the same run: loading the uniform source into
  `UR5` corrupts the `LDCU.64 {UR4,UR5}` cache descriptor high half and every `desc[…]` access
  then faults `715`, and `LDCU` is variable-latency so the consuming `IABS` must wait its write
  scoreboard (`req={2}` when the `LDCU` used `wr=2`) or it reads stale data
  ([`sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Verified: RUR form silicon-verified
  (SM120)).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain and no self-conflict
  stream of its own — the ALU-Heavy sweeps use `IADD3` as the representative and leave the other
  Heavy result sub-classes to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).

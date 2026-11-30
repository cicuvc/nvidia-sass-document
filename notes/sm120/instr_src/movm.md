## Semantics

**Warp-collective register transpose / reshape** — the register-to-register counterpart of
`LDSM` and the SASS implementation of PTX `movmatrix`.  All 32 threads participate: each
lane holds a fragment of the source matrix in `Ra` and receives a fragment of the
transposed/reshaped matrix in `Rd`.  There is no memory access and no address operand; the
whole instruction is `Rd`, `Ra` plus two modifier fields.

`sz` [77:75] (`LDSM_SZ`) selects `.16`, `.U4TO8`, `.S4TO8`, `.U2TO4` or `.S2TO4`, and
`mode` [79:78] (`MOVM_MODE`) selects `MT88` (one 32-bit register), `M832` or `M864` (two
registers, `Rd` even, `IDEST_SIZE` 64).  Only five combinations are legal — `MT88` with
`.16`, `M832` with `.U4TO8`/`.S4TO8`, `M864` with `.U2TO4`/`.S2TO4`; anything else raises
`ILLEGAL_INSTR_ENCODING_ERROR`, and `ISRC_A_SIZE` stays 32 even for the 64-bit destinations
**because the sub-byte forms double the element width during transpose**: `.U4TO8`/`.S4TO8`
zero-/sign-extend 8 × 4-bit elements (32 bits) into 8 × 8-bit elements (64 bits), and
`.U2TO4`/`.S2TO4` zero-/sign-extend 16 × 2-bit elements (32 bits) into 16 × 4-bit elements
(64 bits).  The sm_120 dump has one CLASS, opcode `0x23a`, with the same shape as the sm_90
dump ([`sm90/instr/movm.md`](../../sm90/instr/movm.md) § Modifiers, § Legal combos).

The dump lists `int_pipe` as its compute pipe but types it `INST_TYPE_DECOUPLED_RD_WR_SCBD`
with `VIRTUAL_QUEUE` `$VQ_AGU` and `MIN_WAIT_NEEDED` 1 — a variable-latency operation
carrying its own read/write scoreboards, not a fixed-latency `COUPLED_MATH` ALU op.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all five legal `sz`/`mode` combinations (`16.MT88`,
  `U4TO8.M832`, `S4TO8.M832`, `U2TO4.M864`, `S2TO4.M864`) execute cleanly on a 32-thread warp:
  `U4TO8` zero-extends nibbles into bytes (`0x00..0x0f`), `S4TO8` sign-extends them
  (`0xf8..0x07`), `U2TO4` zero-extends 2-bit values into nibbles (`0x0..0x3`), and `S2TO4`
  sign-extends them (`0xe/0xf/0x0/0x1`), confirming why `M832`/`M864` produce a 64-bit
  destination from a 32-bit source
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — `MOVM` is classified with the tensor instructions rather than as a fixed-latency
  scalar-math leaf, so its results are not part of the measured ALU-Heavy / ALU-Lite / FMA-Lite
  forwarding matrices ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope
  and method, [`aluheavy_latency.md`](../aluheavy_latency.md) § Covered instruction set).
- **Not measured on the sm_120 part** — `MOVM` latency/throughput.

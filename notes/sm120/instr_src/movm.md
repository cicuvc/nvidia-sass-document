## Semantics

**Warp-collective register transpose / reshape** — the register-to-register counterpart of
`LDSM` and the SASS implementation of PTX `movmatrix`.  All 32 threads participate: each
lane holds a fragment of the source matrix in `Ra` and receives a fragment of the
transposed/reshaped matrix in `Rd`.  There is no memory access and no address operand; the
whole instruction is `Rd`, `Ra` plus two modifier fields.

`sz` [77:75] (`LDSM_SZ`) selects `.16`, `.U4TO8`, `.S4TO8`, `.U2TO4` or `.S2TO4`, and
`mode` [79:78] (`MOVM_MODE`) selects `MT88` (one 32-bit register), `M832` or `M864` (two
registers, `Rd` even, `IDEST_SIZE` 64).  Only three combinations are legal — `MT88` with
`.16`, `M832` with `.U4TO8`/`.S4TO8`, `M864` with `.U2TO4`/`.S2TO4`; anything else raises
`ILLEGAL_INSTR_ENCODING_ERROR`, and `ISRC_A_SIZE` stays 32 even for the 64-bit destinations.
The sm_120 dump has one CLASS, opcode `0x23a`, with the same shape as the sm_90 dump
([`sm90/instr/movm.md`](../../sm90/instr/movm.md) § Modifiers, § Legal combos).

The dump lists `int_pipe` as its compute pipe but types it `INST_TYPE_DECOUPLED_RD_WR_SCBD`
with `VIRTUAL_QUEUE` `$VQ_AGU` and `MIN_WAIT_NEEDED` 1 — a variable-latency operation
carrying its own read/write scoreboards, not a fixed-latency `COUPLED_MATH` ALU op.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — no mnemonic-specific measurement exists: there is no MOVM
  test or decoder in the repo, and the exhaustive GB202 scalar-math leaf scan explicitly
  excludes it together with the tensor instructions, so no leaf counter was ever recorded for
  it ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method).
- **RTX 5090** — that exclusion is the pipe-level fact that applies: `MOVM` is classified with
  the tensor instructions rather than as a fixed-latency scalar-math leaf, and its results are
  not part of the measured ALU-Heavy / ALU-Lite / FMA-Lite forwarding matrices
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method,
  [`aluheavy_latency.md`](../aluheavy_latency.md) § Covered instruction set).
- **Not measured on the sm_120 part**: whether any of the five `sz`/`mode` combinations
  actually executes, and its latency.  The source note still lists two open items — which
  PTX construct makes `ptxas` emit `M832`/`M864`, and why a 64-bit destination takes only a
  32-bit source ([`sm90/instr/movm.md`](../../sm90/instr/movm.md) § Open questions).

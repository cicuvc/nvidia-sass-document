## Semantics

**Integer min/max with a select predicate.**  `comp = (Ra <= Rb)` in the `fmt` domain — `S32`
is the plain default, `U32`/`U64`/`S64` select via the format modifier at [73] — then
`comp |= Pq`, so `Pq=1` forces the compare true and turns the instruction into a select.  The
sense is `Pp`: min for `PT`, max for `!PT`.  Then
`Rd = comp ? Ra : Rb` (min) or `Rd = comp ? Rb : Ra` (max), `Pu = "Ra is the result source"`
(min: `comp`, max: `!comp`) and `Pv = (Ra != Rb) OR Pq`
([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 extended form).
`RIR` puts its immediate in `Rb`'s slot; `U64`/`S64` compare 64-bit register pairs.

This is the Blackwell-extended surface: the sm_120 dump has 12 CLASS — immediate, register and
uniform, each in a 6-operand (`Pu`,`Pv`,…,`Pq`), a 5-operand `_nopred` and a 64-bit form —
against the sm_90 dump's 5 plain 4-operand CLASS; ptxas emits `IMNMX` on neither part, it
prefers `VIMNMX` ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § IMNMX vs VIMNMX
comparison, § Variant overview — 5 variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole extended surface executes as specified: a 66-case
  battery (`S32`/`U32`/`U64`/`S64` × min/max × `Pq` 0/1, the `!P4` inversion, the `RIR`
  immediate and the `nopred` form) passes, with `Pu`/`Pv` read back through `P2R`
  ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 (Blackwell+) extended
  form, [`../../../tests/asm_construct/test_imnmx.py`](../../../tests/asm_construct/test_imnmx.py)).
- **RTX 5090** — hand-assembler gotcha from that run: the 64-bit source pairs must not use
  `R6`/`R7`, which hold the store address — register reuse there clobbered the address and
  faulted `700`/`717` until the pairs moved to `R10`–`R13`
  ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 extended form).
- **RTX 5090** — dynamic leaf is **ALU Lite**, like `VIMNMX`: 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — GPR result reaches an ALU-Lite `MOV`, an ALU-Heavy `IADD3` and an FMA-Lite
  `FADD` consumer all at **gap 2** ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — admission: `IMNMX` is in the 5-credit ALU-Lite class with `IADD32I`, `ISETP`
  and `VIMNMX`, not the ≈3-credit `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: the timing of its `Pu`/`Pv` outputs (the predicate
  matrices cover `FSETP`/`ISETP`/`IADD`-`Pu`/`IADD3.Pu`, not `IMNMX`), and no sustained
  issue-to-use or self-conflict stream of its own.

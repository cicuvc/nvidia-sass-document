## Semantics

**Integer-dot-product control op with no data registers.**  Its only source is the 16-bit
immediate `Sb` at [47:32], and the dump constrains that to the single magic value **3088**; the
one CLASS also carries an `IDEAction` bit at [84] (`EN`=0, `DI`=1, the default spelling).  With
`ISRC_B_SIZE = 16` and `IDEST_SIZE = 0` the instruction writes nothing and reads no register,
so it has no PTX equivalent and ptxas never emits it
([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Semantics, § Spec behaviour).

It sits next to `IDP.2A` in the pipeline model: the 2A pair splits a four-element dot product
across an internal carry/expansion state, and the IDE-controlled state machine is what manages
that carry — the same role the `IMAD.X`/`IMAD.HI` carry chain plays through predicates
([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Relationship to IDP).  The dump shape is
identical in the sm_90 and sm_120 dumps (*sm_90 ↔ sm_120* below), and the sm_120 dump gives it
`MASK_INSTR_PREDICATE` with the guard-predicate fields of an ordinary compute instruction.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `Sb` is hardware-locked to `0x0C10` (3088): patching any other
  value into [47:32] faults `715` (ILLEGAL_INSTRUCTION), so the dump's `Sb == 3088` condition is
  a real hardware rejection and matches the assembler's assemble-time check
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **RTX 5090** — the action bit [84] has no observable effect: `IDE.EN`, `IDE.DI` and plain
  `IDE` are indistinguishable, and inserting them between `IDP.2A.LO` and `IDP.2A.HI` does not
  change the dot-product chain ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified:
  silicon-verified (SM120)).
- **RTX 5090** — it runs legally as a guardable compute-pipe slot with no registers and no
  observable data effect.  The dump's latency file places it in `CoupledDispOverlapWithMathOps`
  with `NOP`, `CS2R`, `LEPC`, `RPCMOV`, `PMTRIG` and `DEPBAR` — the control/sync class that can
  overlap a math instruction in the coupled dispatch — and the FUNIT control word carries a
  dedicated `NencIDE` field that the scheduler decodes
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **RTX 5090 (toolchain corpus)** — ptxas never emits it: 0 occurrences across
  cublas/cusparse/cudnn/cudart dumps and aggressive dp4a/dp2a compile probes
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **Not measured on the sm_120 part**: no latency, throughput or admission figure exists for
  `IDE`; it is excluded from the GB202 scalar-math catalogue as a non-arithmetic fixed-pipe
  helper ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method).

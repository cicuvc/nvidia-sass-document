## Semantics

**Vector integer add on the lighter FP pipe:** `Rd = (±Ra) + (±Rb)`, with at most one
negate — negating both operands is an illegal combination (the dump's `nA-Rb` / `Ra-nB`
conditions, rejected by the assembler).  `fmt` selects the arithmetic width and signedness
(`U32`, `U16x2`, `S32`, `S16x2`, `U8x4`, `S8x4`), and `.ISAT` saturates **per lane** instead
of wrapping: `S32` at ±2^31, `U32` at `0xFFFFFFFF`, `S16x2` per half-word.  Fields on
sm_120: `fmt` [75:73], `Ra@negate` [72], `Rb@negate` [63], `isat` [80].

The sm_120 dump carries 3 CLASS — `RRR` `0x236`, `RuIR` `0x836`, `RUR` `0x1c36` — so the
sm_90 const-bank `RCR`/`RCxR` shapes are absent, while the `[-]Ra` negate and `.ISAT` are
new relative to the sm_90 surface ([`sm90/instr/viadd.md`](../../sm90/instr/viadd.md)
§ SM120 verification).  It is a scheduling-balance op: `ptxas` uses `IADD3` for plain
integer adds on this part and emits VIADD only where the mixed integer/float balance pays
(same section).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole modifier surface executes as specified: a 14-case
  battery plus byte checks passes, covering `[-]Rb` → `Ra - Rb`, `[-]Ra` → `-Ra + Rb`,
  `.ISAT` per-lane saturation (e.g. `{0x7FFF,0x8000}+{1,1}` → `{0x7FFF,0x8001}`: the high
  lane clamps at +max, the low lane `0x8000+1` is not an overflow), packed wrap without
  `.ISAT`, and the `RIR` immediate and `RUR` uniform-register forms
  ([`sm90/instr/viadd.md`](../../sm90/instr/viadd.md) § SM120 verification
  (`tests/asm_construct/test_viadd.py`, RTX 5090),
  [`../../../tests/asm_construct/test_viadd.py`](../../../tests/asm_construct/test_viadd.py)).
- **RTX 5090** — its *dynamic* leaf is **ALU Lite**, not the static `fmalighter_pipe` family
  the dump assigns it: 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog,
  § Static spec family versus measured leaf).
- **RTX 5090** — admission: `VIADD` belongs to the **5**-credit homogeneous class with
  `IADD32I`, `ISETP`, `IMNMX` and `VIMNMX` (shallow curve `47,48,49,50,51,52,54,56,…`,
  transition after N=5), not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: VIADD has no bypass/forwarding row and no sustained
  issue-to-use stream of its own, so its result latency to any consumer leaf (including the
  ALU-Heavy `IADD3` crossing that its ALU-Lite siblings need 4 cycles for) is unmeasured.

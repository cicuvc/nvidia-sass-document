## Semantics

**Byte permute / element-width convert.**  A 16-bit `IDX` selector steers the four destination
bytes, LSB-first: `c[3:0]` → `d.b0` … `c[15:12]` → `d.b3`.  Nibble 0–7 copies source byte *n*;
nibble 8–15 sign-extends byte *(n-8)* — the output byte becomes `0xFF` if that source byte's bit
7 is set, else `0x00`.  The specialized modes `F4E`/`B4E`/`RC8`/`ECL`/`ECR`/`RC16` instead take
all four selectors from `c[1:0]` and pick a fixed 4-row source pattern.  `pmode` [74:72] holds
the mode (the sm_120 dump names only the default `IDX`) and the dump pins `dst_wr_sb` to 7:
`INST_TYPE_COUPLED_MATH` with no scoreboard of its own.

The sm_120 dump carries 5 CLASS — `RRR` `0x216`, `RRuI` `0x416`, `RuIR` `0x816`, `RUR`
`0x1c16`, `RRU` `0x1e16` — so the sm_90 const-bank shapes (`RRC`, `RRCx`, `RCR`, `RCxR`) are
gone; the immediate is the *selector* in `RuIR` and source B in `RRuI`
([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § Variant overview, § Verified:
silicon-verified semantics + operand-order correction (SM120)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — silicon corrects the spec-derived operand order: the third
  operand (or immediate) is the **selector**, the fourth is source B, and 34 cases pass the
  nibble/sign-extension semantics ([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § Verified:
  silicon-verified semantics + operand-order correction (SM120),
  [`../../../tests/asm_construct/test_prmt.py`](../../../tests/asm_construct/test_prmt.py)).
- **RTX 5090** — all four `c[1:0]` rows of every specialized mode pass, i.e. the four output
  bytes really share one selector (same section).
- **RTX 5090** — `PRMT` → `STG.E` back-to-back needs **stall 0**: no NOP, correct at every
  stall 0..15; stall 16 is an illegal `batch_t`/`usched_info` combination, rejected at
  assemble time.  The stall field gates the inputs (`req`), not the output gap, and the store
  still needs its own descriptor/address scoreboard
  ([`sm90/instr/prmt.md`](../../sm90/instr/prmt.md) § PRMT -> STG back-to-back: minimum
  stall = 0).
- **RTX 5090** — dynamic leaf is **ALU Heavy**: 128 instances add 128 ALU-Heavy operations and
  no ALU-Lite ones ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured
  catalog, [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Heavy/Lite
  leaf-pipe discrimination).
- **RTX 5090** — bypass: an ALU-Heavy `IADD3` consumer sees it at **gap 2**, an ALU-Lite
  consumer at 3 fine / **4 safe coarse**, an FMA-Lite `FADD` consumer at **gap 2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured on the sm_120 part**: the const-bank shapes (absent from the dump) and any
  sustained PRMT-to-PRMT issue-to-use recurrence.
- **RTX 5090 (GB202, sm_120)** — all seven permute modes (`IDX`, `F4E`, `B4E`, `RC8`, `ECL`, `ECR`, `RC16`) verified on silicon ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

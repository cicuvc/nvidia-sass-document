## Semantics

**Shift-add address arithmetic:** `Rd = (Ra << N) + Rb (+ Rc)`, with the scale `N` a 5-bit unsigned
immediate (`scaleU5`, bits [79:75], 0–31) ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Variant overview).

- **LO** — two sources, `Rc` hardwired to RZ (encoded `*255`), 32-bit result; `Pu` still exists.
- **HI** — three sources; adds a 32-bit `Rc` and writes the high 32 bits.
- **`.SX32`** — sign-extends the intermediate 64-bit result (signed 32→64 widening shift-add).
- **`.X`** — `[~]` invert replaces `[-]` negate, and `Pp` is a carry input with `Pu` the carry output.

The negate bits are `-Ra` at [72] and `-Rb` at [63]; both together is an illegal encoding (`nA-Rb` /
`Ra-nB` in the dump's conditions), and the `.X` overlay mirrors that as `invA-Rb` / `Ra-invB`.  The sm_120
dump has 20 CLASS over four opcode values — `lea_lo_noimm__RRR_RRR` / `lea_hi_noimm__RRR_RRR` (`0x211`),
`lea_hi_imm__RRuI_RRI` (`0x411`), `lea_*_imm__RuIR_RIR` (`0x811`) and the uniform-source
`lea_*_noimm__RUR_RUR` (`0x1c11`), each in plain/`.X`/`.SX32` flavours.  The sm_90 constant-bank shapes
`RCR` (`0xa11`) and `RCxR` (`0x1a11`) are **absent** from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — LO semantics verified on silicon for `N` = 0, 1, 4, 31 and for both
  operand negates; **`Pu` is the carry-out of the low-32 addition** — `0xFFFFFFFF + 1` sets it, while bits
  shifted out of `Ra` (`0x80000000 << 1`) do **not** — so the note's "overflow from the 64-bit
  intermediate" reading was imprecise ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Verified semantics
  (SM120, tests/asm_construct/test_lea.py)).
- **RTX 5090** — HI on sm_120 is `((Ra << N) >> 32) + Rb + (Rc << N)` as a 32-bit wrapping add, verified on
  27 value sets: the `Rc` operand is *shifted by N* and the shifted-out high bits of `Ra` are added in,
  which contradicts the sm_90 note's `high32((Ra<<N)+Rb+Rc)` formula and is an arch difference, not a
  wording slip ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Verified semantics).
- **RTX 5090** — `LEA.HI.X` and `LEA.HI.X.SX32` do execute: no-invert and single-invert (`~Ra` alone or
  `~Rb` alone) run and the carry-in `Pp` is added to the HI formula; both inverts together is an illegal
  encoding, and the exact `~Ra` contribution is not fully pinned
  ([`sm90/instr/lea.md`](../../sm90/instr/lea.md) § Verified semantics).
- **RTX 5090** — `LEA` is an ALU-Heavy producer: gap 2 to an ALU-Heavy consumer, 3 fine / 4 safe to an
  ALU-Lite consumer and 3 fine / 4 safe to an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — as a sustained ALU-Heavy consumer it re-confirms the WIDE split: the final WIDE low half
  becomes usable at nominal gap 3 (≈3.05 clocks) and the high half only at gap 5 (≈5.03 clocks), the latter
  re-tested with `LEA` after moving the second source to an even bank
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § WIDE low/high 到普通
  fixed leaf).

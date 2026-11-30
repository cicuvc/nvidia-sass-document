## Semantics

**Integer multiply-add:** `Rd = (Ra × Rb) + Rc` in three width modes plus an extended-precision overlay
([`sm90/instr/imad.md`](../../sm90/instr/imad.md) § Variant overview):

- **LO** — `Rd = low32((Ra × Rb) + Rc)`, no predicate output.
- **WIDE** — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Rb) + s64(Rc,Rc+1)`, `Pu` = carry, `Rd`/`Rc` even-aligned (`MISALIGNED_REG_ERROR`); **HI** — `Rd = high32((Ra × Rb) + s64(Rc,Rc+1))`, `Pu` = carry, 64-bit `Rc`, 32-bit `IDEST_SIZE`.
- **`.X`** — `IMAD.X Rd, Ra, Rb, [~]Rc, [!]Pp`: explicit carry-in/out `Pp` with the one's-complement `~Rc` replacing the plain negate `-Rc`; available on all three widths.

`fmt` (bit [73]) selects U32/S32 (the dump's default is `S32`) and bit [75] is the `Rc` negate.  The sm_120 dump has 52 CLASS: the
shapes `RRR`, `RRsI` (immediate addend, LO only), `RUR` (UR multiplier), `RRU` (UR addend), `RsIR` (immediate multiplier) in LO/WIDE/HI/X
plus the `nopseudo_opcode` aliases — and **no** constant-bank shape: the sm_90 `RCR`, `RCxR`, `RRC` and `RRCx` forms are absent from
sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — despite the dump's `fmalighter_pipe` label, `IMAD` executes on the FMA-Heavy leaf: in a 256-instruction
  stream IMAD.LO, IMAD.HI and IMAD.WIDE each add exactly 256 to `smsp__inst_executed_pipe_fmaheavy_subpipe_fmaheavy` and nothing to ALU
  Heavy/Lite or FMA Lite.  The width mode changes occupancy *inside* that leaf — a 1024-operation stream measures IMAD.LO 2.077
  clocks/instruction and IMAD.HI/IMAD.WIDE 4.074, or 2.075 / 4.073 with every source slot reusable, so the twofold HI/WIDE cost is not
  late RF collection ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite hierarchy;
  [`../subcore_compute_conflict.md`](../subcore_compute_conflict.md) § extended probe).
- **RTX 5090** — LO forwarding: gap 2 for ALU Lite, FMA Lite and FMA Heavy, 3 fine / 4 coarse for ALU Heavy.  An underscheduled ALU-Heavy
  consumer sees `Ra` itself at gap 2 (2 in that experiment) rather than the product, while the architectural result is `0x3f800000`.
  WIDE low is earlier than LO (1 for the Lite/FMA leaves, final at 2 for ALU Heavy, `Ra` at 1); WIDE high and IMAD.HI reach the Lite/FMA
  leaves at 2 and ALU Heavy at 3 fine / 4 coarse ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit result,
  § HI/WIDE GPR outputs).
- **RTX 5090** — the WIDE/HI `Pu` carry reaches an ALU-Lite selector and `P2R` at 3 fine / 4 safe, but an effective guard and a CBU branch
  only at 7 fine / 12 safe ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § `Pu` predicate output).
- **RTX 5090** — sustained (all issue phases) rather than isolated: IMAD LO needs nominal gap 4 (≈4.04 clocks); `IMAD.WIDE` initiation
  ≈4 clocks while a WIDE low→next WIDE dependency is ≈7.01 clocks; an `IMAD.HI` result reaches the next HI's `Rc.high` at ≈4.03 clocks but
  the next HI's `Ra` only at ≈9.02 clocks/op (the other extrapolation pair gives ≈9.01).  Effective FMA-Heavy admission is about 12
  outstanding operations per subcore, IMAD.LO a named representative
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 普通 fixed scalar 结果, § `IMAD.WIDE`,
  § `IMAD.HI` 的 Rc-high 路径; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — `IMAD.X`, `IMAD.WIDE.X` and `IMAD.HI.X` do execute, `~Rc` computing `low32(Ra*Rb + ~Rc)` with `Pp` the carry-out; ptxas
  never emits the X form on sm_120, it builds `IMAD.WIDE.U32` + `IADD3.X` chains instead
  ([`../../../tests/asm_construct/test_imad_x.py`](../../../tests/asm_construct/test_imad_x.py)).
- **H100 (sm_90)** — the same split: IMAD/IMUL run 2.01 clocks/instruction and IMAD.WIDE/IMAD.HI 4.01, the latter read as a 64-bit
  product path of two passes ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).

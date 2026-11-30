## Semantics

**Integer multiply without an addend:** `IMUL` is the multiply-only member of the shared IMAD opcode family — the sm_120 dump declares all
six of its CLASSes `*(ALT)*` and gives them IMAD's own opcodes, with the addend slot fixed to RZ (`*255` in the class's `Rc` field), so
`IMUL Rd, Ra, Rb` is the `IMAD Rd, Ra, Rb, RZ` decode ([`sm90/instr/imad.md`](../../sm90/instr/imad.md) § Pseudo (IMUL degeneration)).

- **LO** — `Rd = low32(Ra × Rb)`, `IDEST_SIZE` 32.
- **WIDE** — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Rb)` with `Pu` = carry; `Rd` must be even-aligned (`MISALIGNED_REG_ERROR`).

`fmt` (bit [73]) selects U32/S32 and the dump's default is `S32`; `.U32` is the spelling the latency probes use.  The sm_120 dump has
6 CLASS — `imul__RRR` (`0x224`), `imul__RUR` (`0x1c24`), `imul__RsIR` (`0x824`) and their `_wide_` twins (`0x225`, `0x1c25`, `0x825`) —
i.e. register, uniform-register-multiplier and immediate-multiplier shapes in LO and WIDE.  Compared with the sm_90 dump's 10 CLASS
([`sm90/instr/imul.md`](../../sm90/instr/imul.md) § Variants) the constant-bank shapes `RCR` (`0xa24`) and `RCxR` (`0x1a24`) plus their
wide twins are gone; there is no HI mode and no `.X` overlay for IMUL, and no immediate-addend shape.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMUL` is an FMA-Heavy operation despite the dump's `fmalighter_pipe` label: one 128-operation stream
  moves `smsp__inst_executed_pipe_fmaheavy_subpipe_fmaheavy` by exactly 128 in the exhaustive mnemonic scan, and `IMUL` is one of the
  three named representatives of the about-12-credit FMA-Heavy admission window
  ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Heavy subpipe;
  [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — result forwarding for `IMUL.U32 Rd, Ra, Rb` (the probe's producer): final value at gap 2 for ALU Lite, FMA Lite and FMA
  Heavy, 3 fine / 4 coarse for ALU Heavy.  At gap 2 the ALU-Heavy consumer reads `Ra` itself (`2` in that run) rather than the product,
  while the architectural result is `0x3f800000` ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit result).
- **RTX 5090** — the FMA-Heavy leaf is shared with IMAD/IDP but `IMUL` does not add a second cost: IMAD.LO measures 2.077
  clocks/instruction and IMAD.HI/IMAD.WIDE 4.074, so LO-form multiply service is one beat per instruction
  ([`../subcore_compute_conflict.md`](../subcore_compute_conflict.md) § extended probe).
- **H100 (sm_90)** — the same class of rate on the sm_90 part: IMAD/IMUL 2.01 clocks/instruction, IMAD.WIDE/IMAD.HI 4.01
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).
- **Not measured**: no IMUL arithmetic battery exists, so the RZ-addend reading, the `.U32`/`S32` difference and the WIDE `Pu` are dump
  facts — the `Pu` matrix was measured for `IMAD.WIDE`, `IMAD.HI` and `IMUL32I.WIDE` only
  ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § `Pu` predicate output).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IMUL.LO` (`7 * -6 = 0xffffffd6`, wrapping low-32 product; only `.LO` exists in the sm_120 dump) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

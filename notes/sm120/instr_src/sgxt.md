## Semantics

**Sign/zero-extend from a bit position:** take the low `N` bits of `Ra` and extend them to
32 bits — `S32` sign-extends (the default; `fmt` [73] = 1), `.U32` zero-extends (`fmt` [73] =
0).  `N` is the third operand (`Rb` register, 32-bit immediate, or `URb`) and is **not**
masked.  `cw` [75] selects `.C` clamp (default, `cw` = 0: `N >= 32` returns `Ra` unchanged)
or `.W` wrap (`cw` = 1: `N mod 32`); `N = 0` gives 0.  `Rd`/`Ra`/`Rb` may not be R254.

This is the SASS lowering of PTX `szext.{clamp,wrap}.{s32,u32}`; ptxas uses the `SHF` idiom
instead when the width is a compile-time constant in plain C
([`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § Semantics, § Cross-comparison).

The dumped sm120 form has 3 CLASS — `sgxt__RRR_RRR` `0x21a`, `sgxt__RuIR_RIR` `0x81a`,
`sgxt__RUR_RUR` `0x1c1a` — and the sm_90 const-bank shapes `0xa1a` (RCR) / `0x1a1a` (RCxR)
are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 16-case battery confirms the semantics: sign and zero
  extension for N=1..31, `N=0 -> 0`, clamp `N=32`/`33`/`0xFFFFFFFF -> Ra` unchanged, wrap
  `N=32 -> 0`, `N=33 -> 1`, `0xFFFFFFFF -> 31`, plus `Ra=0x80000000` at N=1 and `Ra=0x8` at
  N=4; both the register (`RRR`) and uniform (`RUR`) width operands work
  ([`test_sgxt.py`](../../../tests/asm_construct/test_sgxt.py),
  [`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § SM120 verification).
- **RTX 5090** — the assembler reproduces the ptxas sm_120 `szext` encodings bit for bit:
  `SGXT[.W][.U32] R7, R4, 0x5` against the four `REF` vectors, mode bits `cw` at [75] and
  `fmt` at [73] being the only difference
  ([`test_sgxt.py`](../../../tests/asm_construct/test_sgxt.py),
  [`tools/decode_sgxt.py`](../../../tools/decode_sgxt.py)).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `SGXT` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer: gap 2 to an ALU-Heavy consumer (`IADD3`), 3 fine / 4 safe
  coarse to an ALU-Lite consumer, gap 2 to an FMA-Lite consumer
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured**: the const-bank shapes, which the sm_120 dump does not carry anyway; their
  text form was never exercised even on sm_90
  ([`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § Open questions).

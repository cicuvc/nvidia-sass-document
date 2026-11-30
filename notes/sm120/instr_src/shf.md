## Semantics

**Funnel shift:** the 64-bit funnel is `{Rc, Ra}` — `Rc` is the **high** half, `Ra` the **low** half — and
`Rd` takes either half of the shifted 64-bit result ([`sm90/instr/shf.md`](../../sm90/instr/shf.md)
§ Funnel shift semantics (detailed)).

Four modifier axes select the operation: direction `dir` bit [76] (`.L` = 0 / `.R` = 1), `fmt` bits [74:73]
(`S64` = 0 / `U64` = 1 / `S32` = 2 / `U32` = 3, where `S*` shifts arithmetically and `U*` logically), the
half select `hilo` bit [80] (`HI` = 1), and `cw` bit [75] (`.C` default / `.W`).  The amount semantics
depend on the format pair: `.C` gives the full 0–63 for `U64`/`S64` but **clamps at 32** for `U32`/`S32`,
while `.W` wraps the amount at 32 (`amount & 0x1f`) regardless of format.

The sm_120 dump has 5 CLASS — `shf__RRR_RRR` (`0x219`), `shf__RUR_RUR` (`0x1c19`), `shf__RuIR_RIR`
(`0x819`, amount as an immediate), `shf__RRuI_RRI` (`0x419`, funnel high half as an immediate with the amount
in a register) and `shf__RRU_RRU` (`0x1e19`).  The constant-bank shapes of the sm_90 dump (`RCR` `0xa19`,
`RCxR` `0x1a19`, `RRC`, `RRCx`) are **absent**.  Idioms: `SHF.L.U32 Rd, Ra, N, RZ` is `Ra << N`; an unsigned
right shift puts the value in the high half, `SHF.R.U32.HI Rd, RZ, N, Rc`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 49-case GPU battery is all OK and pins the funnel orientation with an
  asymmetric pair (`Ra` = `0x89ABCDEF`, `Rc` = `0x01234567`), both directions and both halves
  ([`sm90/instr/shf.md`](../../sm90/instr/shf.md) § Format-boundary confirmation (SM120,
  `tests/asm_construct/test_shf.py`)).
- **RTX 5090** — the 32- and 64-bit formats are **not** aliases: at `0x28` `SHF.R.U32` shifts by 32 while
  `SHF.R.U64` shifts by 40, and `.W` at `0x20`/`0x23` equals `k` = 0/3; `.S32` behaves exactly like `.S64`
  (arithmetic over the full 64-bit funnel, sign from `Rc[31]`) even with a non-RZ `Ra`.  `.C` with a
  64-format matches the full-64 model at k = 0, 1, 31, 32, 40, 63 in both directions
  ([`sm90/instr/shf.md`](../../sm90/instr/shf.md) § Format-boundary confirmation).
- **RTX 5090** — the five opcodes are also pinned offline by the assembler's encoding self-check
  (`RRR` `0x219`, `RuIR` `0x819`, `RRuI` `0x419`, `RUR` `0x1c19`, `RRU` `0x1e19`)
  ([`../../../tests/asm_construct/test_shf.py`](../../../tests/asm_construct/test_shf.py)).
- **RTX 5090** — `SHF` is an ALU-Heavy producer: gap 2 into an ALU-Heavy consumer, 3 fine / 4 safe into
  ALU Lite and into FMA Lite ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the ALU-Heavy leaf it shares runs about 0.5 inst/clock and exposes an admission window of
  about 12 outstanding operations, `SHF` being one of the three named representatives; `SHF` also shows the
  same approximately two-clock simple-INT admission domain as `IADD3`/`LOP3`
  ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission, § Simple INT;
  [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).

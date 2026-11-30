## Semantics

**Two-input bitwise logic on the `lop3` opcode family:** `Rd = op(Ra, Sb|Rb)` with a named
function from the `LOP` enum — `AND`=0, `OR`=1, `XOR`=2, `PASS_B`=3.  Both source ports carry
the `[~]` invert marker in the FORMAT, and the op plus the `Ra` inversion are folded into the
8-bit `imm8` field [79:72] (`TABLES_op_3(lop, Ra@invert)`), so a `LOP` text form never spells
a LUT — that is what separates it from `LOP3`.

The optional `Pu`/`Pp` pair is the same one `LOP3` carries: `pop` [80] selects `POR`
(`Pu = (Rd != 0) | Pp`, value 0) or `PAND` (`Pu = (Rd != 0) & Pp`, value 1).  The sm_120 dump
labels that bit `ftz` (`source: pop`), so it is not flush-to-zero.  `IDEST_SIZE` is 32 and
there is no second destination.

The dumped sm120 form has 6 CLASS: immediate `0x812`, register `0x212` and uniform `0x1c12`,
each with an `optionalPp` alternate; the sm_90 const-bank `0xa12` (RCR) and `0x1a12` (RCxR)
shapes are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).  `LOP32I` is the immediate-only
mnemonic of the family, `LOP3` the one with the free LUT.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP` on ALU Heavy, the same leaf as
  `LOP3`/`LOP32I`/`SHF` ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § ALU Heavy).
- **RTX 5090** — ALU-Heavy GPR producer: the result is visible to an ALU-Heavy consumer
  (`IADD3`) at gap 2, to an ALU-Lite consumer at 3 fine / 4 safe coarse, and to an FMA-Lite
  consumer at gap 2; gap 1 is stale or undefined
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the two-input `LOP` itself has no semantic battery: the fixed-pipe probes
  issue it with the predicate destination discarded (`LOP.XOR PT, R40, R24, R27`)
  ([`probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)),
  so the `pop`/`Pu` behaviour quoted above is measured on `LOP3`, not here
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu).

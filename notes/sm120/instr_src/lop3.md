## Semantics

**Three-input arbitrary boolean function:** `Rd = LUT(Ra, Rb, Rc)`, bitwise, where the 8-bit
`imm8` [79:72] is the truth table — bit `i` is the result for `A = i>>2`, `B = (i>>1)&1`,
`C = i&1`.  Common tables, evaluated on the printed operand order: `0x80` AND, `0xFE` OR,
`0x96` XOR, `0xC0` (`A & B`, `Rc = RZ`), `0x0C` (`~A & B`; `A & ~B` is `0x30`), `0x33`
(`~B`), `0x55` (`~C`), `0xB8` (`B ? C : A`), `0xCA` (`A ? B : C`), `0xE8` majority, `0xF8`
merge.  ptxas swaps the two register sources to reuse a table — PTX `a & ~b` becomes
`LOP3.LUT Rd, Rb, Ra, RZ, 0x0c` — so a table value read against PTX operand order misleads
([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Common LUT values, § History).  The
named-op alternates (`.AND`/`.OR`/`.XOR`/`.PASS_B`) pin the same field, and `[~]` inverts
single sources.

`Pu` is a pure output: `pop` [80] (dumped as `ftz`) selects `POR` or `PAND` of `(Rd != 0)`
with the `Pp` input.  The previous `Pu` is **not** accumulated — chaining is done by feeding
one `LOP3`'s `Pu` into the next instruction's `Pp`.

The dumped sm120 form has 12 CLASS over `0x212` (register), `0x1c12` (uniform) and `0x812`
(32-bit immediate second source), each in a LUT flavour and a named-op flavour, plus an
`optionalPp` alternate over each.  The sm_90 const-bank `0xa12`/`0x1a12` shapes are absent
(see *sm_90 ↔ sm_120*).  `LOP`/`LOP32I` are the two-input members of the family and `PLOP3`
is the predicate twin.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the LUT model is checked in silicon: nine tables (`0x80`,
  `0xFE`, `0x96`, `0xE8`, `0xCA`, `0xC0`, `0x0C`, `0x33`, `0x55`) with `A = 0x0F`, `B = 0x33`,
  `C = 0x55`, the named ops `.AND/.OR/.XOR/.PASS_B`, and the immediate (`RuIR`) form, all
  compared against the `(A<<2)|(B<<1)|C` bitwise model
  ([`test_lop3.py`](../../../tests/asm_construct/test_lop3.py)).
- **Toolchain (ptxas 13.4, sm_120)** — the index convention is confirmed from the lowering of
  known boolean functions: `A & B → 0xC0`, `~A & B → 0x0C` (with ptxas swapping the sources
  for `A & ~B`), `A & (B|C) → 0xE0`, `A | (B&C) → 0xF8`, `A ^ (B|C) → 0x1E`, `~A → 0x33`
  with `A` in the second slot, majority `→ 0xE8`
  ([`../../../tools/probes/lut3_index_probe.py`](../../../tools/probes/lut3_index_probe.py)).
  Before the 2026-10 correction the `sm90/instr/lop3.md` table labelled `0x0C`, `0xE0` and
  `0x55` with the PTX operand order ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § History).
- **RTX 5090** — `Pu = (Rd != 0) POR|PAND Pp` was confirmed with both `Pp` values and with
  `Rd != 0` and `Rd == 0`; the old value of `Pu` is not part of the result
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu,
  [`test_lop3.py`](../../../tests/asm_construct/test_lop3.py)).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP3` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer timings: gap 2 to an ALU-Heavy consumer (`IADD3`), 3 fine
  / 4 safe coarse to an ALU-Lite consumer, gap 2 to an FMA-Lite consumer
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the LUT bit order above is `LOP3`'s; do not carry it to the uniform twin.
  `ULOP3` indexes its table as `(c, b, a)` — `a` and `c` swapped, verified against 15 LUT
  values ([`test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) header).

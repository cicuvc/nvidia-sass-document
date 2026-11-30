## Semantics

**Uniform-predicate three-input logic:** one or two uniform-predicate outputs from an 8-bit
truth table over three predicate inputs — `UPu` from `uimm8`, and on the two-output forms
`UPv` from `vimm8`; every input has its own independent `[!]` negate.  `uimm8` is split
across [76:72]+[66:64] and `vimm8` sits at [23:16]; the one-output forms pin the second
output field (`cop` [86:84]) ([`sm90/instr/uplop3.md`](../../sm90/instr/uplop3.md)
§ Semantics, § Modifiers).  The `LOP` flavour selects a named operation
(`AND`/`XOR`/`SEL`/`OR`) through the 16-bit `lop` field at [76:72]+[66:64]+[23:16] — the two
LUT byte positions read as one field — instead of reading them as two tables.

9 CLASS: the 0-register forms on `0x89c`, and 1/2/3-register forms on `0x129d`, `0x129e`,
`0x129f`, where uniform registers feed the predicate inputs through a `SIGN`-only modifier
(the sign bit of each source *is* the predicate input).  Predicate inputs are `UPp` [89:87],
`UPq` [79:77], `UPr` [70:68], outputs `UPu` [83:81] and `UPv` [86:84].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the truth-table index order is `(r, q, p)`, the same
  `p`/`r` swap `ULOP3` shows: `UPu = uimm8[(UPr) | (UPq)<<1 | (UPp)<<2]` and
  `UPv = vimm8[(UPr) | (UPq)<<1 | (UPp)<<2]`.  Verified with `uimm8` over all 8 input
  combinations × 4 LUTs, `vimm8` over 16 combinations, `!UPr` negation, and the
  1-output alternate form; outputs are read back through `UP2UR`'s UPR bitmask
  ([`test_uplop3.py`](../../../tests/asm_construct/test_uplop3.py) header,
  [`sm90/instr/uplop3.md`](../../sm90/instr/uplop3.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the two-output form keeps the one-op/clock UDP slope: the
  sweep's uniform-predicate class (`UISETP`, `UFSETP`, two-output `UPLOP3`, `UPSETP`,
  `UP2UR`) takes exactly 261 clocks for 256 independent operations, and the note singles out
  the two-UP-output `UPLOP3` as retaining that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Not measured**: the register-input (1/2/3-reg) variants, the `LOP` mode, and `PAND`
  (`pop`) — only the 0-register LUT forms were exercised on silicon.
- **RTX 5090 (GB202, sm_120)** — register-input `UPLOP3.LUT.SIGN` (`0x129f`) verified across all 8 `(URa[31], URb[31], URc[31])` sign-bit states (`0xe8` majority / `0x96` parity, 8/8 exact) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

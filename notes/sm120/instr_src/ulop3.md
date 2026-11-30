## Semantics

**Three-input uniform bitwise LUT:** `URd = LUT(URa, URb|imm32, URc)`, with the 8-bit truth
table in `imm8` [79:72].  The named-op (`LOP`) flavour encodes `lop` plus the `[~]` source
inversions into that same byte (`TABLES_op_0` for the register form, `TABLES_op_1` for the
immediate one), so both flavours are the one encoding with either a literal or a folded
table.  `pop` [80] is `POR`/`PAND`, `UPu` [83:81] the uniform-predicate output, and the `.X`
alternates add a `UPp` input ([`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § Semantics,
§ Bit layout).  Uniform twin of [`LOP3`](../../sm90/instr/lop3.md).

8 CLASS over two opcodes: `0x1292` (register `URb`) and `0x1892` (32-bit immediate at
[63:32]).  Shape `ULOP3[.LUT] [UPu,] URd, URa, URb|imm32, URc, imm8 [, UPp]`, with `URd`
[23:16], `URa` [31:24], the second source in the `Sb` slot and `URc` at [71:64].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the truth-table index is `(c, b, a)`, not `(a, b, c)`: bit
  `i` of the result is `LUT[(c_i) | (b_i)<<1 | (a_i)<<2]`, i.e. `URa` and `URc` are swapped
  relative to `LOP3`.  Verified against 15 LUT values; the named-op tables (`AND` = 0x80,
  `OR` = 0xFE, `XOR` = 0x96, `PASS_B` = 0xCC) are invariant under the swap, which is why the
  LOP forms "just work".  The `imm32` form and `~` inversion on sources (LOP mode) are
  verified too ([`test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) header,
  [`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the uniform-RF read service was measured *with this
  instruction* as the sensor: a three-row `ULOP3` stream alone takes 387 clocks for 128
  instructions (3.023 clocks/op) while the same three operands in one row run at 2.039
  clocks/op — one distinct row at about 1 inst/clock, two rows about 0.5, three about 0.333;
  rotating three consecutive URs average 1.5 row reads/instruction (about 0.655 inst/clock),
  three even-numbered URs 0.497, three indices four apart about 0.341
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Uniform RF is organized as 20 rows of
  four 32-bit words).
- **RTX 5090** — the 46-form sweep's logic/shift row (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`,
  `USGXT`, `UPRMT`, …) takes exactly 261 clocks for 256 independent operations, i.e. one
  operation per clock ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).

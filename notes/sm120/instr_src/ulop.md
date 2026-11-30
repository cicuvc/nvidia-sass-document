## Semantics

**Two-input uniform bitwise logic:** `URd = lop(URa, URb|imm32)`, where `lop` is one of the
named operations (`AND`, `OR`, `XOR`, `PASS_B`) with an optional `[~]` inversion on `URa`
and on `URb`.  The dump folds the `lop`+invert pair into the same 8-bit field [79:72] that
the [`ULOP3`](../../sm90/instr/ulop3.md) LUT forms carry literally (`TABLES_op_3(lop,
URa@invert)`), and pins the third source slot `Ra_URc` [71:64] — so `ULOP` is the
two-input member of the uniform logic family, the uniform twin of
[`LOP`](../../sm90/instr/lop.md) ([`sm90/instr/ulop.md`](../../sm90/instr/ulop.md) § Variants,
§ Encoding).

4 CLASS over two opcodes: `0x1292` with a `URb` register source and `0x1892` with a 32-bit
immediate at [63:32].  Shape `ULOP[.lop] [UPu,] URd, [~]URa, [~]URb|Sb [, UPp]`, with
`URd` [23:16], `URa` [31:24], `UPu` [83:81], `UPp` [89:87] and its `!` at [90], and `pop`
(`POR`/`PAND`) at [80].  Both opcodes are shared with `ULOP3`, so the mnemonic distinction is
the pinned third source plus the 2-input truth table, not the opcode.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing is measured for `ULOP` itself: the sm_90-side
  reference is dump-derived only and no probe or bench isolates the mnemonic.  The measured
  fact that applies is pipe-level: the fixed uniform scalar class is one fully pipelined UDP
  lane per subcore with admission capacity of one instruction per clock, and `ULOP/ULOP3` is
  in the sweep's logic/shift row, where 256 independent operations take exactly 261 clocks
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
  The form the probe exercises is `ULOP.XOR URd, UR8, UR9`
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)
  `OPS["ulop"]`).
- **Not measured**: the predicate output `UPu` / `pop` combination on the uniform forms has
  no silicon result recorded, and neither has the `[~]` on `URb`.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `AND`/`OR`/`XOR`/`PASS_B` with `UPu = (URd != 0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

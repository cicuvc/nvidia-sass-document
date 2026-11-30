## Semantics

**Two-input uniform logic with a 32-bit immediate:** `URd = lop(URa, imm32)`.  The dump pins
the third source slot (`Ra_URc` [71:64]), so the truth table depends on `URa` and the
immediate only, and the named `lop` with its `[~]` on `URa` is folded by
`TABLES_op_3(lop, URa@invert)` into the 8-bit field [79:72] that `ULOP3`'s LUT forms carry
literally.  It is the immediate member of the family — `ULOP` with `Sb` instead of `URb`,
and a strict two-input subset of `ULOP3`'s `(URa, imm32, URc)`
([`sm90/instr/ulop32i.md`](../../sm90/instr/ulop32i.md) § Variants,
[`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § ULOP32I vs ULOP3 imm).  Uniform twin of
[`LOP32I`](../../sm90/instr/lop32i.md).

2 CLASS, both on opcode `0x1892`: `ulop32i_ [UPu,] URd, [~]URa, Sb [!]:UPp` and the
`optionalUPp_` alternate.  The 32-bit immediate is `Ra_offset` [63:32]; `URd` [23:16],
`URa` [31:24], `UPu` [83:81], `UPp` [89:87] with its `!` at [90], `pop` (`POR`/`PAND`) at
[80].  The dump raises `OOR_REG_ERROR` for `URd`/`URa` and `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR`
for a bad `batch_t`/`usched_info` pair.  Note the opcode is shared with `ULOP`'s immediate
form and `ULOP3`'s immediate forms, so they are told apart by the pinned operands and the
class table, not by the opcode.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing is measured for `ULOP32I` itself: no test, probe or
  bench in the repo exercises the mnemonic, and the sm_90 reference is dump-derived only.
  The pipe-level result that does apply is the fixed uniform scalar class: one fully
  pipelined UDP lane per subcore with admission capacity of one instruction per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput,
  [`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission
  and execution pipes).  `ULOP32I` is not one of the 46 swept forms, so even that row is
  class evidence rather than a measurement of this mnemonic.
- **Not measured**: the `[~]`-inverted source, the `UPu`/`pop` predicate result, and the
  legal-encoding error paths.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `AND`/`XOR`/`OR` with 32-bit immediate, `UPu = (URd != 0)`, and `.PAND` predicate combination ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

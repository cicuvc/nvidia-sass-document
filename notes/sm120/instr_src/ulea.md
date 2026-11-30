## Semantics

**Uniform load-effective address:** a 32-bit address term built in a uniform register —
`URd = URb + (URc << scale)` (register form) or `URd = imm32 + (URc << scale)` (immediate
form).  `scaleU5` [79:75] is a shift count, so the shape is a base plus a scaled index; the
result feeds later uniform address arithmetic rather than addressing memory itself
([`sm90/instr/ulea.md`](../../sm90/instr/ulea.md) § Semantics).  It is the uniform twin of the
GPR [`LEA`](../../sm90/instr/lea.md).

14 CLASS over two opcodes: `0x1291` carries `URb`, `0x1891` a 32-bit immediate at [63:32].
Operand shape `ULEA[.HI|.LO][.X][.SX32] [UPu,] URd, [-]URa, [-]URb|Sb, URc, scale`; the `.X`
alternates add a `UPp` uniform-predicate input (`[!]` on it) and turn the source negates into
`[~]` inverts.  Fields: `hilo` [80] (`HI`/`LO`), `scaleU5` [79:75], `sz` [73] (`.SX32`),
`e` [72] (`[-]URa`), the paired uniform source at [71:64], `URd` [23:16], `URa` [31:24],
`UPu` [83:81], `UPp` [89:87].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the format's `URa` slot provably does not contribute:
  varying it `0..0x100` leaves the result unchanged.  Verified across scales `0..5` and
  several operand values, for both the register and the immediate form
  ([`sm90/instr/ulea.md`](../../sm90/instr/ulea.md) § Semantics,
  [`test_ulea.py`](../../../tests/asm_construct/test_ulea.py) header).
- **RTX 5090** — the `[-]` negates ([72] for `URa`, [63] for `URb`) do not act as a plain
  subtraction: both yield the same stable value and `URb` drops out of the sum.  The source
  note records this as an open question, not as semantics.
- **RTX 5090 (GB202, sm_120)** — `ULEA` is one of the forms in the 46-form fixed-UDP sweep's
  integer/address class (`ULEA`, `UCLEA`, `UIADD3`, `UIMAD.*`, `UIMNMX`, `UVIADD`,
  `UVIMNMX`), where 256 independent operations take exactly 261 clocks — one operation per
  clock ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
  The probe form is `ULEA.HI URd, UPT, UR8, UR9, UR10, 0x2`
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part**: the `.X`/`.SX32` combinations and the `.LO` variants;
  no probe isolates the source-negate form either.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.LO`, `.HI`, `.HI.X` (with `~URa` inverting the combined shifted high word), and `.HI.SX32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

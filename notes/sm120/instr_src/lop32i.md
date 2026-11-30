## Semantics

**Immediate-form two-input bitwise logic:** `Rd = op(Ra, imm32)` with a named function from
the `LOP` enum (`AND`=0, `OR`=1, `XOR`=2, `PASS_B`=3) folded into the 8-bit `imm8` field
[79:72] from `TABLES_op_3(lop, Ra@invert)`; the 32-bit literal sits in [63:32].  Only `Ra`
carries the `[~]` invert marker — the immediate cannot be inverted — and there is no LUT
operand and no third source.

The optional `Pu`/`Pp` pair is `LOP3`'s: `pop` [80] (dumped as `ftz`, `source: pop`) selects
`POR` or `PAND` of `(Rd != 0)` with `Pp`.  `IDEST_SIZE` is 32.

The dumped sm120 form is `lop32i_` and `lop32i_optionalPp_` over the single opcode `0x812` —
2 CLASS, and this mnemonic's shapes/opcodes are **identical** in the sm_90 and sm_120 dumps
(see *sm_90 ↔ sm_120*), so the sm_90 description applies unchanged.  It is the `.32I`
spelling of `LOP`'s opcode, sharing `int_pipe` and the FXU matrix with `LOP`/`LOP3`
([`sm90/instr/lop32i.md`](../../sm90/instr/lop32i.md)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `LOP32I` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer: gap 2 to an ALU-Heavy consumer, but 3 fine / 4 safe
  coarse to **both** an ALU-Lite and an FMA-Lite consumer.  The immediate form is one of the
  producers that misses the gap-2 FMA-Lite path its register siblings `LOP`/`LOP3` have
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix / FMA-Lite consumer).
- **RTX 5090** — no semantic battery of its own: the fixed-pipe probes carry it as
  `LOP32I.XOR PT, R40, R24, 0x12345678`, predicate destination discarded
  ([`probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **Not measured on the sm_120 part**: the `POR`/`PAND` `Pu` path of this form and the
  `optionalPp` alternate; the `Pu` behaviour quoted above is `LOP3`'s
  ([`sm90/instr/lop3.md`](../../sm90/instr/lop3.md) § Pu).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `LOP32I.AND` with `Pu = (Rd != 0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

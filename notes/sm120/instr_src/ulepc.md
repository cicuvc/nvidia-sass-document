## Semantics

**Uniform load-effective PC:** writes the address of the `ULEPC` instruction itself into an
even-aligned 64-bit uniform pair `{URd,URd+1}` (PC-only form), or
`(instr_addr + 16) + sImm58` in the immediate form — next-instruction-relative, which is why
a `#label(target)` operand resolves to `target - next_pc` and comes out as the target's
address.  It is the uniform-datapath sibling of [`LEPC`](../../sm90/instr/lepc.md)
([`sm90/instr/ulepc.md`](../../sm90/instr/ulepc.md) § Semantics (verified on sm_120)).
`IDEST_SIZE` is 64, the destination is `URd` [23:16], the guard is a uniform predicate
(`Pg`/`Pg_not` [14:12]/[15]), and the immediate is a 58-bit signed PC offset (placed at
[81:24]).

3 CLASS over two opcodes: `0x13ce` (PC only), `0x19ce` (`RSImm(58)`, plus the relocatable
`ulepc_rel_` alternate with `/rel`).  Every CLASS raises `MISALIGNED_REG_ERROR` for an odd
`URd` and `OOR_REG_ERROR` past the URF.  Explicit register-group syntax is required
(`ULEPC {UR16,UR17}`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the PC-only form returns the instruction's own address:
  with the GPR twin `LEPC {Rd,Rd+1}` placed one instruction later, both return their own
  addresses and the two values differ by exactly `0x10`
  ([`sm90/instr/ulepc.md`](../../sm90/instr/ulepc.md) § Semantics (verified on sm_120),
  [`test_ulepc.py`](../../../tests/asm_construct/test_ulepc.py) header).
- **RTX 5090** — the immediate form is `(instr_addr + 16) + sImm58`: equal to
  `LEPC Rd, #label(tgt)` for the same label, and for raw immediates (`+0x40`, `-0x10`) the
  arithmetic matches the dump's convention.
- **RTX 5090** — the high word of the 64-bit pair reads 0 for kernel-text addresses (this
  driver maps text below 4 GB).
- **RTX 5090** — the assembler reproduces the four reference vectors
  (`ULEPC {UR4,UR5}` = `0x00000000000473ce`, and the `0x40` / `-0x10` immediates on
  `0x19ce`) and the decoder round-trips them
  ([`tools/decode_ulepc.py`](../../../tools/decode_ulepc.py)).
- **Not measured**: the `.REL` relocatable alternate is linker-only, and diverged warps are
  untested (the PC is warp-uniform by construction).
- **RTX 5090 (GB202, sm_120)** — `ULEPC.REL` verified: returns `next_PC + imm` (`ULEPC.REL +0x40` placed `0x10` after `ULEPC` yields `ULEPC + 0x60`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

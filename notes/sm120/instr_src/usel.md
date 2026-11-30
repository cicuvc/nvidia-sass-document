## Semantics

**Uniform conditional select:** `URd = UPp ? URa : URb` (register form, `0x1287`) or
`URd = UPp ? URa : imm32` (immediate form, `0x1887`); `[!]UPp` inverts the selector
([90]), `URd` is [23:16], `URa` [31:24], `UPp` [89:87], and the 32-bit immediate of the
immediate form sits in the `Ra_offset` slot [63:32].  The `.64` CLASSes on `0x1c87`
(register pair) and `0x1487` (immediate) move the same select to an even-aligned 64-bit
pair (`{URd,URd+1} = UPp ? {URa,URa+1} : {URb,URb+1}|zext(imm)`); their immediate operand is a
33-bit `Sb` at [64:32], and every `.64` CLASS raises `MISALIGNED_REG_ERROR` for `URd`, `URa` and
`URb` ([`sm90/instr/usel.md`](../../sm90/instr/usel.md) § Semantics, § Bit layout,
[`test_usel.py`](../../../tests/asm_construct/test_usel.py) header).

4 CLASS total in the sm120 dump.  Uniform twin of [`SEL`](../../sm90/instr/sel.md); the
uniform floating-point select is a different mnemonic (`UFSEL`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — both the 32-bit form `URd = UPp ? URa : URb|imm` and the 64-bit
  form `USEL.64` (register pair and immediate) are silicon-verified on both true and false paths
  with `[!]UPp` negation ([`test_usel.py`](../../../tests/asm_construct/test_usel.py)).
  (An earlier version of `test_usel.py` reported a false `{URb, URb}` quirk on the `.64` register
  false path because its own dummy-wait sequence `UMOV UR9, UR8` overwrote `UR9` before `USEL.64`;
  using a disjoint scratch register confirms `{URb, URb+1}` is read intact.)
- **RTX 5090** — the assembler reproduces the register, immediate and `!UP0` vectors as well
  as both `.64` forms (`USEL UR4, UR6, UR8, UP0` = `0x0000000806047287`,
  `USEL.64 {UR4,5}, {UR6,7}, {UR8,9}, UP0` = `0x0000000806047c87`;
  [`tools/decode_usel_umov.py`](../../../tools/decode_usel_umov.py),
  [`test_usel.py`](../../../tests/asm_construct/test_usel.py)).
- **Not measured**: throughput or issue cost — `USEL` is not one of the 46 swept UDP forms,
  so only its result values are silicon-verified.

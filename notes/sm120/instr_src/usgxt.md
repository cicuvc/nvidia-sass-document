## Semantics

**Uniform sign/zero-extend from a bit position:** take the low `N` bits of `URa` and extend
them to 32 bits, where `N` is the third operand — `URb` on `0x129a`, a 32-bit immediate on
`0x189a`.  `fmt` [73] selects the extension (`S32` sign-extend is the default, `.U32`
zero-extends) and `cw` [75] the width handling (`.C` clamp is the default: `N` is unmasked
and `N >= 32` returns `URa` unchanged; `.W` wraps, `N mod 32`).  `N = 0` gives 0
([`sm90/instr/usgxt.md`](../../sm90/instr/usgxt.md) § Semantics,
[`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) header).  It is the uniform
twin of [`SGXT`](../../sm90/instr/sgxt.md), at the same mode-bit positions.

2 CLASS in the sm120 dump; fields `URd` [23:16], `URa` [31:24], `URb` [39:32], `cw` at [75],
`fmt` at [73].  The dump raises `OOR_REG_ERROR` for `URd`/`URa`, and for `Sb` as well on the
register form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the semantics are identical to `SGXT`: 16 cases including
  the immediate form — sign and zero extension, `N = 0` → 0, clamp `N >= 32` → `URa`
  unchanged, wrap `N mod 32` (`32` → 0, `33` → 1)
  ([`sm90/instr/usgxt.md`](../../sm90/instr/usgxt.md) § Semantics,
  [`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) header).
- **RTX 5090** — the assembler reproduces the five reference vectors for the same form
  (`USGXT UR4, UR6, UR8` = `0x000000080604729a`, with `cw` at [75] and `fmt` at [73] being
  the only differences between `.C`/`.W`/`.U32` spellings;
  [`tools/decode_usgxt_uflo.py`](../../../tools/decode_usgxt_uflo.py),
  [`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py)).
- **RTX 5090 (GB202, sm_120)** — `USGXT` is in the 46-form fixed-UDP sweep's logic/shift row
  (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`, `USGXT`, `UPRMT`): 256 independent operations take
  exactly 261 clocks, one operation per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Not measured**: the `Sb`-immediate form's full range and the error paths; only one
  immediate vector was exercised.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.S32` sign-extend vs `.U32` zero-extend of low `width` bits, `.C` clamp-at-32 vs `.W` wrap-mod-32 ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

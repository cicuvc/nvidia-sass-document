## Semantics

**Plain left shift:** `SHL` is an `*(ALT)*` class of the same opcode family as `SHF`, differing only in the
bits that `SHF` uses as modifiers ([`sm90/instr/shl.md`](../../sm90/instr/shl.md) § Variants).

- The dump fixes direction bit [76] to 0 (`.L`), `fmt` bits [74:73] to 3 (the `SHF.*.U32` value), half-select
  bit [80] to 0 (`LO`) and the funnel-high register field [71:64] to `*255` (RZ).  So `SHL Rd, Ra, Rb` is the
  `SHF.L.U32 Rd, Ra, Rb, RZ` decode: `Rd = low32(Ra << amount)` with no second funnel half.
- `cw` bit [75] (`.C` default / `.W`) is the only modifier left: `.C` **clamps** shift amounts `>= 32` to `32`
  (producing `0`), while `.W` **wraps** shift amounts modulo 32 (`amount & 31`).  There is no 64-bit and no
  arithmetic form.

The sm_120 dump has 4 CLASS: `shl__RRR_RRR` (`0x219`), `shl__RUR_RUR` (`0x1c19`, amount in a UR),
`shl__RuIR_RIR` (`0x819`, amount as an immediate) and `shl_imm_` (`0x419`).  The last one mirrors `SHF`'s
`0x419` shape rather than its own: the **value** is the 32-bit immediate and the amount comes from a
register, so it renders as `SHL Rd, imm, Rb`.  The sm_90 constant-bank classes `RCR` (`0xa19`) and `RCxR`
(`0x1a19`) are **absent** from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — functional verification across shift amounts `0, 1, 4, 31, 32, 33, 40, 64`
  confirms `.C` (default) clamps at 32 (`amt >= 32 → 0x00000000`) and `.W` wraps modulo 32
  (`32 → amt 0`, `33 → amt 1`, `40 → amt 8`, `64 → amt 0`)
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — `SHL` is one of the exhaustively measured ALU-Heavy mnemonics: gap 2 into an
  ALU-Heavy consumer, 3 fine / 4 safe into an ALU-Lite consumer, and gap 2 into an FMA-Lite consumer (the one
  row `SHL` shares with `IADD3`/`LOP3`/`PRMT`/`SGXT`)
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the leaf runs about 0.5 inst/clock with an admission window of about 12 outstanding
  operations per subcore; the shift/logic/shift-add members of ALU Heavy expose one approximately two-clock
  admission domain ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family
  admission, § Simple INT; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).

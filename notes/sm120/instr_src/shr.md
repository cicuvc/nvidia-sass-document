## Semantics

**Plain right shift:** `SHR` is an `*(ALT)*` class of the `SHF` opcode family with the funnel wiring fixed
([`sm90/instr/shr.md`](../../sm90/instr/shr.md) § Encoding).

- Direction bit [76] is fixed to 1 (`.R`) and half-select bit [80] to 1 (`HI`); the class remaps its `Ra`
  source into the funnel-high field [71:64] and fixes the low funnel half [31:24] to `*255` (RZ).  So
  `SHR Rd, Ra, amount` is the `SHF.R.<fmt>.HI Rd, RZ, amount, Ra` decode — the shifted value sits in the
  high half, which is the form ptxas emits for `v >> k` and `sign(v)`.
- `fmt` is `/FMT_S32_U32` with `S32` as the dump's default (arithmetic right shift), and `U32` for logical
  right shift.  `cw` bit [75] (`.C` default / `.W`) selects clamp-at-32 vs wrap-mod-32: `.S32.C` fills with
  the sign bit for `amt >= 31`, `.U32.C` returns `0` for `amt >= 32`, and `.W` uses `amt & 31`.

The sm_120 dump has 3 CLASS — `shr__RRR_RRR` (`0x219`), `shr__RIR_RIR` (`0x819`, amount immediate) and
`shr__RUR_RUR` (`0x1c19`, amount in a UR).  There is no `RRU`/`RRuI` shape (SHR has no funnel-high operand
to immediatise), and the sm_90 constant-bank classes `RCR` (`0xa19`) and `RCxR` (`0x1a19`) are **absent**
from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — functional verification of `SHR` (`.S32.C`), `SHR.W` (`.S32.W`),
  `SHR.U32` (`.U32.C`), and `SHR.U32.W` across shift amounts `0, 1, 4, 31, 32, 33, 40, 64` on
  `0x80000005` confirms arithmetic vs logical right shift and `.C` clamp-at-32 vs `.W` wrap-mod-32
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — `SHR` is in the exhaustively measured ALU-Heavy catalog: gap 2 into an
  ALU-Heavy consumer, 3 fine / 4 safe into both an ALU-Lite and an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the ALU-Heavy leaf it shares runs about 0.5 inst/clock with an admission window of about 12
  outstanding operations per subcore ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)
  § Scalar family admission; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous
  depths); `SHR`'s own admission window is not separately profiled.

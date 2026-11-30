## Semantics

**Plain right shift:** `SHR` is an `*(ALT)*` class of the `SHF` opcode family with the funnel wiring fixed
([`sm90/instr/shr.md`](../../sm90/instr/shr.md) § Encoding).

- Direction bit [76] is fixed to 1 (`.R`) and half-select bit [80] to 1 (`HI`); the class remaps its `Ra`
  source into the funnel-high field [71:64] and fixes the low funnel half [31:24] to `*255` (RZ).  So
  `SHR Rd, Ra, amount` is the `SHF.R.<fmt>.HI Rd, RZ, amount, Ra` decode — the shifted value sits in the
  high half, which is the form ptxas emits for `v >> k` and `sign(v)`.
- `fmt` is `/FMT_S32_U32` with `S32` as the dump's default, and any other value raises
  `Invalid fmt field value`.  So `SHR` has **no** 0–63 64-bit form: only the 32-format pair exists, which
  the SHF measurement shows clamping its `.C` amount at 32.  `cw` bit [75] (`.C` / `.W`) is the other
  modifier.

The sm_120 dump has 3 CLASS — `shr__RRR_RRR` (`0x219`), `shr__RIR_RIR` (`0x819`, amount immediate) and
`shr__RUR_RUR` (`0x1c19`, amount in a UR).  There is no `RRU`/`RRuI` shape (SHR has no funnel-high operand
to immediatise), and the sm_90 constant-bank classes `RCR` (`0xa19`) and `RCxR` (`0x1a19`) are **absent**
from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `SHR` is in the exhaustively measured ALU-Heavy catalog: gap 2 into an
  ALU-Heavy consumer, 3 fine / 4 safe into both an ALU-Lite and an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the ALU-Heavy leaf it shares runs about 0.5 inst/clock with an admission window of about 12
  outstanding operations per subcore ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)
  § Scalar family admission; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous
  depths); `SHR`'s own admission window is not separately profiled.
- **RTX 5090** — the arithmetic-`HI` idiom `SHR` stands for was verified through `SHF`: at `0x28` the
  `U32` format shifts by 32 while `U64` shifts by 40, `.S32` is arithmetic over the full 64-bit funnel, and
  `.W` at `0x20`/`0x23` equals `k` = 0/3
  ([`sm90/instr/shf.md`](../../sm90/instr/shf.md) § Format-boundary confirmation).
- **Not measured**: no battery exercises `SHR` itself, so the fixity of the direction/half-select bits and
  the S32-only `fmt` range are dump facts, and the `.C` amount clamp is inferred from the measured SHF
  32-format behaviour rather than observed on `SHR` ([`sm90/instr/shr.md`](../../sm90/instr/shr.md)
  § Legal-encoding conditions).

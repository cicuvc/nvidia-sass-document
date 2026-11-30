## Semantics

**Bitmask from position and width:** `Rd = ((1 << width) - 1) << pos`, truncated to 32 bits, where **`Ra`
is the start position and `Rb` the width** — silicon-confirmed as pos = 4, width = 3 → `0x70`, not the other
way round ([`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md) § Semantics).

`cw` bit [75] selects clamp (`.C`, the default) or wrap (`.W`):

- **`.C`** — operands used as-is; the "clamp" is only the natural 32-bit truncation of the shifted mask, not
  a width clamp: `pos` = 2 with `width` = 32 gives `0xFFFFFFFC`, not `0x3FFFFFFC`.  `pos >= 32` → 0, and
  `width >= 32` → all bits below the position (`pos` = 0, `width` = 32 → `0xFFFFFFFF`).
- **`.W`** — `pos & 31` and `width & 31` first, then the same formula (`width` = 32 → 0).  Bits shifted
  past bit 31 are dropped, not wrapped to the low end.

The sm_120 dump keeps 3 CLASS — `bmsk__RRR_RRR` (`0x21b`), `bmsk__RuIR_RIR` (`0x81b`) and `bmsk__RUR_RUR`
(`0x1c1b`) — and drops the sm_90 constant-bank shapes `RCR` (`0xa1b`) / `RCxR` (`0x1a1b`).  The op is the
PTX `bfi` mask pattern `(1 << width) - 1` shifted by the position.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the formula, the C/W divergence at `width >= 32` (C keeps all bits, W uses
  `width & 31`) and at `pos >= 32` (C → 0, W wraps to `pos & 31`) were verified by a 14-case battery plus a
  three-concurrent-block `RUR` case, all against the assembler rather than ptxas
  ([`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md) § SM120 verification
  (`tests/asm_construct/test_bmsk.py`, RTX 5090)).
- **RTX 5090** — ptxas does not emit `BMSK` from plain C on sm_120: `(1u << n) - 1` lowers to `SHF.L` +
  `LOP3`, which is why the op is exercised directly (same section of
  [`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md)).
- **RTX 5090** — `BMSK` is an ALU-Heavy producer with gap 2 into an ALU-Heavy consumer and 3 fine / 4 safe
  into both an ALU-Lite and an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — a 128-operation `BMSK` stream increments only `aluheavy`, which resolved the earlier
  apparent PRMT/BMSK Heavy/Lite split as an NCU launch-ID pairing error; the ALU-Heavy leaf it shares runs
  about 0.5 inst/clock ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Static spec
  family versus measured leaf; [`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar
  family admission).
- **RTX 5090** — the encodings are also pinned offline by the repo's decoder
  ([`../../../tools/decode_bitops.py`](../../../tools/decode_bitops.py)).

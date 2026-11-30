## Semantics

**Integer to F32 on the integer pipe:** `Rd = (float)Rb`, the modern replacement for the legacy
`mio_pipe` `I2F` — ptxas emits `I2FP` for `(float)int_val` / `cvt.f32.u32`.  Single conversion,
so there is no packing; the destination is always F32.

- `srcfmt` at [85:84],[74]: 4 = `U32`, 5 = `S32`.
- `dstfmt` (`sz`) at [77:75]: 2 = `F32` only.
- `.rnd` at [79:78]: RN = 0, RZ = 3 — only these two are legal
  ([`sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Modifiers).

The dumped sm_120 encoding has **4 CLASS**: `RRR` 0x245, `RUR` 0x1c45 (uniform `URb`) and
`RsIR`/`RuIR`, which share opcode 0x845 (32-bit immediate).  The sm_90 `RCR`/`RCxR` const-bank
forms have no sm120 CLASS.  The dump keeps `INST_TYPE_COUPLED_MATH` (coupled scoreboard, no
variable-latency retype) and `MIN_WAIT_NEEDED = 0` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — I2FP executes on **ALU Heavy**, not on MIO/XU: it adds exactly
  +128 to the `aluheavy` NCU counter, and the dot-vs-conversion split is resolved —
  `F2FP/F2IP/I2FP/I2I/I2IP` are "ALU-Heavy operations, not FMA or MIO conversions"
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — bypass boundaries from the isolated per-gap sweeps: gap 2 to another ALU-Heavy
  consumer (`IADD3`), and 3 fine / **4 safe coarse** to an ALU-Lite consumer and to an FMA-Lite
  consumer (`FADD`) — it is *not* in the fast gap-2 crossing class that `IABS`/`I2I`/`I2IP`
  reach ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the measured local limit is about 0.5 inst/clock on the fixed ALU-Heavy packed
  conversion path before RF-source costs, with no XU credit involved
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **Not measured** on any host: the conversion value itself.  No test compares an assembled
  `I2FP` result against a reference, so the U32/S32 handling and the RN/RZ rounding of
  halfway cases are unverified ([`sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `I2FP.F32.S32` under `.RN` (`0x4f000000`) and `.RZ` (`0x4effffff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

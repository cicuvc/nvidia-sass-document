## Semantics

**FP32 fused multiply-add with a 32-bit immediate multiplicand:** `Rd = Ra * Sb + Rc`, where
`Sb` is a binary32 literal carried in bits [63:32] and the addend `Rc` sits in [71:64]; the
product and the addend share one rounding.  It is `FFMA`'s fused operation with the B operand
read from the instruction word instead of a register: the sm_120 dump keeps both spellings on
one opcode — `0x823` is listed both for `FFMA`'s `RIR` CLASS (`Register × F32Imm × Register`)
and for `FFMA32I` ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Variant overview) — and
the two encodings differ only in that `FFMA32I` pins the rounding field.

`Ra` and `Rc` accept negate `-` and absolute `||`; the immediate accepts neither.  `sat`
[77] and the two-bit `fmz` field [80],[76] are spellable, but `rnd` [79:78] is fixed to 0 in
the dumped CLASS, so `FFMA32I` is RN-only — none of `FFMA`'s `.RM`/`.RP`/`.RZ` forms exist.
`.reuse` bits exist for `Ra` and `Rc` only, since the immediate costs no register read.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FFMA32I` is in the measured FMA-Lite producer set, written
  with the immediate as a hex float: `FFMA32I R40, R24, 0f3f000000, R28`.  It measures the
  same matrix as `FADD`/`FFMA` — gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy, gap 1
  still reading the old destination — and the note records no distinction between add,
  multiply, fused multiply-add and immediate forms at the result-ready boundary
  ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite operations).
- **RTX 5090** — leaf counter: +128 FMA Lite per 128-instruction stream
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite), the same leaf
  as the register `FFMA`.
- **Not measured**: no bit-exact arithmetic test runs `FFMA32I` (no rounding, saturation,
  denormal or NaN vectors), so its fused-rounding behaviour is inherited from the `FFMA`
  bit-level work rather than re-measured
  ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Verified (SM120 bit-level
  verification)).  The one measured `FFMA` immediate-throughput variant is the C-side
  immediate spelling, not this B-side form
  ([`test_ffma_throughput.py`](../../../tests/asm_construct/test_ffma_throughput.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `FFMA32I R11, R8, 0f40000000, R10` (`3.0 * 2.0 + 1.5 = 7.5`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

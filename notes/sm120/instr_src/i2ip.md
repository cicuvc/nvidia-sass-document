## Semantics

**Packed integer to narrower integer:** `Rd = saturate(relu(truncate(Rb, dstfmt)))` — converts
from S32 and packs several destination elements into one 32-bit register.  Three packing
densities share opcode 0x239 and are selected by `dstfmt`:

- base family: 4×8b or 2×16b (`U8`/`S8`/`U16`/`S16`);
- `24` family: 8×4b (`U4`/`S4`, INT4 quantisation);
- `28` family: 16×2b (`U2`/`S2`, INT2 quantisation).

`satrelu` is `nosatrelu` by default and `RELU` in the ALT classes (clamp negatives to 0); the
base 8/16-bit family additionally carries an `.H0`/`.H1` extract bit, while the 4- and 2-bit
families expose only the limited extract form.  `dstfmt` sits at [77:76], `srcfmt` (S32 = 0)
at [73] ([`sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics).

The dumped sm_120 encoding has **18 CLASS**: 3 families × {`nosatrelu`, `relu` ALT} × 3 operand
shapes (register `0x239`, uniform-B and immediate), all with the four operands `Rd, Ra, Rb, Rc`.
It stays `INST_TYPE_COUPLED_MATH` with `MIN_WAIT_NEEDED = 0` (this note's *Properties* table).

## Measured behaviour

- **No I2IP-specific measurement exists.**  The instruction is covered by the pipe-level sweeps
  only; no test executes an assembled `I2IP` variant against a reference, so the packing
  densities, the `.RELU` clamp and the extract bit are unverified on silicon
  ([`sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the pipe-level facts that do apply: I2IP is an **ALU Heavy**
  operation (+128 on the `aluheavy` NCU counter, no FMA/MIO contribution, about 0.5 inst/clock
  before RF-source costs) ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — its result reaches another ALU-Heavy consumer and an ALU-Lite consumer at gap 2
  (`IABS`, `I2I`, `I2IP` are the only producers in that early class), and an FMA-Lite consumer
  at 3 fine / **4 safe coarse** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the packed conversion path carries no XU credit, so it cannot queue behind
  `MUFU`/MIO traffic ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.SAT.H0`, `S8.RELU.H1`, `S4.SAT.24`, and `U2.SAT.28` match the exact `UI2IP` packing model ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## Semantics

**F32 to packed 8-bit integer on the integer pipe:** `Rd = trunc/round((float)Rb, dstfmt)` —
the reverse of `I2FP`, with two 8-bit results merged into one 32-bit destination.  The source is
always F32; the destination is `U8` or `S8` (`dstfmt` 0/1) ([`sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics).

Modifiers, as the sm_120 dump exposes them:

- `.rnd` at [79:78] — `ROUND` (round to nearest) or `TRUNC` (towards zero);
- `dstfmt` (`op`) at [77:76] — `U8` = 0, `S8` = 1;
- `.RELU` at [75] — clamp negatives to 0, and it is **illegal for an unsigned destination**
  (`ILLEGAL_INSTR_ENCODING_ERROR`: ".RELU cannot be specified for unsigned destination type");
- `.NTZ` at [74] and the `.H0`-defaulted extract bit at [72] — dump tokens only; nothing in the
  repo measures what they select.

The dumped sm_120 encoding has **5 CLASS** — `RRR` 0x243, `RRI` 0x443, `RIR` 0x843, `RUR`
0x1c43 and `RRU` 0x1e43 — all four-operand (`Rd, Ra, Rb, Rc`), whereas the sm_90 note records
nine mostly two-register forms; the sm_90 `RRC`/`RRCx`/`RCR`/`RCxR` const-bank shapes are gone.
The dump keeps `INST_TYPE_COUPLED_MATH` and `MIN_WAIT_NEEDED = 0`.

## Measured behaviour

- **No F2IP-specific measurement exists.**  The instruction appears in the pipe-level probes only;
  no test runs an assembled `F2IP` variant and compares the packed bytes, so the merge order, the
  extract bit, ROUND-vs-TRUNC and saturating behaviour are unverified on silicon
  ([`sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that does apply: F2IP is an **ALU Heavy**
  operation (+128 on the `aluheavy` NCU counter, nothing on the FMA or MIO counters, about
  0.5 inst/clock before RF-source costs)
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090** — its result needs the normal cross-leaf path: gap 2 to another ALU-Heavy
  instruction, but 3 fine / **4 safe coarse** to an ALU-Lite consumer and to an FMA-Lite
  consumer — unlike the narrow `I2I`/`I2IP` results, which cross at 2
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § ALU-Lite consumer, § FMA-Lite consumer).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.ROUND.H0` and `S8.TRUNC.RELU.H1` match the exact `UF2IP` packing model ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

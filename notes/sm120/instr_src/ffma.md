## Semantics

**FP32 fused multiply-add:** `Rd = Ra * Rb + Rc`.  The 48-bit product participates in a
single rounding with the addend, so `FFMA` is not `FMUL` + `FADD` (proved on the sm_120 part
below).  Every source accepts the negate `-` and absolute `||` modifiers; `RZ` reads as
+0.0 and writing `RZ` discards the result.

The dumped sm_120 encoding has the register (`RRR`), `Sc`-immediate (`RRI`), `Sb`-immediate
(`RIR`) and uniform-register (`RUR`, `RRU`) forms.  Modifier fields: `rnd` [79:78] =
RN/RM/RP/RZ, `sat` [77], `fmz` [80],[76] = plain / `FMZ` / `FTZ`; a disallowed
`fmz`/`rnd` combination raises `ILLEGAL_INSTR_ENCODING_ERROR`.  The sm_90 const-bank forms
(`RRC`, `RRCx`, `RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the rounding model is bit-exact at
  `tests/asm_construct/test_ffma.py` + `fma_ref.py`: 160/160 cases (120 random vectors ×
  RN/RM/RP/RZ/FTZ plus 40 structured), cross-checked against a Fraction-based rounder over
  20k vectors per mode ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Verified (SM120
  bit-level verification) → rounding modes).
- **RTX 5090** — ties go to the even mantissa; overflow gives ±inf under RN/RP but clamps
  to ±max-finite under RM/RZ; exact cancellation `a*b == -c` gives `+0`, except **`-0`
  under RM**; underflow below the denormal grid gives `+0` even without `.FTZ`.
- **RTX 5090** — fusion is real: `a = b = 2^23+1`, `c = 2^22` rounds to `0x56800003` as one
  rounding but to `0x56800002` as `FMUL`+`FADD`, 1 ULP apart.
- **RTX 5090** — plain FFMA preserves denormal inputs *and* results; `.FTZ` flushes the
  three denormal inputs and the subnormal result sign-preserving; **`.FMZ` is not `.FTZ`**:
  denormal multiply inputs flush to **+0** (sign-neutral), the denormal addend flushes
  sign-preserving, and a subnormal *product* stays uncollapsed in the fused sum.
- **RTX 5090** — every NaN-producing input (payload/sign NaN, `inf*0`, `inf + -inf`)
  returns the canonical `0x7fffffff`, not `0x7fc00000`.
- **RTX 5090** — dependent chain ≈ 5.44 cycles (the consumer waits the write scoreboard);
  independent throughput 6.18 cycles/op, identical to the NOP baseline, i.e. FFMA adds no
  marginal cost over the single-warp issue floor ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md)
  § Empirical latency & throughput).  For cross-instruction forwarding, the whole FP32
  FMA-Lite producer set reaches every scalar consumer leaf at gap 2, and gap 1 still reads
  the old destination ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite
  operations).
- **Not measured on the sm_120 part**: `.reuse` (needs a paired consumer) and the sm_90
  const-bank forms.  `FFMA.RZ` needed an assembler lexer fix (`RZ` was read as a register
  token), so pre-fix tooling cannot assemble that spelling.

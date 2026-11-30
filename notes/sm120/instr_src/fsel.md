## Semantics

**FP32 conditional select:** `Rd = Pp ? Ra : Rb` — a per-lane mux whose sources carry the
float modifiers `-` (negate) and `||` (absolute), plus `.FTZ` [80] for denormal-input
flushing.  It is the float twin of `SEL` (opcode 0x207): same shape, same pipe, extra float
modifiers, base opcode 0x208.  The select predicate is written `[!]Pp` (`Pp` [89:87] with
`Pp@not` [90]); unlike FSETP no predicate is *produced*, so the only outputs are `Rd` and the
write/anti-dependency effects.

The dumped sm120 encoding has the register (`fsel__RRR_RRR`, 0x208), Sb-immediate
(`fsel__RIR_RIR`, 0x808) and uniform-register (`fsel__RUR_RUR`, 0x1c08) forms — 3 CLASS.  The
sm_90 dump's const-bank classes (`RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔
sm_120*); `INSTRUCTION_TYPE` is still `INST_TYPE_COUPLED_MATH`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — no FSEL-specific arithmetic or bit-level verification exists:
  the sm_90 note carries only the encoding and a "1 cycle output typical" remark that is not a
  silicon result ([`sm90/instr/fsel.md`](../../sm90/instr/fsel.md) § Latency), so only the
  pipe-level measurements below apply.
- **RTX 5090 (pipe level, applies here)** — as a measured ALU-Lite producer, FSEL's GPR
  result is ready at gap 2 to ALU Lite, ALU Heavy and FMA Lite consumers, with gap 1 reading
  the old destination ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — FSEL is one of the five-credit ALU-Lite forms (`FSEL`, `FSET`, `FSETP`,
  `FMNMX`, `IMNMX`, `ISETP`, `IADD32I`, `MOV32I` …), distinct from the ~3-credit register
  `IADD`/`MOV`/`SEL` class ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths), and NCU puts it on ALU Lite
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite
  hierarchy).
- **RTX 5090** — the predicate *input* has no FSEL-specific vector; the nearest measured edge
  is the ALU-Lite selector operand, ready at 3 fine / 4 safe, versus 7 fine / 12 coarse for an
  instruction guard or CBU branch ([`alulite_latency.md`](../alulite_latency.md)
  § Predicate results).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `PT`/`!PT` selection and `.FTZ` subnormal flushing ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

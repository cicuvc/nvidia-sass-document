## Semantics

**FP64 fused multiply-add:** `Rd = Ra * Rb + Rc`; the product takes part in a single rounding
with the addend.  All four operands are 64-bit register pairs (even-aligned, ≠R254).  `.rnd` at
[79:78] = RN (hidden) / RM / RP / RZ — the four modes share one Lo64, only Hi64 `rnd` moves.
Every source takes `-` and `||`: `Ra` negate [72] / absolute [73], `Rb` negate [63] / absolute
[62], `Rc` negate [75] / absolute [74].  `.reuse` on Ra/Rb/Rc lives in the opex table and is
incompatible with DRAIN tokens
([`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) § Modifiers).

The dumped sm_120 encoding has **5 CLASS**: `RRR` 0x22b, `RRsI` 0x42b (addend immediate),
`RsIR` 0x82b (multiplier immediate), `RUR` 0x1c2b (`URb`) and `RRU` 0x1e2b (`URc`).  The four
const-bank shapes of the sm_90 table (`RRC`, `RCR`, `RCxR`, `RRCx`) have no sm120 CLASS; the
sm120 dump also retypes the instruction `INST_TYPE_DECOUPLED_RD_WR_SCBD` / `$VQ_FP64` (this
note's *Properties* table), where the sm_90 note has `INST_TYPE_COUPLED_EMULATABLE`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DFMA is the slowest member of the redirect group: fresh at
  nominal gap **20** in the fine stall-1 NOP stream, *stale/non-stable through 48* in the
  coarse few-NOP layout, permanently fresh only from 56
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — like DADD/DMUL it completes asynchronously into a two-GPR result and releases
  a write scoreboard; the measured gaps describe favourable issue layouts, not a fixed latency
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).
- **RTX 5090** — DFMA adds exactly +128 to the `fp64` NCU counter, so it executes on the one
  exposed FP64 domain shared with CLMAD, DADD, DMUL and DSETP
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **RTX 5090** — the FP64 service row is 7 usable aggregate credits per subcore, at most 4
  consecutive fast admissions from one warp, backend occupancy about 1 instruction/16 clocks
  per SM ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **H100 (GH100, sm_90)** — DFMA is the one FP64 instruction whose admission does not hide the
  yield switch cycle: 2.01 → **3.01** cyc/inst, while DADD (same pipe) does hide it, so the
  extra cycle belongs to DFMA's admission and not to the FP64 datapath
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § yield = 1-cycle warp-switch cost, confirmed on GH100).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump), the `.reuse`
  hint, and operand negation through the PTX front end (the negate/abs bits themselves are
  always available) ([`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) § Open questions).

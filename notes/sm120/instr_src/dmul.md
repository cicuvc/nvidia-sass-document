## Semantics

**FP64 multiply:** `Rd = (±|Ra|) * (±|Rb|)` on 64-bit register pairs (even-aligned, ≠R254),
same structural family as FMUL (F32) and HMUL2 (F16).  `.rnd` is a plain 2-bit field at
[79:78] — RN=0 (hidden), RM=1, RP=2, RZ=3 — identical to DADD/DFMA, and it lives in Hi64.
Negate [72] and absolute [73] apply to `Ra`, negate [63] / absolute [62] to `Rb`.  No FTZ:
FP64 keeps denormals ([`sm90/instr/dmul.md`](../../sm90/instr/dmul.md) § Modifiers / fields).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x228, `RUR` 0x1c28 (uniform `URb`) and
`RsIR` 0x828 (FP64 immediate — high 32 bits at [63:32], low 32 bits implied 0).  The sm_90
`RCR`/`RCxR` const-bank forms have no sm120 CLASS, and the sm120 dump types the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` with `$VQ_FP64` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DMUL sits on the same redirectable FP64 path as DADD: the
  isolated unsafe-schedule sweep makes the value fresh at nominal gap **16** in the fine
  stall-1 NOP stream, stale through 40 in the coarse few-NOP layout, permanently fresh from
  48, and low/high halves always agree
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — the tested gaps were 8, 12, 16, 20, 24, 28, 32, 40, 48, 56, 64; the 16 is an
  observation after an empty redirect path, not an arithmetic pipeline latency, so it must
  not enter a fixed-latency bypass table
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).
- **RTX 5090** — DMUL contributes exactly +128 to the `fp64` NCU counter and nothing to the
  other leaves, i.e. it executes on the shared FP64 domain
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **RTX 5090** — that domain is 7 usable redirect/admission credits per subcore, at most 4
  consecutive fast admissions from one warp, drained by one FP64 server per SM at about 18--19
  clocks/op; correct execution waits the producer's write scoreboard
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **H100 (GH100, sm_90)** — on the Hopper part DADD/DMUL/DFMA form one producer class: fine
  gap 4 / coarse 7 to int, fma and fp64 consumers, with identical lo and hi halves
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § fma64lite (DADD/DMUL/DFMA/CLMAD)).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump) and the
  `.reuse` hint.  The gap rows above come from
  [`probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) in its `--isolated`
  mode, one producer per fresh context — not from a DMUL-specific functional test.

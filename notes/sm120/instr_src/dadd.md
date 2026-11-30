## Semantics

**FP64 add:** `Rd = (±|Ra|) + (±|Rc|)`, both addends 64-bit register pairs (`Ra:Ra+1`,
`Rc:Rc+1`, even-aligned, ≠R254).  Each source takes the negate `-` and absolute `||`
modifiers — [72]/[73] on `Ra`, [75]/[74] on `Rc` — and `.rnd` at [79:78] selects RN
(hidden) / RM / RP / RZ.  There is no FTZ modifier: FP64 keeps denormals
([`sm90/instr/dadd.md`](../../sm90/instr/dadd.md) § Semantics (verified)).

The dumped sm_120 encoding has **3 CLASS**: register (`RRR` 0x229), uniform-register B
(`RRU` 0x1e29) and the FP64 immediate (`RRsI` 0x429), which encodes only the high 32 bits of
the double at [63:32] with the low 32 bits implied 0.  The sm_90 `RRC`/`RRCx` const-bank
forms have no sm120 CLASS, and the sm120 dump retypes the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` with `VIRTUAL_QUEUE = $VQ_FP64` (this note's *Properties*
table), where the sm_90 note still records `INST_TYPE_COUPLED_EMULATABLE` /
`$VQ_REDIRECTABLE`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DADD is not a fixed-latency leaf: it takes the redirectable
  admission path into one SM-shared FP64 backend and its result must be protected by a
  scoreboard.  In the isolated sweep (one producer per fresh context, both result halves
  poisoned, no scoreboard wait) the fine stall-1 NOP stream is fresh at nominal gap **16**,
  while the coarse few-NOP layout stays stale through 40 and is permanently fresh from 48
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — the redirect path exposes **7 usable admission credits per subcore**, at most
  4 consecutive fast admissions from one warp, and a drain of about 18 clocks/op (19 for the
  active DADD control).  A predicated-off DADD burst gives `T(N)` = 5 6 7 8 9 14 15 25 43 61
  for N = 0…9; eight warps on one subcore give seven 6-clock spans and one 11-clock span
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090** — the backend is one per SM: DADD/DFMA measure about 1 inst/16 clocks per SM,
  fed by all four subcores
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090** — DADD adds exactly +128 to the `fp64` NCU counter and to no other leaf, so it
  shares the exposed FP64 execution domain with CLMAD, DFMA, DMUL and DSETP
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **H100 (GH100, sm_90)** — the Hopper part has a private 16-lane FP64 pipe at 2.01 cyc/inst
  whose results reach int/fma/fp64 consumers at fine gap 4 / coarse 7, with identical lo and
  hi halves ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § fma64lite (DADD/DMUL/DFMA/CLMAD)).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump) and the
  `.reuse` interaction.  The 16/48 values are favourable issue layouts after an empty
  redirect path, not an architectural latency — correct code waits the write scoreboard
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).

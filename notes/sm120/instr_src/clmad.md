## Semantics

**Carry-less (GF(2)[x]) multiply-add:** multiply is XOR-of-shifts and "add" is XOR, the GPU
analogue of x86 `PCLMULQDQ` (CRC, AES-GCM/GHASH, GF(2ᵏ) crypto).  For unsigned 64-bit operands

```
tmp[127:0] = a ⊗ b            # 64x64 -> 128, no carries
d          = tmp[63:0] ⊕ c    # .LO
           = tmp[127:64] ⊕ c  # .HI
```

`.hilo` is bit [77] (`LO = 0`, `HI = 1`), and all four operands are 64-bit register pairs
(`IDEST/ISRC_A/B/C_SIZE = 64`, even-aligned, ≠R254)
([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Semantics (PTX `clmad.mode.u64 d, a, b, c`)).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x22c, `RUR` 0x1c2c (uniform `URb`) and
`RRU` 0x1e2c (uniform `URc`); the four const-bank shapes of the sm_90 table are gone.  sm_120
also spells out `MASK_INSTR_PREDICATE = (1)` and retypes the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` / `$VQ_FP64` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the GF(2)[x] model is silicon-verified: 3⊗3 = 5 (not 9, which
  separates it from an integer multiply), FFFF..FF ⊗ FFFF..FF = 5555..55, low/high halves of
  random 64-bit pairs, and `{Rc,Rc+1}` XOR accumulation all match
  `clmad.lo/hi.u64`; the hilo bit sits at instruction bit [77]
  ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — CLMAD is variable-latency despite its fixed-pipe family: the assembled test
  needs a write scoreboard (`wr`) with the consumers `req`-ing it — the first attempt with a
  plain stall read garbage.  The working schedule was load `wr=SB1`, CLMAD `wr=SB2`, result
  `STG req={1,2}` ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — `.LO` is not a hidden default: the instruction must be written with an
  explicit `.LO`/`.HI` ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — CLMAD.LO shares the redirectable path with DADD/DMUL/DFMA: a nominal gap of
  **20** in the fine stall-1 NOP stream, but a *non-monotonic phase window* in the coarse
  layout — fresh at one shorter layout and stale again at a longer nominal gap — permanently
  fresh only from 56 in the tested sweep
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — CLMAD adds exactly +128 to the `fp64` NCU counter, i.e. it shares the exposed
  FP64 execution domain although its arithmetic is integer carry-less multiply
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **Not measured**: the const-bank forms (no ptxas or assembler vector exists for them) and
  whether a `.LO`+`.HI` pair is ever fused
  ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Open questions).

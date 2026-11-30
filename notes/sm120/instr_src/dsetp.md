## Semantics

**FP64 compare-set-predicate:** `Pu, Pv = Ra <test> Rc`, combined with the accumulator `Pp`
through `.bop` — the FP64 member of the FSETP (F32) / HSET2 (F16) family.  There is no GPR
result: `IDEST_SIZE = 0` (this note's *Properties* table).

- `.test` is the 4-bit `DSETP_FCMP` enum at [79:76]: `MIN`, `LT`, `EQ`, `LE`, `GT`, `NE`,
  `GE`, `NUM`, `NAN`, `LTU`, `EQU`, `LEU`, `GTU`, `NEU`, `GEU`, `MAX` (0…15).
- `.bop` at [75:74]: `AND` (default), `OR`, `XOR`; value 3 is invalid.
- `Pu` at [83:81], `Pv` at [86:84], `Pp` at [89:87] with negation at [90]; `Pp = PT` starts a
  chain.  `Ra` takes `-`/`||` ([72]/[73]), `Rc` takes `-`/`||` ([63]/[62])
  ([`sm90/instr/dsetp.md`](../../sm90/instr/dsetp.md) § Modifiers).

The dumped sm_120 encoding has **6 CLASS**: the 5-field form `RRR` 0x22a / `RRsI` 0x42a /
`RRU` 0x1e2a, plus three `dsetp_simple` ALT classes over the same opcodes that write `Pu` only
and carry no `Pv`/`Pp` (`/test :Pu [-] [||] :Ra [-] [||] :Rc`).  The sm_90 `RRC`/`RRCx`
const-bank forms are absent.  The instruction is retyped `INST_TYPE_DECOUPLED_RD_WR_SCBD` /
`$VQ_FP64` on sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DSETP is named as a member of the redirectable FP64 admission
  path (`DADD/DMUL/DFMA/DSETP/CLMAD`, one SM-shared backend, result protected by a scoreboard),
  and it increments the `fp64` NCU counter by exactly +128 on its own
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Conclusion,
  [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **RTX 5090** — there is **no DSETP-specific timing row**: the isolated redirect table probes
  only DADD, DMUL, DFMA and CLMAD.LO, so no fresh/stale gap boundary is recorded for DSETP
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — no DSETP predicate-visibility measurement either.  The only sm_120 predicate
  numbers describe the *ALU-Heavy integer* producers (`IADD3.Pu`/`PSETP`/`PLOP3`/`HSETP2`):
  gap 2 into a `P2R` read, 3 fine / 4 coarse into an ALU-Lite selector, 7 fine / 12 coarse into
  an instruction guard or CBU branch
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).  They must not be
  read across to DSETP.
- **Not measured** on any host: the 16 compare modes' flag polarity (`MIN`/`MAX` are marked
  "always false?"/"always true?" in the sm_90 note) and the `dsetp_simple` ALT classes, which
  appear only in the sm_120 dump ([`sm90/instr/dsetp.md`](../../sm90/instr/dsetp.md) § DSETP_FCMP (test) — 4-bit).

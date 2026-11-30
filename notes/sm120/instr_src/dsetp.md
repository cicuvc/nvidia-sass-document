## Semantics

**FP64 compare-set-predicate:** `Pu, Pv = Ra <test> Rc`, combined with the accumulator `Pp`
through `.bop` — the FP64 member of the FSETP (F32) / HSET2 (F16) family.  There is no GPR
result: `IDEST_SIZE = 0` (this note's *Properties* table).

- `.test` is the 4-bit `DSETP_FCMP` enum at [79:76]: `MIN`, `LT`, `EQ`, `LE`, `GT`, `NE`,
  `GE`, `NUM`, `NAN`, `LTU`, `EQU`, `LEU`, `GTU`, `NEU`, `GEU`, `MAX` (0…15).
  - The 14 standard modes (`LT`–`GE`, `NUM`, `NAN`, `LTU`–`GEU`) match `FSETP` exactly:
    `Pu = cmp <bop> ([!]Pp)` and `Pv = (!cmp) <bop> ([!]Pp)` (ordered modes false on NaN,
    unordered modes true on NaN, `-0.0 == +0.0`).
  - **`MIN` (0) and `MAX` (15) are NOT constant `F`/`T` — they are IEEE-754 minNum/maxNum
    select helpers** (used to lower FP64 `fmin`/`fmax` with `SEL`): `Pu = 1` iff `Ra` should
    be selected (`MIN`: `Ra <= Rc` or `Rc` is NaN while `Ra` is not; `MAX`: `Ra > Rc` or `Rc`
    is NaN while `Ra` is not), and **`Pv = 1` iff both `Ra` and `Rc` are NaN** (otherwise `0`).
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

- **RTX 5090 (GB202, sm_120)** — all 16 `DSETP_FCMP` modes (`MIN`–`MAX`, including ordered vs
  unordered NaN handling, `-0.0 == +0.0`, and the `MIN`/`MAX` minNum/maxNum `Pu`/`Pv` semantics
  above), all 3 `.bop` ops (`AND`/`OR`/`XOR`) × `PT`/`!PT`, and `dsetp_simple` are
  silicon-verified ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — DSETP is named as a member of the redirectable FP64 admission
  path (`DADD/DMUL/DFMA/DSETP/CLMAD`, one SM-shared backend, result protected by a scoreboard),
  and it increments the `fp64` NCU counter by exactly +128 on its own
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Conclusion,
  [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **Not measured on the sm_120 part** — DSETP-specific redirect timing or predicate-visibility
  distance (the isolated redirect table probes only `DADD`/`DMUL`/`DFMA`/`CLMAD.LO`).

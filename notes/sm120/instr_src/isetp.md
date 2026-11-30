## Semantics

**Integer compare written to predicates.**  The `simple` alternate is `Pu = (Ra icmp Rb)`; the
full form adds a boolean op and a second output: `Pu = (Ra icmp Rb) bop Pp` and
`Pv = (~(Ra icmp Rb)) bop Pp` — the second output applies the operation to the **complement**
of the comparison, not to the raw comparison and not to `Pu`.

Fields (sm_120 names are placeholders): `icmp` in `dstfmt` [78:76] (`F`=0, `LT`=1, `EQ`=2,
`LE`=3, `GT`=4, `NE`=5, `GE`=6, `T`=7 — complement pairs are `7 - x`), the boolean op in
`iswzA` [75:74] (`AND`=0, `OR`=1, `XOR`=2), `fmt` [80]+[73], `/ex` in `e` [72], `Pu` [83:81],
`Pv` in `cop` [86:84], `Pp` [89:87] + `Pp@not` in `memdesc` [90]; the `EX` classes add `Pr`
[70:68] + `Pr@not` in `bval` [71].  There is no GPR destination (`IDEST_SIZE` = 0).

The dumped sm120 form has 24 CLASS: `{isetp, isetp_64} × {RRR, RsIR, RUR} × {full, simple} ×
{noEX, EX}`.  sm_120 adds **64-bit source pairs** (`isetp_64_*`, `MISALIGNED_REG_ERROR` on
`Ra`/`Rb`) and drops the sm_90 const-bank `0xa0c` (RCR) / `0x1a0c` (RCxR) shapes; the shared
opcodes `0x20c`/`0x80c`/`0x1c0c` (register/immediate/uniform) are also the sm_90 ones
([`sm90/instr/isetp.md`](../../sm90/instr/isetp.md), *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all eight `icmp` types, signed vs unsigned (`-1 < 5` true,
  `0xFFFFFFFF < 5` false) and the two-output form run in silicon; `Pv = (~cmp) bop Pp` was
  confirmed across 18 (bop, pp, raw) combinations, so `{Pu,Pv}` is not `bop(raw, Pp)` twice
  ([`test_isetp.py`](../../../tests/asm_construct/test_isetp.py) header).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `ISETP` on **ALU Lite**, whereas
  `PSETP`/`P2R`/`R2P` are ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **RTX 5090** — predicate forwarding: 3 fine / 4 safe coarse to a selector or a `P2R` read,
  7 fine / 12 coarse to an instruction guard or CBU branch; only `Pu` was measured
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — a back-to-back `ISETP; P2R` burst returns the *previous* comparison unless the
  `P2R` carries stall 4 or more ([`test_isetp.py`](../../../tests/asm_construct/test_isetp.py)).
- **RTX 5090** — admission: `ISETP` is in the five-credit ALU-Lite group, not the ~3-credit
  register `IADD`/`MOV`/`SEL` class, and substituting it for `IADD` makes every mixed pair
  follow the shallow five-credit curve
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: the `isetp_64_*` forms, the `EX` third-predicate slot, and the sustained
  guard chain for an `ISETP` producer (the 5-vs-12 split was measured with `PLOP3`).

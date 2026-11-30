## Semantics

**FP32 compare written to two predicates:** `Pu = (Ra FCMP Rb) BOP Pp` and
`Pv = (¬(Ra FCMP Rb)) BOP Pp` — the Bop is applied to the comparison and to its negation, so
the pair is complementary only for AND.  `FCMP` is the 16-value enum in `fcomp` [79:76],
`BOP` is `bop` [75:74] with input predicate `[!]Pp`; `Pu` sits at [83:81] and `Pv` at [86:84].
Sources accept `-`/`||` and `ftz` [80].  There is no register destination
(`IDEST_SIZE = 0`), so [23:16] is unused.

The dumped sm120 form has 6 CLASS: `fsetp__RRR_RRR` 0x20b, `fsetp__RIR_RIR` 0x80b,
`fsetp__RUR_RUR` 0x1c0b plus three `fsetp_simple_*` alternates over the same opcodes, which
drop the Bop and the `Pp` input.  Unlike FSET there is no `.BF` prefix.  The sm_90 const-bank
classes (`RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 16 FCMP types across operand pairs OK: the six ordered
  ops (LT..GE) are FALSE when either operand is NaN, the six `*U` ops TRUE on NaN, `NUM` =
  ordered, `NAN` = unordered, `F`/`T` constant; `.FTZ` flushes denormal inputs
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Verified (SM120 bit-level
  verification, 2026-08)).
- **RTX 5090** — correction: `Pv = (¬cmp) BOP Pp`, not `¬Pu`.  The two outputs apply the Bop
  to the comparison and its negation, so `FSETP.LT.OR P0, P1, 1, 2, PT` gives P0=1, P1=1;
  `tests/asm_construct/test_fmnmx_fset.py` covers AND/OR/XOR with both input-predicate values
  plus a real `P2` source.
- **RTX 5090 (pipe level)** — FSETP is one of the five-credit ALU-Lite forms rather than the
  ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths), and it has
  no GPR result to forward.
- **RTX 5090** — predicate forwarding: 3 fine / 4 safe to a selector operand or `P2R`, 7 fine
  / 12 coarse to an instruction guard or CBU branch.  Only the primary `Pu` destination was
  measured; the complementary `Pv` output is expected to share the same production event but
  still needs a separate alias/output-port check
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **Not measured**: the `_simple` alternates, and an explicit `Pv` alias/output-port check
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — `_simple` single-predicate form (`FSETP.LT P1, R8, R9`) verified ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

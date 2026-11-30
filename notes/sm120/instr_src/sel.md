## Semantics

**Predicate-driven register select:** `Rd = Pp ? Ra : Rb` — the SASS form of PTX `selp`.
`Pg` [14:12] / `Pg_not` [15] is the instruction guard; `Pp` [89:87] with `Pp@not` [90]
(dumped as `memdesc`) is the select condition, so a select can be both guarded and inverted
on its condition.  The second source is a register, a 32-bit immediate, or a uniform
register; `RZ` reads as 0.  Unlike `USEL` the destination is a GPR and the predicate is a
regular `Pp`, not a uniform one ([`sm90/instr/sel.md`](../../sm90/instr/sel.md)
§ Cross-comparison).

The dumped sm120 form has 6 CLASS and adds a **64-bit** select the sm_90 note does not carry:
`sel_64__RIR`, `sel_64__RRR` and `sel_64__RUR` take a `/size` modifier and require aligned
register pairs (`MISALIGNED_REG_ERROR` on `Rd`/`Ra`/`Rb`).  The 32-bit forms keep the sm_90
opcodes `0x207` (RRR), `0x807` (immediate) and `0x1c07` (uniform); the sm_90 const-bank
`0xa07`/`0x1a07` shapes are absent (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `SEL` on ALU Lite
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite).
- **RTX 5090** — ALU-Lite GPR producer at gap 2 on every tested edge — to an ALU-Lite `MOV`,
  to an ALU-Heavy `IADD3` and to an FMA-Lite `FADD` — i.e. `SEL` is in the fast class, unlike
  `MOV`/`IADD`/`IADD32I` on the ALU-Heavy edge
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `SEL` is also a measured predicate-consumer point: an arithmetic predicate
  reaches the selector at 3 fine / 4 safe coarse, from both ALU-Lite
  (`FSETP`/`ISETP`) and ALU-Heavy (`IADD3.Pu`/`PSETP`/`PLOP3`) producers
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results,
  [`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — admission: register `IADD`/`MOV`/`SEL` are the ~3-credit ALU-Lite subclass
  alone (curve `47,49,51,54,58,62,...`, settling at +4 clocks/N from N=4), while `IADD32I`,
  `ISETP` and the minmax/compare forms sit in the five-credit group
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: the `_64_` select forms — no test or probe exercises them, and the sm_90
  note only discusses the 32-bit shapes.
- **RTX 5090 (GB202, sm_120)** — `SEL.64` verified on both `PT` and `!PT` paths (`0x1122334455667788` / `0xaabbccddeeff0011`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

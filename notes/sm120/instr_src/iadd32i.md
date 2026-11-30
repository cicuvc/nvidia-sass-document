## Semantics

**Immediate-form two-input integer add:** `Rd = (±Ra) + Sb`, where `Sb` is a 32-bit signed
immediate occupying the `Ra_offset` field [63:32]; the carry of the sum leaves in `Pu` (`PT`
discards it).  `Ra` takes a `-` negate, and the `.X` CLASS replaces it with the ones-complement
`[~]` plus the `Pp`/`Pq` predicate carry chain
([`sm90/instr/iadd32i.md`](../../sm90/instr/iadd32i.md) § Variants).

There is no register, uniform or const-bank source at all: both CLASSes of the sm_120 dump are
immediate (`RsIR`, `RIR`) — the register form is `IADD` and the three-input form `IADD3`.  The
two operand shapes and the immediate-only surface are the same as in the sm_90 dump, so an
sm_90-based decoder transfers its operand model but not its opcode table (*sm_90 ↔ sm_120*
below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IADD32I` is dynamically **ALU Lite**: 128 instances of it
  increment `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`, while the three-input `IADD3`
  increments `aluheavy` ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § Measured catalog).
- **RTX 5090** — GPR bypass rows are identical to `IADD`'s: 2 to an ALU-Lite `MOV` and to an
  FMA-Lite `FADD` consumer, 3 fine / **4 safe coarse** to an ALU-Heavy `IADD3` consumer, with
  gap 1 reading the old destination ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — the same underscheduled `IADD32I -> IADD3` edge exposes the addend `Ra`
  (`0x3f7fffff`) rather than the old destination (`0x40000000`) or the sum (`0x3f800000`)
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — its `Pu` carry is indistinguishable from `FSETP`/`ISETP` and the `IADD` carry:
  3 fine / **4 coarse** to a selector operand or `P2R`, 7 fine / **12 coarse** to an effective
  guard or a CBU branch ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — admission splits it from the register add despite the same NCU leaf:
  `IADD32I` is in the 5-credit group, and `IADD32I + FMA Heavy` follows the shallow
  ≈5-credit curve instead of register `IADD`'s deep ≈12 boundary
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths, § Mixed-leaf
  matrix).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain of its own (that sweep
  used register `IADD`) and no `.X` carry-in measurement.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IADD32I` with `Pu` carry-out (`0xFFFFFF80 + 0x100 → 0x80, Pu = 1`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

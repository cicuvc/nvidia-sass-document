## Semantics

**Legacy two-input integer add:** `Rd = (±Ra) + (±Rb)` on 32-bit integers, with the carry of
the sum in the predicate output `Pu` (`PT`, the default, discards it — the `IADD3` convention).
Both sources take a `-` negate and negating them together is rejected
(`ILLEGAL_INSTR_ENCODING_ERROR`, reasons `nA-Rb` / `Ra-nB`,
[`sm90/instr/iadd.md`](../../sm90/instr/iadd.md) § Legal-encoding conditions); the `.X` CLASS
swaps the negates for ones-complement `[~]` inversions plus the `Pp`/`Pq` carry pair.

The sm_120 dump carries the immediate (`RsIR`), register (`RRR`) and uniform-register (`RUR`)
shapes, each plain and `.X`, plus a `[/size]` 64-bit set (`iadd_64_*`) with no sm_90
counterpart; the sm_90-only const-bank shapes (`RCR`, `RCxR`) are absent (*sm_90 ↔ sm_120*
below).  One source pair, one carry output: the third source and the second carry are `IADD3`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Lite** (the ALU subpipe of physical
  Shared FMA Heavy): 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`, while `IADD3` increments `aluheavy`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — bypass: an ALU-Lite `MOV` and an FMA-Lite `FADD` consumer see the sum at gap 2,
  an ALU-Heavy `IADD3` consumer at 3 fine / **4 safe coarse**, and gap 1 reads the old
  destination on every tested edge ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — at the underscheduled `IADD -> IADD3` points the consumer reproducibly sees the
  addend `Ra` (`0x3f7fffff`) instead of the old destination (`0x40000000`) or the sum
  (`0x3f800000`): a routing transient, not delayed RF commit
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `Pu` is timed independently of the sum: a selector operand or `P2R` sees it at
  3 fine / **4 coarse**, an instruction guard or a CBU branch only at 7 fine / **12 coarse**
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — sustained issue-to-use: gap 2/3 is *silently wrong* (dependent, independent and
  NOP streams cost the same, so there is no hardware interlock); the first sustained-correct gap
  is 4, ≈4.04 clocks ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md)
  § 普通 fixed scalar 结果).
- **RTX 5090** — admission: register `IADD` is in the `IADD`/`MOV`/`SEL` class with only about
  **3** effective outstanding operations alone (curve `47,49,51,54,58,62,…`), not the 5-credit
  class of `IADD32I`, `IMNMX` and `ISETP`
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: the `iadd_64_*` 64-bit shapes and the `.X` carry-in form.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IADD` with `Pu` carry-out (`0xFFFFFFFF + 1 → 0, Pu = 1`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

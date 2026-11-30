## Semantics

**Scaled add (address arithmetic):** `Rd = (Ra << scaleU5) + Rb` — only the `Ra` term is
scaled, by the 5-bit `scaleU5` field at [79:75]; both sources take a `-` negate.  The dump's
SIDL names are the `LEA_Rb_Rc` / `LEA_Imm_Rc` / `LEA_URb_Rc` family, i.e. the
`base + (index << shift)` form.  The third operand slot is the predicate `Pu`; the sm_120
probes always pass `PT` there, and no measurement of its carry semantics exists.

The sm_120 dump keeps 3 CLASS — immediate (`RIR`), register (`RRR`) and uniform-register
(`RUR`) — and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); it is 32-bit only and has no
`.X` carry-chain variant, and `scaleU5` is an explicit operand in every form (*sm_90 ↔ sm_120*
below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Heavy**: 128 instances of `ISCADD`
  increment `smsp__inst_executed_pipe_aluheavy`, the same leaf as `IADD3`, `LEA` and the packed
  conversions ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured
  catalog).
- **RTX 5090** — every tested ALU-Heavy GPR producer reaches an `IADD3` consumer at **gap 2**,
  and `ISCADD` is in the normal crossing class for the other leaves: 3 fine / **4 safe coarse**
  to an ALU-Lite consumer and 3 fine / **4 safe coarse** to an FMA-Lite `FADD`
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the same probe case corroborates the arithmetic: `ISCADD R40, PT, R24, R27,
  0x2` with `R24 = 0` passes `R27`'s `0x3f800000` through unscaled, and the `ISCADD32I` twin
  (`R24 = 0x0fe00000`, `Sb = 0x1`, scale `0x2`) is only "fresh" when the result is
  `0x3F800001`, i.e. `(Ra << scale) + Sb`
  ([`../../../tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **RTX 5090** — admission: `IADD3`, `LOP3` and `SHF` mutually expose the ≈2-clock simple-INT
  domain; `ISCADD` is not named as a member of that low-RF class, so its own floor is unmeasured
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Refined family sharing).
- **Not measured on the sm_120 part**: there is no sustained issue-to-use chain for `ISCADD`
  (the sweep covered `IADD`, `IADD3`, `FADD`, `FFMA`, `IMAD`, `HADD2`), and the zh note lists
  "ALU Heavy result sub-classes beyond `IADD3`" as still to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `(Ra << N) + Rb` with `Pu` carrying low-32 addition overflow only ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

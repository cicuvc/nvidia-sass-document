## Semantics

**Uniform-datapath half-precision add:** `@UPg UFHADD.<F16|BF16>.<rnd>.<sat> URd,
URa.H0|H1, URc` is the F16/BF16 sibling of `UFADD`'s two-source add, with a half select on
`URa`.  It shares `UFADD`'s opcode and differs in the two input-format attributes: [81] is
fixed to 1 and [82] carries `mode16` (`DSTFMT_F16_BF16`, F16=0/BF16=1).  `extract_a` [83] is
the `EXTRACT` field (H0=0, H1=1) and sits on `URa` only; `URc` has just absolute [74] /
negate [75], and the dump does not say which of its halves is consumed.  `rnd` [79:78] (field
name `stride`, `Round1` RN=0/RM/RP/RZ), `sat` [77] (field name `ntz`), and [80] is fixed 0, so
this class has no `.FTZ` spelling.  The format-field names (`memdesc`, `stride`, `ntz`,
`nottid0`) are the packed-half GPR family's, and `SIDL_NAME` is `SIDL_NAMES@UFADD_URc` — the
encoder files it under the FP32 add's SIDL entry.

One CLASS, `IDEST_SIZE` 32: the destination is a full uniform register even though both inputs
are half-format.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only
([`index.md`](../index.md) § Blackwell-only instructions — the sm_90 uniform ALU has no FP
half).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`, in the sweep's "floating point" row with `UFADD`,
  `UFFMA`, `UFMUL`, `UFMNMX`, `UFSEL` and `UFSET`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the same note's body-size scan names the "packed-half" streams separately —
  "representative integer, multiply-high, packed-half, conversion and predicate streams obey
  `T(N) = N + 5`" — and `UFHADD`/`UFHFMA` are the only half forms in that sweep.  The GPR
  packed-half family is a different story: `HFMA2`/`HADD2` measure about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes), which is not inherited by the uniform form.
- **RTX 5090** — the probe spelling is `UFHADD.F16 URd, UR8, UR9`: the `.F16` default, one URF
  row, and no `H0`/`H1` suffix, so the half-select field runs only at its default
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part** — the arithmetic: no rounding, `.SAT`, `BF16` or
  half-select result of `UFHADD` is checked anywhere, and the probe never reads a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` (`H0`/`H1` extract of `URa`) + `F32` `URc` → `F32` `URd`, plus `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

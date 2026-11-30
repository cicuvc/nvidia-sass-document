## Semantics

**Source-less 32-bit immediate move:** `Rd = imm32`.  The single CLASS is the ALT `mov32i_` (`0x802`), shaped
identically on the sm_90 and sm_120 dumps: a 32-bit `Sb` at [63:32], **no source register at all** (`ISRC_A`/
`ISRC_C` are non-existent operands), the `PixMaskU04` write mask at [75:72] defaulting to 15, and `ftz` [80] /
`spin` [88] pinned to 0.  With no operand read there is no source-side RAW edge; the only dependency it exposes is
the distributed guard, which is why its guard timing differs from every other ALU-Lite op (below).  The dump's
`MIN_WAIT_NEEDED` is 0.

`ptxas` uses it for every 32-bit constant materialisation; the 64-bit pair move is a different mnemonic on this
part (the `mov_imm64_` CLASS under `MOV`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA Heavy, in the
  same `int_pipe` group as `MOV`, `MOV64IUR`, `FMNMX` and `SEL`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — admission: `MOV32I` is in the **5**-credit homogeneous class with `IADD32I`, `MOV64IUR`, `FMNMX`,
  `FSEL`, `FSET`, `FSETP`, `IMNMX`, `ISETP`, `VIMNMX` and `VIADD` (shallow curve `47,48,49,50,51,52,54,56,…`,
  transition after N=5), not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — its guard is the slow case: after a `PLOP3` recurrence `@P0 MOV32I` first executes correctly at
  nominal gap **12**, while `@P0 IADD`/`IADD3`/`FADD`/`HADD2` need only 5; the 12 was re-measured with an
  independent accumulator plus 12 idle cycles, so it is not a marker-forwarding artefact
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate 持续 issue-to-use).  The
  ALU-Lite sweep agrees for `FSETP`/`ISETP`/`IADD`-`Pu` producers: 7 fine / **12 coarse** for the guard, against 3
  fine / 4 coarse for a selector operand or a `P2R` predicate read
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — the control word is pinned down: `MOV32I R5, 0xcafebabe` with `trans7` and `wmsk=0xf` encodes hi64
  `0x000fee0000000f00`, from `lo = (imm << 32) | (Rd << 16) | (7 << 12) | 0x802` and
  `hi = (usched << 41) | (7 << 49) | (7 << 46) | (0xF << 8)`
  ([`encoding-addressing.md`](../encoding-addressing.md) § 2. Control word / stall count encoding, § 7. Minimal
  hand-built cubin).
- **Not measured on the sm_120 part**: MOV32I has no row of its own in the ALU-Lite producer bypass matrix (that
  table covers `FMNMX`/`FSEL`/`FSET`/`IMNMX`/`SEL`/`MOV`/`IADD`/`IADD32I`) and no sustained issue-to-use stream, so
  its GPR result latency to a particular consumer leaf is unmeasured.

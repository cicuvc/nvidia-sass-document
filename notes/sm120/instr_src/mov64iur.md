## Semantics

**64-bit move into a GPR pair:** `Rd:Rd+1 = Sb` (immediate CLASS `0x554`; `Sb` is the 64 bits at [87:24] and
`spin` [88] is pinned 0) or `Rd:Rd+1 = URb:URb+1` (uniform CLASS `0x1f54`).  Both have `IDEST_SIZE = 64`
and `ISRC_B_SIZE = 64`; the dump flags a misaligned `Rd` (`MISALIGNED_REG_ERROR`), i.e. the destination must
be an aligned 64-bit pair, and an out-of-range `URb` for the uniform form, whose label is
`ILABEL_URb_SIZE = 64`.  It is `INST_TYPE_COUPLED_MATH` on `int_pipe` with `src_rel_sb` and `dst_wr_sb`
pinned `*7` and `MIN_WAIT_NEEDED = 0` — a fixed-latency, unscored move, the 64-bit sibling of `MOV32I`.
The same two CLASSes with the same opcodes and the same property table are in the sm_107 dump
([`sm107/instr/mov64iur.md`](../../sm107/instr/mov64iur.md) § Variants, § Properties).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the executing leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA
  Heavy, listed with `MOV`, `MOV32I`, `FMNMX`, `SEL`, … : the `int_pipe` family label is the spec family, not
  the physical leaf ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite).
- **RTX 5090** — admission: `MOV64IUR` is in the **5**-credit homogeneous ALU-Lite class with `IADD32I`,
  `MOV32I`, `FMNMX`, `FSEL`, `FSET`, `FSETP`, `IMNMX`, `ISETP`, `VIMNMX` and `VIADD` — shallow curve
  `47,48,49,50,51,52,54,56,…`, transition after N=5 — not the ~3-credit register `IADD`/`MOV`/`SEL` class;
  the probe drives it as `@P6 MOV64IUR {RZ,RZ}, 0x12345678`
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths,
  [`probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py)).
- **Not measured on the sm_120 part** — there is no `MOV64IUR` row in the ALU-Lite producer bypass matrix and
  no sustained issue-to-use stream for it; the nearest measured ALU-Lite transport edge is plain `MOV`:
  gap 2 to a `MOV` or `FADD` consumer, 3 fine / **4 safe coarse** to `IADD3`
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).

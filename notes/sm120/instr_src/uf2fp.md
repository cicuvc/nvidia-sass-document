## Semantics

**Uniform-datapath packed float→float conversion:** converts a uniform float to another float
format and, in the merge modes, folds the result into an existing destination word instead of
overwriting it whole.  The 22 dumped CLASSes are the unsuffixed base plus four format families
(`8b_upconvert`, `f32_to_8b_downconvert`, `f16_to_8b_downconvert`, `tf32`), `merge_c` and the
`default_dst_src`/`tf32_default_src` alternates, in `_URURUR`, `_URURI` and `_URIUR` shapes (one
to three uniform sources, one of which may be a 32-bit immediate).

Format and mode fields: `dstfmt` [77:75] (`DSTFMT_uf2fp`, default F16 per the ALT classes),
`srcfmt` [85:84] (`Float32`, default F32), `merge` [90:89]+[78] (3 bits), `rndMode` [81:79]
(`RNDMODE_RN_RZ`, default RN; the 8-bit families carry `RNONLY`), `extract` [72] (HSEL, default
`H0`), plus `relu` [74] and `satfinite`.  `IDEST_SIZE` 32, sources 32-bit, `udp_pipe`.

The probe's working spelling is `UF2FP.F16.F32.PACK_AB URd, UR8, UR9` — two uniform sources into
one destination — so at least one `PACK_AB` shape is the two-source packing form.  The mnemonic is
*not* Blackwell-only: it also has a hand-written sm_90-side note describing `PACK_ABONLY` /
`MERGE_CONLY` that records "**Probe:** not recorded in this note" at tier confidence low
([`../../sm90/instr/uf2fp.md`](../../sm90/instr/uf2fp.md) § Semantics), so it supplies vocabulary,
not evidence ([`../index.md`](../index.md) covers the other seven members of this family).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2FP` is in the conversion row of the 46-form sweep: 256
  independent operations in exactly 261 clocks, one per clock after a five-clock timing boundary,
  and "all tested conversion forms" retain that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the timed body is two sources in the UR8--UR11 row with a dead destination; the
  read side spends one 128-bit row per clock per subcore, so cross-row sources (not the merge
  logic) are the throughput cost (same note § Uniform RF is organized as 20 rows of four 32-bit
  words).
- **Not measured on the sm_120 part** — no conversion or merge result of `UF2FP` has been checked
  on silicon: rounding, `RELU`, `SATFINITE`, `EXTRACT` lane selection, the merge classes'
  partial-write semantics and the 8-bit/tf32 formats are all unverified, and the probe never reads
  a result ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).

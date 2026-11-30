## Semantics

**Uniform-datapath float round-to-integral:** `URd = round(URb, rnd)` with the result kept in the
source's own floating-point format. The 12 CLASSes are {F32, F16, BF16} × {register `URb`,
immediate} × {base, `_swap` ALT}. `rnd` [79:78] is `Round3` — ROUND (default), FLOOR, CEIL,
TRUNC; `ftz` [80] is noftz/FTZ; `fmt` [86:84]+[77:75] is `F32ONLY` in the f32 classes and
optional in the f16/bf16 ones. The register classes carry `[-]` and `[||]` on the source plus
`hsel` (H0/H1) for the 16-bit formats; the `_I` classes take the source as an immediate, a
16-bit `F16Imm` in [47:32] for f16 and a 32-bit `Sb` otherwise. `IDEST_SIZE` 32, `ISRC_B_SIZE`
16 or 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `FRND` has the same
`dstfmt.srcfmt`/`stride`/`ftz` layout and the same `[-]`/`[||]`/`swap` vocabulary, reads `swap`
as byte-endianness reversal, and leaves the mapping of the `Round3` codes to IEEE-754 modes as an
open item ([`../../sm90/instr/frnd.md`](../../sm90/instr/frnd.md) § Modifiers, § Open questions);
the dump supplies the four names above, not their arithmetic.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary, with "all tested conversion forms" keeping that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFRND.F32.TRUNC URd, UR8`, source in the single row
  UR8--UR11, so the figure is admission rather than rounding latency; the timed body stays at or
  below 256 instructions, which that note requires to keep clear of the common front-end/fetch
  increment (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the RTX 5090 part** — no rounded value of `UFRND` is read back: the ROUND vs
  FLOOR vs CEIL vs TRUNC results, `.FTZ`, the f16/bf16 formats, `hsel` and the `_swap` ALT
  classes are unverified for this mnemonic
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).

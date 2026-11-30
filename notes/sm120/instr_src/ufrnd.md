## Semantics

**Uniform-datapath float round-to-integral:** `URd = round(URb, rnd)` with the result kept in the
source's own floating-point format. The 12 CLASSes are {F32, F16, BF16} × {register `URb`,
immediate} × {base, `_swap` ALT}. `rnd` [79:78] is `Round3`, matching IEEE-754 rounding modes
1-to-1:

- `ROUND` (`0`): round-to-nearest-even (RN)
- `FLOOR` (`1`): round toward `-∞` (RM)
- `CEIL` (`2`): round toward `+∞` (RP)
- `TRUNC` (`3`): round toward `0` (RZ)

`ftz` [80] is noftz/FTZ; `fmt` [86:84]+[77:75] is `F32ONLY` in the f32 classes and optional in
the f16/bf16 ones. The register classes carry `[-]` and `[||]` on the source plus `hsel` (`H0`/`H1`)
for the 16-bit formats (result written to low 16 bits of `URd`, upper 16 bits zeroed); the `_I`
classes take the source as an immediate, a 16-bit `F16Imm` in [47:32] for f16 and a 32-bit `Sb`
otherwise. `IDEST_SIZE` 32, `ISRC_B_SIZE` 16 or 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions); matches scalar
[`../../sm90/instr/frnd.md`](../../sm90/instr/frnd.md).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary, with "all tested conversion forms" keeping that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202, sm_120)** — all four `Round3` modes (`ROUND` = RN-even, `FLOOR` = RM,
  `CEIL` = RP, `TRUNC` = RZ) are silicon-verified on `UFRND.F32` across negative/positive
  halfway and fractional inputs (`±2.7`, `±2.5`, `±1.5`, `±0.5`, `±0.1`, preserving `-0.0`), and
  on `UFRND.F16.H1` / `UFRND.BF16.H1` (`-2.5 → -2.0 / -3.0`)
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).

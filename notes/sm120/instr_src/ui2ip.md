## Semantics

**Uniform-datapath packed integer→integer conversion:** converts **two** signed 32-bit uniform
inputs — `URa` [31:24] and `URb` [39:32] (or a 32-bit signed immediate `Sb` in [63:32]) — to
two narrow `W`-bit integer elements `a'`, `b'` (`W` ∈ {16, 8, 4, 2}), packs the `2W`-bit pair
into the **low** `2W` bits of `URd` (`URa` in the upper slot `[2W-1:W]`, `URb`/`Sb` in the
lower slot `[W-1:0]`), and fills the **upper** `32 - 2W` bits of `URd` from the accumulator
register `URc` [71:64]:

- `U16` / `S16` (`W = 16`): `URd = (a' << 16) | b'`. `URc` is ignored and `.H0` / `.H1`
  produce identical results.
- `U8` / `S8` (`W = 8`):
  - `.H0` (`memType[0] = 0`): `URd = ((URc & 0xFFFF) << 16) | (a' << 8) | b'` (shift-left and
    append into the low half).
  - `.H1` (`memType[0] = 1`): `URd = (URc & 0xFFFF0000) | (a' << 8) | b'` (preserve upper half
    of `URc`, replace low half).
- `U4` / `S4` (`W = 4`, `.24`): `URd = ((URc & 0x00FFFFFF) << 8) | (a' << 4) | b'` (keeps the
  low 24 bits of `URc`, shifted left by 8).
- `U2` / `S2` (`W = 2`, `.28`): `URd = ((URc & 0x0FFFFFFF) << 4) | (a' << 2) | b'` (keeps the
  low 28 bits of `URc`, shifted left by 4).

Chaining `2×` `.H0`, `4×` `.24`, or `8×` `.28` with `URc = URd` (starting from `URZ`) packs
4 bytes, 8 nibbles, or 16 two-bit values into one 32-bit uniform register, pushing two elements
per instruction into the LSBs.

Per-element conversion of signed 32-bit `x` is controlled by `dstfmt` [78:76] (`U8`=0, `S8`=1,
`U16`=2, `S16`=3, `U2`=4, `S2`=5, `U4`=6, `S4`=7) and `satrelu` (slot `iswzA`, [75:74]):

- `nosatrelu` (0): pure bit truncation `x & ((1 << W) - 1)` (identical for signed and unsigned).
- `SAT` (1): saturates signed `S{W}` to `[-2^(W-1), 2^(W-1) - 1]` and unsigned `U{W}` to
  `[0, 2^W - 1]` (clamping negative `S32` inputs to `0`), then masks to `W` bits.
- `RELU` / `SATRELU` (2, signed `dstfmt` only): clamps `x` to `[0, 2^(W-1) - 1]` — performs
  **both** ReLU (`max(x, 0)`) and positive saturation.

Six CLASSes: the base 8/16-bit family plus `_24` (4-bit) and `_28` (2-bit), each in a
three-register (`0x124f`) and an immediate (`0x184f`) form. `IDEST_SIZE` 32, all sources
32-bit, `udp_pipe`. Blackwell-only: no sm_90 counterpart ([`../index.md`](../index.md) §
Blackwell-only instructions); compare scalar [`../../sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2IP.S8.S32 URd, UR8, UR9, UR10`, the three-source form
  with every source in the UR8--UR11 row; the same three sources in three distinct rows cost
  about 0.333 inst/clock, so a three-UR operand pitch is what makes packed conversion expensive,
  not the conversion body (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **RTX 5090 (GB202, sm_120)** — functional verification across all 6 CLASSes, all 8 `dstfmt`
  formats (`U8`/`S8`/`U16`/`S16`/`U4`/`S4`/`U2`/`S2`), all legal `satrelu` modes
  (`nosatrelu`/`SAT`/`RELU`/`SATRELU`), `.H0`/`.H1`/`.24`/`.28`, register (`URb`) and 32-bit
  immediate (`Sb`) forms, chained packing (`2× U8.H0`, `4× U4.24`), and predicated-off `@UP0`
  preservation matches the model above bit-for-bit
  ([`test_ui2ip.py`](../../../tests/asm_construct/test_ui2ip.py)).
- **RTX 5090 (GB202, sm_120)** — illegal-encoding checks: `satrelu = 2` (`RELU`) with any
  unsigned `dstfmt` (`U8`/`U16`/`U4`/`U2`) and `satrelu = 3` (`INVALID3`) trap with CUDA error
  715 (`CUDA_ERROR_ILLEGAL_INSTRUCTION`). Mismatched `extract_limited` (`memType` [73:72]) does
  **not** trap: `U8`/`S8` only inspects bit [72] (`2` aliases `H0`, `3` aliases `H1`), while
  `U4`/`S4`/`U2`/`S2` ignore `memType` [73:72] completely (`H0`/`H1` still perform `.24`/`.28`
  packing).

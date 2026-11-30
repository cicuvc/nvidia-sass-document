## Semantics

**Uniform-datapath FP32 compare written to two uniform predicates:** `@UPg
UFSETP.<fcomp>[.<bop>] UPu, UPv, URa, URb, [!]UPp`.  The layout is `UISETP`'s with the float
compare enum in place of the integer one: `fcomp` [79:76] is the 16-value enum
(`F LT EQ LE GT NE GE NUM NAN LTU EQU LEU GTU NEU GEU T`), `bop` [75:74] (field name `iswzA`)
is AND/OR/XOR with INVALID3 illegal, `ftz` is [80], the outputs are `UPu` [83:81] and the
second one `UPv` [86:84] (field name `cop`), and `UPp` [89:87]/[90] is the Bop input.  Both
register sources carry `-`/`||`.  There is no register destination — the class lists no
`IDEST_SIZE` — so [23:16] is unused.

Four CLASS: register/immediate × full/`_simple` (`_simple` drops `UPv` and the Bop), the
immediate replacing `URb` with `Sb` [63:32].  Unlike `UFSET` there is no BFONLY attribute, so
there is no `.BF` spelling.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only
([`index.md`](../index.md) § Blackwell-only instructions).

Matches GPR [`FSETP`](../../sm90/instr/fsetp.md) and [`UISETP`](../../sm90/instr/uisetp.md)
exactly: `UPu = cmp <bop> ([!]UPp)` and `UPv = (!cmp) <bop> ([!]UPp)` (not `!UPu`); ordered
modes (`LT`–`GE`, `NUM`) are false on any NaN, unordered modes (`NAN`, `LTU`–`GEU`, `T`) are
true on any NaN, and `-0.0 == +0.0`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`; it is listed in the sweep's "uniform predicate" row
  with `UISETP`, two-output `UPLOP3`, `UPSETP` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202, sm_120)** — all 16 `fcomp` modes (`F`–`T`, including ordered vs unordered
  NaN handling and `-0.0 == +0.0`), all 3 `bop` ops (`AND`/`OR`/`XOR`) × `UPT`/`!UPT` verifying
  `UPv = (!cmp) <bop> UPp`, `.FTZ` subnormal flushing, `_simple`, and the 32-bit float immediate
  (`Sb`) form are silicon-verified
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).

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

Neither the dump nor a probe fixes the two-output convention for `UFSETP`; the same
[83:81]/[86:84] pair reads `UPu = comp bop UPp`, `UPv = !comp bop UPp` for
[`UISETP`](../../sm90/instr/uisetp.md).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`; it is listed in the sweep's "uniform predicate" row
  with `UISETP`, two-output `UPLOP3`, `UPSETP` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSETP.EQ UP0, UR8, UR9`: both sources in one row and
  the predicate result never read back
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — the comparable measured semantics are the GPR `FSETP`'s: all 16 FCMP types
  behave (the `*U` ops true on NaN, `NUM`/`NAN` splitting ordered from unordered) and the
  second output is `(¬cmp) Bop Pp`, **not** `¬Pu`
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Verified (SM120 bit-level verification)).
- **Not measured on the sm_120 part** — any `UFSETP` result: the `fcomp`/`bop` matrix, NaN
  handling, both predicate outputs, and the `Sb`/`_simple` classes.

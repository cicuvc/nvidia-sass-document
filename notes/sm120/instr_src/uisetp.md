## Semantics

**Uniform integer set-predicate:** `@UPg UISETP.<icmp>[.<bop>] UPu, UPv, URa, URb, [!]UPp`
compares two uniform registers — or a uniform register against an `Sb` immediate — and writes
uniform predicates.  `icmp` [78:76] is the 8-value `ICmpAll` enum (`F LT EQ LE GT NE GE T`),
`bop` [75:74] is AND/OR/XOR with INVALID3 illegal, `fmt` is 2 bits split over [80] and [73] and
selects U32/S32, `UPu` is [83:81], `UPv` [86:84], and `UPp` [89:87]/[90] is the Bop input.
Two shapes: the `_simple` alternates drop the Bop and `UPv`, the full form writes
`UPu = comp bop UPp` and `UPv = !comp bop UPp`.  There is no register destination, so [23:16]
is unused.

16 CLASS: full/simple × register/immediate × plain/`_64`; the `_64` ones take aligned 64-bit
uniform pairs and add `MISALIGNED_REG_ERROR` for `URa`/`Sb`, while the `optional_upr`
alternates make `UPp` optional through `/ex`.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`.  Present
on sm_90 with the same operand shapes and opcodes
([`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Variant overview).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 8 `icmp` modes (F/LT/EQ/LE/GT/NE/GE/T) × 3 input sets, the
  full-form bop/UPp matrix (11 cases incl. `!UPp`) and immediate operands are silicon-verified by
  [`test_uisetp.py`](../../../tests/asm_construct/test_uisetp.py) — see
  [`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Semantics.
- **RTX 5090** — a UISETP-written uniform predicate is not reliably readable by the **first**
  udp consumer; one dummy udp read (a second UISETP using `UPp=UP0`, result discarded) settles
  it, exactly like LDCU-loaded uniform registers (same section).
- **RTX 5090** — only udp instructions with a `UniformPredicate` guard (e.g. `UMOV`) can consume
  uniform predicates; `@UP0 MOV32I` would encode a GPR predicate instead (same section).
- **RTX 5090** — one of the 46 coupled-UDP forms: 256 independent operations in exactly 261
  clocks, `T(N) = N + 5`, and it is one of the eight mnemonics in the mixed stream
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Still open on the sm_120 part** — the 64-bit (`.U64`/`.S64`) forms pass the direction tests
  (signed negatives, high-word differences) but some equal/low-word cases return unexpected
  results (e.g. `EQ(5,5)=0`, `LT(5,5)=1`); the source note files that as an open question, not
  as semantics ([`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — 64-bit `UISETP.LT.{S64,U64}` verified on signed/unsigned boundary pairs (`0x8000000000000000` vs `0x7fffffffffffffff`, equal high / differing low) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

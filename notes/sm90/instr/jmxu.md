# JMXU — Absolute register-indirect jump (uniform-GPR target)

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** low  
**Last verified:** unknown  
**Probe:** not recorded in this note  
**Open items:** 1 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: lives under notes/sm90/; no part named, so the default measurement site sm120 is assumed

## Conclusion

**Opcode mnemonic:** `JMXU` = `0b1100101011001` = **0x1959** | **Pipe:** `cbu_pipe` (Branch Unit) | **INSTRUCTION_TYPE:** `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`

The absolute-indirect uniform-register jump: target from a **uniform register pair plus immediate offset**. The uniform-register sibling of `JMX`.

## Semantics
`@Pg JMXU{.INC/.DEC} {Pp,} URa [, off]` jumps (for lanes where `Pg` holds) to a target formed from the 64-bit uniform register `URa` (`ISRC_A_SIZE = 64`, even-aligned pair) and the signed immediate `off = sImm*4`. Carries a `cond` modifier.

## Variant overview
| mnem | opcode `{b91,[11:0]}` | target register | cond field | alt |
|------|-----------------------|-----------------|------------|-----|
| `jmxu_` | 0x1959 | `URa` [29:24] (UGPR) | [33:32] `COND` | `jmxu_rel_` |

## Operands / fields (128-bit)
| bits | field | JMXU |
|------|-------|------|
| [91]∥[11:0] | opcode | 0x1959 |
| [14:12]/[15] | `Pg`/`Pg_not` | guard |
| [89:87]/[90] | `Pp`(`Pnz`)/`Pp_not` | divergence pred (≠PT → printed) |
| [86:85] | `depth` `DEPTH` | `.INC`/`.DEC` |
| [33:32] | `cond` `COND` | 0=none,1=`.U`,2=`.DIV`,3=`.CONV` |
| [29:24] | `URa` | UGPR (URZ=63) |
| [81:34]∥[23:16] | `sImm` | 56-bit signed, offset = `sImm*4` |

Offset rendering: `off = (sImm*4) & 0xffffffffff`, **omitted when `sImm==0`**; negatives print masked.

## Cross-comparison
| | BRA | JMP | BRXU | **JMXU** |
|--|-----|-----|------|----------|
| target | rel imm | abs imm/const | UGPR+off (rel) | **UGPR+off (abs)** |
| opcode | 0x947 | 0x94a/0xb4a | 0x1958 | **0x1959** |
| `RPC_WRITERS` | y | y | y | **y** |
| `CBU_OPS_WITH_REQ` | BRA y | JMP n | y | **y** |

## Latency
`cbu_pipe` = `BRU_OPS`. `RPC_WRITERS` → **9-cycle** RPC true-dependency (`sm_90_latencies.txt:411,414`) and `CBU_OPS_WITH_REQ`. `DECOUPLED_BRU`, `MIN_WAIT_NEEDED=1`.

## Evidence

## Verified encodings (decoder: `tools/decode_jmx.py`, shared core in `decode_brx.py`)
Not emitted by ptxas. Ground truth via **cubin-patching + nvdisasm**: self-test 7/7, randomized battery 100%.

| Lo64 | Hi64 | Disassembly |
|------|------|-------------|
| `0x0000000004000959` | `0x000fea000b800000` | `@P0 JMXU UR4` |
| `0x0000000204000959` | `0x000fea000b800000` | `@P0 JMXU.DIV UR4` |
| `0x0000000304000959` | `0x000fea000b800000` | `@P0 JMXU.CONV UR4` |

## Verified: JMXU is ABSOLUTE (`{URa,URa+1} + off`, RTX 5090, SM120)

Verified in `tests/asm_construct/test_jmx.py` and `tests/asm_construct/probe_brxu_jmxu.py` (6/6 checks pass on RTX 5090, GB202, sm_120):
- Target formula is **`{URa, URa+1} + off`** (absolute 64-bit VA, base from `ULEPC {URa, URa+1}`, `URa` even-aligned, `off = sImm * 4` in bytes).
- Verified positive `off` (`ULEPC + 0x30`), register+immediate sum (`(ULEPC + 0x20) + 0x20`), negative `off` (`(ULEPC + 0x60) + (-0x10)`), backward loop (3 iterations), divergent `@P0 JMXU` inside `BSSY`/`BSYNC`, and `JMXU.U`.
- Scheduling note: `UIADD3 → JMXU` requires >5 cycles (`stall=5` can read stale `URa`; 10 cycles passes).

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

## Open questions

None — runtime target formula, negative offsets, and divergence semantics are verified on RTX 5090 (`sm_120`).


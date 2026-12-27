# R2UR — Register → Uniform Register

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** medium  
**Last verified:** unknown  
**Probe:** verified on silicon  
**Open items:** 1 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: 'silicon-verified' attestation

## Conclusion

**Opcode mnemonic:** `R2UR` = `0b1011001010` = **0x2ca** | **Pipe:** `udp_pipe` (uniform datapath) | **INSTRUCTION_TYPE:** `INST_TYPE_COUPLED_MATH`, `VIRTUAL_QUEUE=None` | since sm_73 (crucible idx 164; sm_90 high-half variant `R2UR_H` idx 226)

Moves a per-lane general register `Ra` into a **uniform** register `URd` — the bridge from the
per-thread datapath to the uniform datapath. Unlike the fast decoupled uniform ops, R2UR is
**coupled** and slow (needs the warp to coordinate to produce a single uniform value).

## Semantics
- **`R2UR URd, Ra`** (noOR) — `URd = Ra` of the **first active lane** (lowest active laneid
  under the guard predicate). Verified on sm_120 silicon (RTX 5090):
  full warp → lane 0's value; `@P0` with lanes 8..31 active → lane 8's value (9); `@!P0`
  (lanes 0..7) → lane 0's value. A warp-uniform source yields the exact value.
- **`R2UR.OR Pu, URd, Ra`** uses the same first-active-lane selection.
  The `.OR` bit controls accumulation into the destination predicate. A separate
  `REDUX.OR` control probe over 1..32 returns 0x3F.

### Predicate update measured on GB202

Each participating lane compares its own `Ra` to the captured word.
With `different = (Ra != URd)`, the plain form writes `Pu = different`.
The `.OR` form writes `Pu = Pu || different`. Inactive lanes keep their predicate.
The same rule held with `.FILL` and `.BROADCAST` on GB202. SM90 lacks these two modifiers.

The original preset-one experiment used only `R2UR.OR`. A second one-warp probe set
P0 through P5 to one, used lane IDs as data and saved the low six bits via per-lane
`P2R`. The instructions were plain, OR, FILL, OR.FILL, BROADCAST and OR.BROADCAST,
in that order. Lane zero returned `0x2a` and the other 31 lanes returned `0x3f`.
With all bits initially clear, a uniform readback observes just the elected lane's zero.
A grouped input `(laneid & 8) ? 0xAA : 0x55` produces four runs of eight bits,
respectively zero, one, zero, one.

The nvcc `handles` kernel in [cuda_arrays.cu](../../../semu/tests/cuda_arrays.cu)
uses this pattern on SM90, SM100 and SM120. It compares the low handle word with
`R2UR`, accumulates high-word differences with `R2UR.OR`, issues the fetch for
matching lanes and loops over the others. Preserving earlier mismatches in the first
comparison prevents this loop from terminating. The hardware evidence above is SM120.

**Stall note**: R2UR has no write scoreboard (`dst_wr_sb` pinned 0x7) and is coupled, so any
consumer of its outputs must pad statically. Pu RAW latency measured by static-stall sweep
(divergent source, P0 pre-set 0, per-lane P2R readback):
- `WAIT1..3_END_GROUP` (usched 1..3, zero filler) → **stale** (reads the old P0 value, all 0);
- `WAIT4`/`WAIT5_END_GROUP` → correct with zero filler — Pu lands at ~4–5 static cycles;
- `usched=0` = `OFF_DECK_DRAIN` (warp stops issuing until the pipeline drains) → always
  correct, which is why an earlier "stall=0 always reads right" sweep was misleading;
- one dependent `IADD3` filler (~5+ cycles) after WAIT1..3 also suffices.
**The `yield` flavor (transn, usched 17..27 — the bracket's 5th field) does not change the
timing**: `trans1..3` are equally stale, `trans4..7` settle, at zero filler. It is only a
scheduling/convergence hint (0x10 bit in the 5-bit usched field; ptxas uses the trans forms at
block ends). `usched=16` (yield=0/stall=0) is a **gap** in `USCHED_INFO`/`TABLES_opex_*` — the
assembler rejects it with `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR`.
The URd result takes the full 13–15 cycle coupled latency (Latency section) — when consuming
both outputs, pad for URd. ptxas emits R2UR with the WAIT5 schedule (see verified encodings).
Sibling of the other GPR→uniform paths:
`REDUX` (full ADD/MIN/MAX/AND/OR/XOR reductions), `S2UR` (special reg → uniform), `UP2UR`
(predicate → uniform).

## Variant overview (sm_90: 2 CLASS; sm_120: 4 CLASS, same opcode 0x2ca)
| CLASS | `OR`[84] | nonconf[87:86] | form |
|-------|----------|----------------|------|
| `r2ur__noOR` | 0 | 0 | `R2UR [Pu,] URd, Ra` |
| `r2ur__OR`   | 1 | 0 | `R2UR.OR Pu, URd, Ra` (`ORONLY`="OR"=1) |
| `r2ur_nonconformity__noOR` (sm_120) | 0 | FILL/BROADCAST | `R2UR.FILL/BROADCAST [Pu,] URd, Ra` |
| `r2ur_nonconformity__OR` (sm_120) | 1 | FILL/BROADCAST | `R2UR.OR.FILL/BROADCAST Pu, URd, Ra` |

`R2UR_H` (idx 226, sm_90) — the high-32b half of a 64-bit register→uniform move; collapses into
this R2UR encoding (TODO maps it `-> R2UR`). sm_120 has **no separate `R2UR_H` mnemonic/class**;
ptxas emits two R2UR for a 64-bit uniform pair — verified on silicon (R2 → UR16 low word,
R3 → UR17 high word round-trips exactly).

## Fields (128-bit)
| bits | field | notes |
|------|-------|------|
| [91]∥[11:0] | `opcode` | 0x2ca |
| [14:12]/[15] | `Pg`/`Pg_not` | guard predicate (7=PT hidden) |
| [23:16] | `URd` | dest uniform reg — **sm_120: 8-bit**; sm_90: 6-bit at [21:16] |
| [31:24] | `Ra` | source GPR (≠R254) |
| [83:81] | `Pu` | dest predicate (default PT) |
| [84] | `OR` (sm_120: `clear`) | 0=move, 1=`.OR` (observed = same capture, not a reduce) |
| [87:86] | `nonconformity` | sm_120 only: 0 / FILL=1 / BROADCAST=2 |
| [112:110] | `dst_wr_sb` | pinned 0x7 |
| [124:122]∥[109:105] | `opex` | scheduling (+`.reuse` on Ra) |

`URd` ≤MAX_UREG-1; `Ra` ≠R254, ≤MAX_REG-1. IDEST/ISRC_A = 32.

## Latency (from sm_90_latencies.txt)
`udp_pipe`, but **coupled** and slow: `OP_R2UR_COUPLED = {R2UR}` has URd-producer latency
**13–15** cycles (`TABLE_*(UGPR)`), vs **1** cycle for `R2UR_S2UR = {REDUX, S2UR}`. The `Ra`
read connector is 1–2 cycles. It is carved out of `UDP_subset` (special-cased in the latency
model) precisely because of the cross-lane coupling cost. Part of `OP_R2UR = {R2UR, REDUX, S2UR}`.

## Evidence

## Verified encodings (sm_90, CUDA 13.1 — libcublasLt.so)
| Lo64 | Hi64 | Disassembly |
|------|------|-------------|
| `0x00000000040d02ca` | `0x008fe400000e0000` | `@P0 R2UR UR13, R4` |
| `0x00000000020c02ca` | `0x004fd600000e0000` | `@P0 R2UR UR12, R2` |
| `0x00000000000e72ca` | `0x002fda00000e0000` | `R2UR UR14, R0` |
| `0x00000000000772ca` | `0x002fda00000e0000` | `R2UR UR7, R0` |

Decoder: `tools/decode_r2ur.py` (real vectors + `.OR` round-trips pass).

### sm_120 encodings (assembler-verified, RTX 5090)
| Lo64 | Hi64 | Disassembly |
|------|------|-------------|
| `0x00000000021072ca` | `0x000fca00000e0000` | `R2UR UR16, R2` |
| `0x00000000021072ca` | `0x000fca0000100000` | `R2UR.OR P0, UR16, R2` |
| `0x00000000021072ca` | `0x000fca0000400000` | `R2UR.FILL P0, UR16, R2` |
| `0x00000000021072ca` | `0x000fca0000800000` | `R2UR.BROADCAST P0, UR16, R2` |
| `0x00000000021072ca` | `0x000fca00004e0000` | `R2UR.FILL UR16, R2` (Pu=PT default → 0b111) |

### PTX→SASS mapping
- No direct PTX; ptxas-internal. Emitted when a per-lane value is moved to the uniform datapath
  (uniform address/loop bookkeeping in warp-specialized kernels), frequently under a leader
  predicate `@P0`.

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

## Open questions
- Pu semantics are resolved for converged and branch-diverged execution (per-lane  <!-- open-question: answered answered by "§Semantics" in this note -->
  write-1-only nonconformity mask, see above). Remaining: is the write-1 set computed with
  full 32-bit equality on `Ra` (probed), and is there any scenario on sm_90 (untested here —
  all probes on sm_120/RTX 5090) where Pu differs? Also untested: sm_90 silicon itself,
  and whether the `.OR`/`.FILL`/`.BROADCAST` encodings diverge under mixed-PC warp states
  that cannot be produced with plain `BRA`/`BSSY` reconvergence (e.g. `BREAK`-peeled lanes).


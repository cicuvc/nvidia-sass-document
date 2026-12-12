# Control codes — the per-instruction scheduling/control word (sm70+)

<!-- notes-status -->
**Status:** active  
**Evidence:** sm90+sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-12-13 (sm120 reuse)
**Probe:** sm75/sm80/sm90 instruction dumps and SASS corpora; runtime reuse-cache behavior on RTX 5090 (sm120)  
**Open items:** 4 open item(s)  
**Audit:** `tools/notes_audit.py` · basis: general sm70+ control-word synthesis; evidence sites are named per section

## Conclusion

**Question:** how are the "control codes" (wait mask, read/write scoreboards, PM
predicate, micro-scheduler info, and operand **reuse** flags) encoded in the
128-bit control word, and where do reuse flags actually live?
**Status:** resolved for the Volta-and-later (sm70+) family.  Encoding facts are
cross-checked against the sm75/sm80/sm90 dumps and SASS corpora; runtime
reuse-cache behavior is measured on sm120.

Every compute CLASS carries the same trailing control block in its `FORMAT`,
written as `$(...)$` scheduling groups:

```
$( { '&' REQ:req '=' BITSET(6/0x0000):req_bit_set } )$
$( { '&' RD:rd  '=' UImm(3/0x7):src_rel_sb } )$     # only if class has read deps
$( { '&' WR:wr  '=' UImm(3/0x7):dst_wr_sb } )$      # only if class has a dest
$( { '?' USCHED_INFO("DRAIN"):usched_info } )$
$( { '?' BATCH_T("NOP"):batch_t } )$
$( { '?' PM_PRED("PMN"):pm_pred } )$
```

## Field map (128-bit, MSB-left)

| Field | Bits | Width | Source / encoder | Meaning |
|-------|------|------:|------------------|---------|
| `req_bit_set` | [121:116] | 6 | `BITSET(6)` | **wait barrier mask** — 1 bit per scoreboard (SB0..SB5); wait on those before issue |
| `src_rel_sb`  | [115:113] | 3 | `VarLatOperandEnc` | **read barrier** — scoreboard index the src operands release; `7`=none |
| `dst_wr_sb`   | [112:110] | 3 | `VarLatOperandEnc` | **write barrier** — scoreboard index the dest releases; `7`=none |
| `pm_pred`     | [103:102] | 2 | `PM_PRED` | perf-monitor predicate: `PMN`=0, `PM1..PM3`=1..3 |
| `opex`        | [124:122] ∥ [109:105] | 8 | `TABLES_opex_N(...)` | overloaded scheduling word (below) |

`VarLatOperandEnc` is identity for 0..7 (`0xffff`→7), so the barrier fields are
just the raw scoreboard index, `7` = "no barrier".

Note the gap: bits [125], [104], and [101:92] are not part of this block for a
given class (opcode occupies bit [91] and [11:0]).

## The `opex` field and its overload with reuse flags

`opex` = `BITS_8_124_122_109_105_opex`, i.e. an 8-bit value split into two
disjoint spans (MSB-first):

```
opex[7:5] = bits[124:122]     # high 3 bits
opex[4:0] = bits[109:105]     # low 5 bits
```

It is packed by a `TABLES_opex_N(...)` lookup that also doubles as the legality
whitelist (`DEFINED TABLES_opex_N(...)` in CONDITIONS fires
`ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR "Invalid combination..."` when the tuple
is absent). The base packing is:

```
opex = (batch_t << 5) | usched_info
```

- `usched_info` (5 bits, `USCHED_INFO` enum) → bits **[109:105]**
  - `0` = `OFF_DECK_DRAIN`/`DRAIN`
  - `1..15` = `W1EG..W15EG` (`WAITn_END_GROUP`)
  - `16` unused
  - `17..27` = `W1..W11` (aka `trans1..trans11`) — note `opex[4]` set
- `batch_t` (3 bits, `BATCH_T` enum) → bits **[124:122]**
  - `0`=NOP, `1`=BATCH_START, `2`=BATCH_START_TILE, `4`=BATCH_END, `5`=BARRIER_EXEMPT
  - `3` is not a valid enum value (rejected by opex_1)

### Reuse flags reuse the same [124:122] bits (Volta lore is correct)

Classes with reuse-able register sources add `{/REUSE("noreuse"):reuse_src_x}`
modifiers and select an `opex` table that packs those flags **into the high 3
bits** [124:122] — the very bits that hold `batch_t` when there is no reuse:

| instr bit | opex bit | flag |
|-----------|---------:|------|
| **122** | opex[5] (+32)  | `reuse_src_a` (`.reuse` on Ra) |
| **123** | opex[6] (+64)  | `reuse_src_b` (`.reuse` on Rb) |
| **124** | opex[7] (+128) | `reuse_src_c` (`.reuse` on Rc) |

So `[124:122] = {reuseC, reuseB, reuseA}` — matching the classic Volta reverse
engineering. In the nvdisasm model this field is **overloaded**: it is `batch_t`
in the no-reuse scheduling context and the reuse bitfield in the reuse context.

(The `FUNIT uC` masks `OEReuseA/B/C` at internal indices 81/82/83 are the
assembler's control-word representation, **not** the final encoding — trust the
`opex`/ENCODING bit positions.)

### opex table variants (whitelist + packer)

| Table | Inputs | Used by |
|-------|--------|---------|
| `TABLES_opex_0` | (batch_t, usched_info) | classes with no reuse operand |
| `TABLES_opex_1` | same, but batch_t≠3 forbidden | special control ops (e.g. ACQBULK) |
| `TABLES_opex_2` | + reuse_src_a | single-source reuse |
| `TABLES_opex_3` | + reuse_src_a, reuse_src_c | Ra/Rc reuse |
| `TABLES_opex_5` | + reuse_src_a, reuse_src_b | Ra/Rb reuse |
| `TABLES_opex_4` | + reuse_src_a, reuse_src_b, reuse_src_c | 3-source reuse (FFMA/IMAD RRR) |

### Mutual-exclusion constraint (why the overload is safe)

Because reuse flags and `batch_t` share [124:122], the spec gates reuse on the
scheduling context:

```
(reuse_* == 1) -> usched_info ∈ {17..27}
  "?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse"
```

When reuse is set, `usched_info` must be a `transN` value (17..27, `opex[4]=1`)
and the opex tables only admit `batch_t == 0` in those rows — freeing [124:122]
to carry reuse. Also `usched_info == 0` (DRAIN) is only legal with `batch_t == 0`
(no batch marker on a drain).

## Evidence

## Verified encodings (cublas sm_90; hi64 = 2nd `/*…*/`)

Reuse bits sit in [124:122] ⊂ hi64. Decoded fields:

| Disassembly | Lo64 / Hi64 | reuse[124:122] | usched | sb (rd/wr) |
|-------------|-------------|:--------------:|:------:|:----------:|
| `IMAD R28, R27.reuse, 0x41, R2`       | `1b1c7824` / `040fe400078e0202` | `001` (A) | 18 | 7/7 |
| `IMAD R17, R0.reuse, R25, R3.reuse`   | `00117224` / `140fe400078e0203` | `101` (A+C) | 18 | 7/7 |
| `IMAD R16, R3, 0x41, R2.reuse`        | `03107824` / `100fe200078e0202` | `100` (C) | 17 | 7/7 |

All three carry `usched_info ∈ {17,18}` (transN), consistent with the reuse
constraint; barriers are 7 (none).

## BATCH_T semantics — empirical survey

The spec only defines the enum; `batch_t` is never referenced in any CONDITION,
PROPERTY, or latency rule. It is carried by **every** class (via one of the
`opex` tables), so it is universally encodable, but the meaning must be inferred.

`BATCH_T "NOP"=0, "BATCH_START"=1, "BATCH_START_TILE"=2, "BATCH_END"=4, "BARRIER_EXEMPT"=5;`
(value **3 has no name** — encodable only through `opex_0`, rejected by `opex_1`).

The names suggest an instruction-grouping / batch-issue scheduling hint
(START/START_TILE open a batch, END closes it, BARRIER_EXEMPT opts an
instruction out of the batch barrier accounting).

### What ptxas actually emits

Scanning ~27M sm_90 instructions across NVIDIA libraries (`.reuse`-free instrs,
so `[124:122]` = batch_t directly):

| library | instrs parsed | non-zero batch_t seen |
|---------|--------------:|-----------------------|
| libcublas    | 2.76M  | 6 × `DEPBAR` batch_t=5 |
| libcublasLt  | 16.99M | 201 × `DEPBAR` batch_t=5 |
| libcusolver  | 2.61M  | 6 × `DEPBAR` batch_t=5 |
| libcusparse  | 5.27M  | none |
| libcufft     | (no sm_90 code) | — |

**Conclusion:** `batch_t` is `NOP(0)` for essentially all instructions. The
*only* non-zero value observed is `5 = BARRIER_EXEMPT`, and it appears
*exclusively on `DEPBAR.LE`* (always with a `WAITn_END_GROUP` usched, e.g.
`DEPBAR.LE SB5, 0x2` @ usched=11). `BATCH_START(1)`, `BATCH_START_TILE(2)` and
`BATCH_END(4)` were **never emitted** by ptxas in any of these workloads.

DEPBAR is itself a legacy variable-latency scoreboard-drain instruction (the
Hopper model normally uses the [121:116] wait-mask instead); tagging it
`BARRIER_EXEMPT` plausibly excludes that drain from the batch/issue barrier
bookkeeping. The START/TILE/END markers appear to be a latent hardware
scheduling capability the compiler does not use for these libraries.

## Cross-arch: sm_75 (Turing) / sm_80 (Ampere) vs sm_90 (Hopper)

`sm_80_instructions.txt` (A100) is structurally the **same as sm_75**: identical
`opex` packing at [124:122]∥[109:105] (`opex_0..opex_9` tables, full reuse-combo
set), same wait-mask/scoreboard fields, and **no `pm_pred`** ([104:102] unused).
`pm_pred` [103:102] remains an sm_90-only addition.

Comparing `sm_75_instructions.txt` against `sm_90_instructions.txt`, the control
word is **almost identical** — Turing already uses the unified `opex`
(`BITS_8_124_122_109_105_opex = TABLES_opex_N(...)`) at the *same* bit positions,
the same `req_bit_set` [121:116] / `src_rel_sb` [115:113] / `dst_wr_sb` [112:110],
and the same `usched_info`/`batch_t`/`reuse` semantics. Differences:

| aspect | sm_75 | sm_90 |
|--------|-------|-------|
| `pm_pred` [103:102] | **absent** (bits [104:102] unused) | present (perf-monitor predicate) — an sm_90 addition |
| reuse-source opex tables | `opex_0..opex_10` — **all 7** reuse-source combos: {a},{b},{c},{ab},{ac},{bc},{abc} | `opex_0..opex_5` — only combos **containing** reuse_src_a: {a},{ab},{ac},{abc} |
| reuse→bit mapping | a→122, b→123, c→124 (identical) | a→122, b→123, c→124 |
| `batch_t` enum | identical (NOP/START/START_TILE/END/BARRIER_EXEMPT) | identical |

So the "other usage on sm_75" is the richer reuse-table set: Turing has
standalone `reuse_src_b` (`opex_2`) and `reuse_src_c` (`opex_8`) tables for
classes whose only reusable register sits in the B or C slot, whereas on sm_90
every reuse-capable class always exposes reuse on the A slot. The reuse *bit
positions* [124:122] are unchanged. `pm_pred` is the only new field at sm_90.

(NB: earlier Maxwell/Pascal had a separate `stall`+`yield` control word; by
Volta/Turing it is already the unified 5-bit `usched_info`, not two fields.)

### Empirical batch_t on sm_75
Scanning sm_75 SASS (`.reuse`-free instrs → [124:122] = batch_t):

### Empirical batch_t survey (all arches)

Scanning SASS (`.reuse`-free instrs → [124:122] = batch_t):

| arch / library | instrs | non-zero batch_t |
|---|---|---|
| sm_75/libcublas    | 2.41M | none |
| sm_75/libcusolver  | 2.23M | none |
| sm_80/libcublas    | 2.54M | none |
| sm_80/libcusolver  | 2.45M | none |
| sm_90/libcublas    | 2.76M | 6 × `DEPBAR` batch_t=5 |
| sm_90/libcublasLt  | 16.99M | 201 × `DEPBAR` batch_t=5 |
| sm_90/libcusolver  | 2.61M | 6 × `DEPBAR` batch_t=5 |
| sm_90/libcusparse  | 5.27M | none |

**Conclusion for dual-issue:** Across ~37M instructions spanning Turing (sm_75),
Ampere (sm_80), and Hopper (sm_90), ptxas has **never** emitted
`BATCH_START(1)` / `BATCH_START_TILE(2)` / `BATCH_END(4)`. The only non-zero
batch_t is `BARRIER_EXEMPT(5)` on DEPBAR, and only on sm_90. If A100
dual-issue is real, the compiler does not express it as batch_t grouping — the
opposite of the claim that "dual-issue is in the instruction, not the
scheduler."

## Reconciliation with external "scheduling-control word" notes

An external (unverified) writeup was checked against these two source dumps:

- **CORRECT:** `opex = (batch_t<<5) | usched_info`; wait mask [121:116];
  read/write scoreboards [115:113]/[112:110] (7=none); reuse mutually exclusive
  with `?DRAIN`/`?WAITn_END_GROUP`; `pm_pred` is sm_90+.
- **WRONG — opex width/span:** it claims opex is *9 bits* over
  `[105:109]+[122:125]`. It is **8 bits** over [109:105]∥[124:122]; **bit 125 is
  reserved**, and `[127:125]` are *all* reserved (no `BITS_` field touches them),
  not just [127:126].
- **WRONG — "layout identical on all arches":** true only for the shared fields;
  `pm_pred` [103:102] exists on sm_90 but not sm_75, and the opex reuse-table set
  differs.
- **OVER-STATED — "batch or stall, not both":** `TABLES_opex_0` (the majority of
  non-reuse classes) freely allows `batch_t ∈ 1..5` together with a stall
  (`usched_info` 1..27). The batch⊕stall restriction only appears in the
  reuse-carrying tables (and `opex_1`), and its real cause is the [124:122]
  bit-overload with reuse, not a hardware "batch xor stall" rule.
- **MISLEADING — "OEReuseA/B/C at bits 46/45/44":** those are column indices in
  the internal `FUNIT` OE mask view (→ instruction bits 81/82/83), *not* the
  final encoding. The real reuse bits are **[124:122]** (verified by decode).
  sm_75 additionally carries `OEReuseA_70/B_70/C_70` (a legacy sm_70 OE view).
- **UNSUPPORTED — dual-issue via batch_t:** across ~34M sm_75+sm_90 instructions
  ptxas never emits `BATCH_START/START_TILE/END`. If co-issue is real, the
  compiler does not express it here.

## Runtime semantics of the operand reuse cache (SM120, 2026-08)

`tests/asm_construct/test_reuse.py` drives the reuse bits
(`[7:7:{stall}:0:{reuse}`, usched must be `transN` 17..27, yield=0) and
observes results on the RTX 5090. 14/14 cases pass. The 3-bit field is set
per FFMA via the 6th bracket element (reuse_a=1, reuse_b=2, reuse_c=4).
cuobjdump round-trips it as `FFMA R3, R10.reuse, R11, R12 ?trans8`.

| Scenario | Result | Meaning |
|----------|--------|---------|
| reuse producer, next instr same reg same slot | correct | cache serves the value |
| next instr DIFFERENT reg in the slot | **fresh** | identity-matched fallback to RF |
| intervening MOV writes the register | **fresh** | result for this MOV sequence |
| intervening FFMA, unchanged source | fresh | identical values cannot distinguish RF from reuse |
| reused reg read in a different slot | fresh | cache is per-slot |
| **reuse on a source that is ALSO the dest (read-modify-write)** | **STALE** | the next instruction reads the pre-instruction value |

**Hazard (H1):** `.reuse` on a register that the same instruction writes as
its destination silently serves the OLD value to the immediately following
instruction. Example: `FFMA R10, R10.reuse, R11, R12` (R10=1 → 5), then
`FFMA R4, R10, R11, R12` gives **5.0** (uses cached pre-FFMA R10=1.0) instead
of 13.0. Confirmed on slots A, B, and C. In the gap control an intervening
plain FFMA yields the fresh value. See [MOV across MIO](#mov-across-mio)
for a longer stale window.

**No fault on any convention violation:** different-register, cross-slot, and
read-modify-write reuse all execute silently — the cache never raises
`ILLEGAL_INSTRUCTION`. A waited load can also overwrite a cached source
without clearing its old value, even when the producer writes a different
destination.

### Timing characterization — the stale value survives stall-only delay

`test_reuse.py` sweeps the producer's stall `s1` (transN eff_stall) with no
intervening instruction, so the consumer issues at `pos2 = s1`; the no-reuse
control isolates the reuse effect (FFMA→FFMA writeback latency = 4):

| s1 | reuse | ctrl | interpretation |
|---:|:---:|:---:|---|
| 1–3 | stale | stale | RAW: consumer reads pre-write R10 (write not committed) |
| 4–5 | fresh | fresh | write committed, cache **not yet armed** |
| 6–11 | **stale** | fresh | **cache armed ~2 cyc AFTER writeback; serves the STALE source value** |

So a delay made purely of stall counts (no intervening instruction) does
**not** clear the stale value once the cache is armed (s1 ≥ 6) — the reuse
hint is a program-order contract honored regardless of the issue gap. The
s1∈{4,5} band shows the cache is populated later than the writeback, leaving a
2-cycle window where the write "wins". This is also the strongest direct
evidence the reuse cache exists: at s1 ≥ 6 the write has long committed, yet
only the reuse consumer reads the old value.

**Eviction:** the intervening MOV, IADD3 and FFMA controls above sample
specific operand slots. Program-order distance alone cannot establish
eviction. The slot, the register parity and the operand path all matter.

### Does ptxas conform? (cublas / cublasLt survey)

`tools/analyze_reuse.py` scans cuobjdump SASS (all `.reuse` operands, decoded
from the `.reuse` text marker) and checks the hazard + consumption rules:

| corpus | reuse operands | RMW (reused reg == dest) | next-instr same slot + same reg |
|--------|---------------:|--------------------------:|--------------------------------:|
| libcublas sm_90    | 302,667 | **0** | 62.8% |
| libcublasLt sm_90  | 337,000 | **0** | 57.2% |
| libcublas sm_120   | 228,935 | **0** | 64.1% |

- **RMW hazard: ZERO across ~870k reuse operands.** ptxas never reuses a
  register that the same instruction also writes — the dest==source stale-
  data hazard found above is fully respected by the compiler.
- **~60% of reuse has an immediately following read in the same
  operand position**. This is a static count. Confirm the encoded source slot
  and operand path before inferring a cache hit.
- **~40% is looser.** Distance-to-consumer for the same-slot read: d=1 60.8%,
  d=2 17.6%, d=3 7.4%, d=4+ ~10%, never-re-read 3.1% (sm_90). Of the d=2
  cases, the intervening instruction is an ALU/FMA op 44% of the time
  and a load/mem op 41%. The chain
  `LEA R23.reuse … / LDG … / LEA R23.reuse …` repeated across loads confirms
  ptxas deliberately re-arms the same register across memory ops.

So ptxas is *strict about the hazard* (never emits it) and *mostly tight about
the consumption pattern* (~60% d=1), with the remainder relying on the
identity-matched silent fallback that keeps every miss correct.

### Mechanism of the fresh band — late cache fill (not writeback forwarding)

The s1∈{4,5} band is a **cache MISS → RF read**, not a forward beating the
cache:

1. **The float pipe has no writeback forwarding** —
   `notes/sm90/arch/usched_latency.md`:
   `FFMA→FFMA` minG == L_table == 4, overlap 0 (only the integer datapath
   bypasses). So at pos2∈{4,5} the fresh value cannot arrive via a forward
   path; it is the RF read of the committed write (writeback at t=4).
2. A **cross-pipe IADD3 consumer** (int pipe) shows the same fresh band at
   its own RAW boundary (pos2=5, FMAI→FXU latency 5) and the same cache
   staleness at pos2≥6 — the miss window is pipe-independent.
3. The cache is populated ~2 cycles *after* the writeback with the producer's
   **source** operand (never updated by the write), so:
   - pos2 ≤ 3: consumer reads pre-write R10 (RAW hazard) — stale for reuse *and* ctrl
   - pos2 ∈ [4,6): write committed (RF fresh), cache not yet armed (miss) — fresh
   - pos2 ≥ 6: cache armed with the stale source — stale for reuse, fresh for ctrl

A GPU-clock (CS2R SR_CLOCKLO) measurement was attempted but a second CS2R
after a reuse FFMA faults `ILLEGAL_INSTRUCTION` in hand-built ELFs (same
flakiness class as notes/sm120/encoding-addressing.md §10), so the boundary is pinned by the
stall-controlled issue-gap model (`pos2 = s1`) instead — which is itself a
cycle-accurate measurement.

### Latch persistence — what happens when the cache already holds an old value

The scalar `test_reuse.py` `oldval-*` cases on sm120 fit the following
latch model for the tested register and instruction combinations.

| producer P1 (RMW reuse R10 → latch {R10, 1.0}) | then P2 | consumer C reads R10 |
|---|---|---|
| — | P2 FFMA marks A (R13) or C (R12), END_GROUP=0 | **STALE (reads P1's 1.0)** |
| — | P2 plain FFMA reads A (R13), END_GROUP=1 | fresh |

The P2 controls change both reuse and END_GROUP. These tests alone cannot
separate their effects. In `oldval-R13-consumer` the value of R13 is
unchanged, so its correct result cannot establish how many entries exist.

### MOV across MIO

[Standalone probe](../tests/asm_construct/probe_sm120_mov_reuse.py) on RTX 5090,
driver 615.71.10, 2026-12-13. Each of 144 configurations ran three times
with 128 threads. All threads agreed. The reproducer reduces the
[Triton FP64 dot failure](sm120/triton_test_core_handoff_zh.md#fp64-dot-reuse).

`MOV.64 R12, R18.reuse` marks the pair R18:R19. Its single source is
[`Rb`, encoded at bits 39:32](sm120/instr/mov.md#encoding), with
`reuse_src_b` at bit 123. An STL reads the pair, then LDS.128 writes
R16..R19. The next instruction waits for the LDS write scoreboard.
The original pair is (0x11, 0x12), and the loaded pair is (0x21, 0x22).
With reuse disabled every probe reads the loaded words from R18:R19.

| Intervening operation after LDS, before the final MOV.64 | Low / high word seen by MOV.64 with B reuse |
|---|---|
| STL, NOP, MOV from RZ, S2R, MUFU.RCP from R4, or DFMA with R18:R19 in B | old / old |
| STG.64 from R18:R19, followed by a wait for its read claim | old / old, while STG writes new / new |
| IADD3 reading R4 only in A or C | old / old |
| IADD3 or FFMA reading R4 in B | new / old |
| IADD3 or FFMA reading R5 in B | old / new |
| MOV.64 reading R4:R5 | new / new |

With STL as the intervening operation, replace the final MOV.64 with
IADD3 copying R18 or R19 through one source and RZ in the other two.
Only B reads the old word. A and C read the new word. A final MOV.64
reading the unrelated pair R4:R5 gets its own values. This supports
register identity matching with independent even and odd state in slot B.
The physical tag layout remains unknown.

In a scalar sweep, IADD3 marks R18 or R19 in A, B or C. After the waited
LDS, another IADD3 reads R4 or R5 in one slot with RZ in the others. The
last IADD3 reads the original register in the original slot. Only an
intervening read matching **both slot and parity** makes it see the loaded
word. The controls with reuse disabled always see the loaded word.

Adding a plain MOV.64 reading R18:R19 **before** the STL and LDS also
gives new / new at the final MOV.64. Marking that extra MOV.64 for reuse
gives old / old. In a separate test an intervening NOP after the LDS
gives new / new with `END_GROUP=1` and old / old with `END_GROUP=0`
when the producer marks B.

The table uses a final MOV.64 with `END_GROUP=0`. Setting **the consumer's**
`END_GROUP=1` in the STL case gives old / new. Both outcomes repeat at
consumer stalls 1, 2, 3, 5, 8 and 11. The hardware sequencing of those
two word reads remains open.

These observations fit reuse on the fixed operand collector and a distinct
[MIO late collector](sm120/mio_lsu_xu_topology.md#a-late-collector-can-consume-a-fixed-pipe-result-before-rf-commit).
They establish which paths see stale data in this sequence. They do not
locate physical latches or exclude other reuse structures on other paths.

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

## Open questions
- ~~Exact runtime semantics of `WAITn_END_GROUP` vs `transN`~~ — **resolved** in  <!-- open-question: open blocked-by "blocker (inferred): needs a Hopper session (sm_90) -- no local part" -->
  `notes/sm90/arch/usched_latency.md`: `eff_stall = usched&0xF` is the issue-to-issue gap
  derived from the `sm_90_latencies.txt` `TABLE_TRUE` matrices; `bit4` is the
  end-group/yield selector (`transN`/bit4=1 = independent successor, keep
  issuing; `WnEG`/bit4=0 + `DRAIN` = dependency stall / group boundary / yield).
- Whether `req_bit_set` bit ordering (SB0 = LSB [116]) is confirmed against a  <!-- open-question: open blocked-by "blocker (inferred): needs a Hopper session (sm_90) -- no local part" -->
  producer/consumer pair with a set wait mask (samples above all have mask=0).
- Runtime effect of `BATCH_START/BATCH_START_TILE/BATCH_END` — never emitted by  <!-- open-question: answered answered by "§Empirical batch_t survey (all arches)" in this note -->
  ptxas in surveyed libraries, so semantics remain inferred from the names only.
- Why `batch_t=3` is encodable (via `opex_0`) yet has no enum name.  <!-- open-question: answered answered by "§BATCH_T semantics — empirical survey" in this note -->

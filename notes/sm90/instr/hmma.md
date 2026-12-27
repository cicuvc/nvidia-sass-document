# HMMA — Half-precision Matrix Multiply-Accumulate

<!-- notes-status -->
**Status:** active
**Evidence:** sm90+sm120-silicon
**Tier confidence:** medium<br>
**Last verified:** 2026-12-27 (H100 sparse TID)<br>
**Probe:** `semu/tests/sparse_metadata.py`, `semu/tests/test_tensor.cpp`<br>
**Open items:** 3 open item(s)<br>
**Audit:** `tools/notes_audit.py` · measured register metadata path

## Conclusion

**Opcode mnemonic:** `HMMA`
**Pipe:** `fp16_pipe` (HMMA_OP subset, `$VQ_HMMA`)
**INSTRUCTION_TYPE:** `INST_TYPE_COUPLED_EMULATABLE`

## Semantics

Warp-collective half-precision tensor core matrix multiply-accumulate:

```
D = A × B + C
```

where A (M×K), B (K×N), C/D (M×N), with M=16, N=8, K∈{4,8,16,32} (K varies
by variant and sparsity). All 32 threads in the warp participate; each thread
holds a fragment of each matrix in its registers.

Also see `../arch/hmma_pipeline.md` for scheduling, latency, and stall-encoding details.

## Variant overview

HMMA has **4 encoding variants** across **2 opcodes**:

| Class | Opcode | Dense/Sparse | RF mode |
|-------|--------|:---:|------|
| `hmma_x8_` | `0x23c` | Dense | Register file (Rd, Rc) |
| `hmma_sparse_` | `0x23c` | Sparse (2:4) | Register file (Rd, Rc, Re) |
| `hmma_x8_indexedRF_` | `0x1e79` | Dense | Indexed RF (URd, URc) |
| `hmma_sparse_indexedRF_` | `0x1e79` | Sparse (2:4) | Indexed RF (URd, URc, Re) |

Bit [91]=0 for register-file variants (0x23c), [91]=1 for indexedRF (0x1e79).
Lower 12 bits identical (`0x23c`).

### Syntax

```
// Dense, register file
@P0 HMMA.16816.F16 R2, -R4.reuse, -R6.reuse, R8, !UPT

// Sparse, register file
@P0 HMMA.16832.F16.SP.TID R2, R4.reuse, R6.reuse, R8, !UPT, R10.reuse, 0x1

// Indexed register file
@P0 HMMA.16816.F16 R[UR4], R8.reuse, R10.reuse, R[UR4], !UPT
```

### Dense vs Sparse differences

| Feature | Dense (`hmma_x8_*`) | Sparse (`hmma_sparse_*`) |
|---|---|---|
| Size enum | `SIZE_1688_16816_1684` | `SIZE_1688_16816_16832` |
| Re operand | none | Re (metadata reg) |
| id operand | none | 2-bit immediate (0 or 1) |
| reuse_src_e | \*0 | variable |
| loc/spformat field | \*0 | SPFORMAT (TID=0, REGOFFSET=1) |
| ISRC_E_SIZE | 0 | 32 |

### Register-file vs IndexedRF differences

| Feature | Register file (`hmma_*_`) | IndexedRF (`hmma_*_indexedRF_`) |
|---|---|---|
| Rd source | 8-bit register Rd [23:16] | `R[URd]` — URd contains the destination GPR-group number |
| Rc source | 8-bit register Rc [71:64] | `R[URc]` — URc contains the accumulator GPR-group number |
| IDEST_SIZE metadata | 64 (F16 dst) / 128 (F32 dst) | reports 32 |
| ISRC_C_SIZE metadata | 64 (F16) / 128 (F32) | reports 32 |
| URd==URc constraint | none | **must be equal** |

The indexed class's 32-bit size metadata does not describe the physical F32
accumulator footprint: on sm_120, UR=40 selects and updates all four registers
`{R40,R41,R42,R43}`, exactly matching the ordinary F32 HMMA result.

## Modifiers

### Matrix size (`size`) — bits [78,75]

Dense `SIZE_1688_16816_1684`:

| Value | Mnemonic | M×N×K | Notes |
|:---:|---|---|---|
| 0 | `1688` | 16×8×8 | Default |
| 1 | `16816` | 16×8×16 | Not TF32 |
| 2 | `1684` | 16×8×4 | TF32 only |

On Turing (sm_75), only 1684 and 1688 existed for fp16 HMMA. Starting from Ampere (sm_80), max K doubled → fp16/bf16 get 1688 and 16816; the 1684 encoding was retained as a TF32-only half-K option. Since TF32 elements are 4 bytes each (E8M10, same storage as fp32), K=4 gives roughly the same per-thread data throughput as K=8 for fp16, providing finer granularity when the full K=8 matrix is unnecessary.

Sparse `SIZE_1688_16816_16832`:

| Value | Mnemonic | M×N×K | Notes |
|:---:|---|---|---|
| 0 | `1688` | 16×8×8 | TF32 only in sparse mode |
| 1 | `16816` | 16×8×16 | 2× dense K (A is sparse) |
| 2 | INVALID2 | — | Illegal encoding |
| 3 | `16832` | 16×8×32 | Non-TF32 only |

### Source format (`srcfmt`) — bits [83:82]

| Value | Mnemonic | Precision | Constraints |
|:---:|---|---|---|
| 0 | `F16` | IEEE fp16 | Default, supports F16/F32 dst |
| 1 | `BF16` (=E8M7) | BFloat16 | dstfmt must be F32 |
| 2 | `TF32` (=E8M10) | TensorFloat-32 | dstfmt must be F32; size restricted |
| 3 | `E6M9` | 6-bit exp, 9-bit mantissa | dstfmt must be F32 |

### Destination format (`dstfmt`) — bit [76]

| Value | Mnemonic | Accumulator precision | Rd/Rc register count |
|:---:|---|---|---|
| 0 | `F16` | fp16 | 2 regs (64b) |
| 1 | `F32` | fp32 | 4 regs (128b) |

### Negate — bits [72] (Ra), [63] (Rb)

Both A and B operands support negation. `Ra@negate` at [72], `Rb@negate` at [63].

### Reuse — encoded in opex table

`/REUSE` qualifier on Ra, Rb, and Re (sparse) operands. When set, the
operand is held in the tensor core's operand reuse cache across the
instruction group.

Constraints:
- `.reuse` cannot be combined with `DRAIN`/`WAITn_END_GROUP` usched tokens
- Typically used when the same weight/activation fragment is shared across
  multiple MMA instructions (e.g., accumulate chain)

### Sparse format (`spformat`) — bit [81] (sparse only)

| Value | Mnemonic | Description |
|:---:|---|---|
| 0 | `TID` | Thread-ID based metadata |
| 1 | `REGOFFSET` | Register-offset based metadata |

### Uniform predicate (`UPp`) — bits [90:87], via TABLES_Pnz_0

The uniform predicate (UPT/UP0–UP3) is encoded through the `TABLES_Pnz_0`
lookup table combining `UPp@not` and `UPp`. The resulting 4-bit `op` field
at [90:87] encodes both the predicate value and its negation.

## Operand register sizes

ISRC_A/B/C/E_SIZE and IDEST_SIZE depend on size, srcfmt, and dstfmt:

| Condition | ISRC_A_SIZE | ISRC_B_SIZE | IDEST/ISRC_C |
|---|---|---|---|
| F16/BF16/E6M9, size=1688 | 128 (4 regs) | 64 (2 regs) | 64 (F16) / 128 (F32) |
| F16/BF16/E6M9, size=16816 | 256 (8 regs) | 128 (4 regs) | 64 (F16) / 128 (F32) |
| TF32, size=1688 | 256 (8 regs) | 128 (4 regs) | 128 (F32 only) |
| TF32, size=1684 | 128 (4 regs) | 64 (2 regs) | 128 (F32 only) |

Alignment: Rd/Rc always aligned to 2; Ra/Rb alignment depends on register count.

## Latency

See `../arch/hmma_pipeline.md` for detailed empirical analysis. Key values:

| Metric | Value |
|---|---|
| TABLE_TRUE HMMA→HMMA (accumulator RAW) | 28 cycles |
| Effective accumulate gap (measured) | ~24 cyc (accumulator bypass) |
| TABLE_OUTPUT HMMA→HMMA (WAW) | 1 cycle |
| Pipe occupancy | FMALITE_Occupancy [2] |
| Scoreboard model | Fixed-latency (dst_wr_sb=7, no write scoreboard) |

**Result wait (empirical, SM120):** HMMA is `INST_TYPE_COUPLED_EMULATABLE`
and emits **no write scoreboard**, so a consumer reading `Rd` must wait with
explicit stall.  Measured with register-immediate operands (MOV32I): **8 NOP
after the HMMA faults 0x715** (`CUDA_ERROR_ILLEGAL_INSTRUCTION`), **≥16 NOP is
reliable**.  When the operands come from a preceding `LDG` and the HMMA carries
`req` on that LDG's scoreboard, the LDG wait defers the HMMA enough that 8 NOP
suffices; the safest form is 16 NOP regardless of operand source.

## PTX→SASS mapping

HMMA implements PTX `mma.sync.aligned` for fp16/bf16/tf32/e6m9 types.

| PTX | SASS |
|-----|------|
| `mma.sync.aligned.m16n8k8.f16.f16.f16` | `HMMA.1688.F16` |
| `mma.sync.aligned.m16n8k16.f16.f16.f16` | `HMMA.16816.F16` |
| `mma.sync.aligned.m16n8k8.f16.f16.f32` | `HMMA.1688.F32` |
| `mma.sync.aligned.m16n8k16.f16.f16.f32` | `HMMA.16816.F32` |
| `mma.sync.aligned.m16n8k16.bf16.bf16.f32` | `HMMA.16816.F32.BF16` (bf16a32) |
| `mma.sync.aligned.m16n8k8.tf32.tf32.f32` | `HMMA.1688.F32.TF32` |
| `mma.sync.aligned.m16n8k4.tf32.tf32.f32` | `HMMA.1684.F32.TF32` |
| Sparse `mma.sync.aligned.m16n8k16.f16.f16.f16` | `HMMA.16816.F16.SP.TID` |
| Sparse `mma.sync.aligned.m16n8k32.f16.f16.f16` | `HMMA.16832.F16.SP.TID` |

`.reuse` is a ptxas scheduling optimization, not a PTX-level qualifier — the
compiler infers it from operand lifetimes.

## Bit layout (hmma_x8_ 0x23c, dense RRR, 128-bit)

| bits | field | width | source | notes |
|------|-------|-------|--------|-------|
| [124:122],[109:105] | opex | 8 | `TABLES_opex_5(batch_t,usched_info,reuse_src_a,reuse_src_b)` | scheduling + reuse hints |
| [121:116] | req_bit_set | 6 | — | scoreboard wait mask |
| [115:113] | src_rel_sb | 3 | `VarLatOperandEnc(src_rel_sb)` | read scoreboard |
| [112:110] | dst_wr_sb | 3 | `VarLatOperandEnc(dst_wr_sb)` | write scoreboard |
| [103:102] | pm_pred | 2 | — | perfmon predicate |
| [91],[11:0] | opcode | 13 | 0x23c | |
| [90:87] | op | 4 | `TABLES_Pnz_0(UPp@not,UPp)` | uniform predicate |
| [83:82] | srcfmt | 2 | SRCFMT | F16=0,BF16=1,TF32=2,E6M9=3 |
| [81] | loc | 1 | `*0` | |
| [78],[75] | size | 2 | SIZE_1688_16816_1684 | dense K: 1688/16816/1684 |
| [76] | dstfmt | 1 | FloatNo64 | F16=0,F32=1 |
| [72] | Ra@negate | 1 | Ra@negate | `-Ra` |
| [71:64] | Rc | 8 | Register | accumulator C |
| [63] | Rb@negate | 1 | Rb@negate | `-Rb` |
| [39:32] | Rb | 8 | Register | B matrix |
| [31:24] | Ra | 8 | Register | A matrix |
| [23:16] | Rd | 8 | Register | accumulator D |
| [15] | Pg_not | 1 | Pg@not | predicate negate |
| [14:12] | Pg | 3 | Predicate | guard predicate |

### Sparse variant differences
- [81] `spformat` (TID=0, REGOFFSET=1) replaces `loc = *0`
- [50] `reuse_src_e`
- [49:44] `Re` (metadata register) or `*7`
- [43:42] `id` (2-bit immediate 0/1)

### IndexedRF variant differences (0x1e79)
- `Rd`/`Rc` fields are replaced by `URd`/`URc`; the selected object is still
  a GPR accumulator group, while the UR holds its base register number
- Bit [91]=1 distinguishes from dense register-file variant

## Cross-comparison

| Property | HMMA | IMMA |
|---|---|---|
| Pipe | `fp16_pipe` | `int_pipe` |
| Data type | fp16/bf16/tf32/e6m9 | u8/s8/u4/s4 |
| Accumulator | f16/f32 | s32 |
| TABLE_TRUE latency | 28 cyc | 28 cyc |
| Sparse supported | yes | yes |

## Evidence

## Verified encodings (bf16a32, SM120 vs nvcc)

```
Lo64                Hi64                Disassembly
0x000000020404723c  0x000fe20000041808  HMMA.16816.F32.BF16 R4, R4, R2, R8   (nvcc mma.sync m16n8k16 bf16)
0x00000014101c723c  0x000fe20000041818  HMMA.16816.F32.BF16 R28, R16, R20, R24 (hand-assembled)
```

Data bits [0:104] of the hand-assembled HMMA match nvcc exactly (same
registers: lo identical, hi differs only in the usched/opex control word).
The nvcc HMMA carries `usched_info=23`, hand forms 17 — both valid per
`TABLES_opex_3` and both execute correctly.

**Semantic verification** (`tests/asm_construct/test_hmma.py`): a fixed
per-lane fragment (a0..a3, b0..b1, c0..c3) in global memory is LDG'd, fed to
hand-built `HMMA.16816.F32.BF16`, and D compared against nvcc `mma.sync` with
identical fragments:
- A=B=1.0, C=10..13 -> D = 8 + C = 18,19,20,21 (matches nvcc mma_frag2)
- A=2.0  -> D = 16 + C = 26,27,28,29
- A=0    -> D = C = 10,11,12,13
- All stall/yield schedules (1..7 x y=0/1) encodable and correct.

Same harness for fp16a32 (`HMMA.16816.F32`, nvcc mma m16n8k16 f16):
- A=B=1.0 (f16 1.0 = 0x3C00) -> D = 16 + C = 26,27,28,29
- A=2.0 -> D = 32 + C = 42,43,44,45 ;  A=0 -> C

Note the **A·B contribution differs between f16 and bf16** for the same
m16n8k16 fragment pattern: A·B = 16 (f16) vs 8 (bf16) at A=B=1.0.  This is a
real layout difference between the two srcfmts (both use 4+2 registers per
lane, but the f16 k-accumulation spans all 16 k while bf16 covers 8 — the
fragment-to-matrix mapping is srcfmt-specific).

Fragment words are read from a *fixed* address (all 32 lanes read the same
16-word block), so no SR_TID addressing is involved; this sidesteps the
uniform-scoreboard setup needed for per-lane fragments.  The fragment layout
itself is verified only consistent-with-nvcc, not re-derived.

## Bit-level precision (MMA-Sim FDA model, verified)

`tests/asm_construct/test_hmma_precision.py` verifies the FP32-accumulate
outputs bit-for-bit against the **Fused-Dot-Add (FDA)** model of the
MMA-Sim paper (arXiv:2511.10909): Hopper HMMA uses F=25 fractional bits in
the align step (Step 3) and **round-to-zero (RZ)** at the FP32 23rd
fractional bit on output (Step 5).  All cases use a fixed fragment with only
c0 and one b0 entry nonzero, so D0 = c0 + P with P = 4·b0 (a carries 4× 1.0).

Verified (both `HMMA.16816.F32.BF16` and `HMMA.16816.F32`):

| behavior | case | result |
|---|---|---|
| **Output RZ, not RNE** (Step 5) | D0 = 1.0 + 3·2⁻²⁴ (= 1.5 ulp of 1.0) | `0x3f800001` (1 ulp, truncate; RNE would give 2 ulp) |
| RZ symmetric for negatives | D0 = −1.0 + 3·2⁻²⁴ | `0xbf7ffffe` (−1.0 + 2⁻²³) |
| Exact fixed-point sum (Step 4) | P = 3·2⁻²⁴, c0 = 0 | `0x34400000` (exact) |
| FP32 output range keeps small P | c0 = 2²⁰, P = 8 | `0x49800040` (2²⁰ + 8) |
| **NaN in → canonical 0x7FFFFFFF** (Step 1) | c, a, b NaN | `0x7fffffff` |
| **0 × ∞ → NaN** | a=0, b=∞ | `0x7fffffff` |
| **+∞ and −∞ products mixed → NaN** | a={+∞,+∞}, b={+∞,−∞} | `0x7fffffff` |
| single +∞×−∞ → −∞ (sign, not NaN) | a={+∞,1}, b={−∞,0} | `0xff800000` |
| one inf kind propagates | c=+∞ or a=+∞ | `0x7f800000` |
| **subnormal inputs supported** (full FP32 dynamic range) | f16 b = 2⁻²⁴ (min subnormal) | P = 4·2⁻²⁴ = 2⁻²² exact |

The RZ output (not RNE) is the distinctive FDA/FP32 behavior: a non-tie
1.5-ulp fraction truncates toward zero on both signs, whereas RNE would
round ties to even (2 ulp).  This matches MMA-Sim's Hopper F=25/FDA model
and explains the DeepSeek-reported tensor-core accumulation loss (13-bit
FP8 QGMMA vs 25-bit HMMA are separate paths).

Decoder: `tools/decode_hmma.py` (opcode 0x23c, size/dstfmt/srcfmt/Rd/Ra/Rb/Rc).

## H100 sparse FP16 metadata

The [SM90 compression chain](../data/sparse_metadata/README.md) feeds
`HMMA.SP.16832.F32` with a TID selector of zero. A lane quartet
contributes four ordered nibbles. For each nibble, the low two bits select
the first column within a group of four, and the upper two bits select
the second. The probe repeats the same four nibbles in the high half of
the metadata word and repeats the A rows and K fragments accordingly.
All 256 FP32 accumulator words match an independent dense matrix product.
This checks the values generated by [SPMETADATA](spmetadata.md) with
[SCATTER.SP](scatter.md). The repeated fragments leave the general lane
mapping to [separate selector tests](../../../semu/tests/matrix_fragments.py).

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

## Open questions

- **IndexedRF usage**: When does ptxas choose dynamic accumulator addressing  <!-- open-question: open blocked-by "blocker (inferred): needs a Hopper session (sm_90) -- no local part" -->
  over standard register-file encoding?  The mechanism and sm_120 timing are
  now verified, but compiler selection remains unknown.
- How does the descriptor for `HMMA...INDF` select registers? <!-- open-question: open needs descriptor-specific inputs -->
- **Canonical D wait**: whether a `depbar`/write-scoreboard form is the  <!-- open-question: open blocked-by "blocker (inferred): needs a Hopper session (sm_90) -- no local part" -->
  canonical alternative to NOP padding for the unscoreboarded result. The
  H100 compression probe used 24 NOPs and did not measure a lower bound.


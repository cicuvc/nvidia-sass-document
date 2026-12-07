# CUTLASS 87a rescheduling correctness blockers

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** medium  
**Last verified:** 2026-12-07  
**Probe:** [`tests/cutlass_87a_custom_cubin.cu`](../../tests/cutlass_87a_custom_cubin.cu) on RTX 5090 (GB202, sm_120)  
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: runtime equivalence harness plus cuda-gdb and compute-sanitizer traces

## Conclusion

The Machine IR scheduler now produces a 2976-instruction replacement for this
fixture. On RTX 5090 both the protocol-pinned first pass and the conservative
second pass completed 20/20 launches across seven shapes, matching the native
kernel bitwise and passing the CUTLASS host reference. An older schedule still
reproduces the element-2048 mismatch and a separate intermittent hang.

### Single-pair numerical failure

With the entire native kernel intact, change only the PHASECHK stall at
`0x51d0` (i1309) or the branch wait at `0x51e0` (i1310). The two instructions
in native SASS are:

```text
SYNCS.PHASECHK.TRANS64.TRYWAIT P0, [R5+URZ], R4;[1:7:{}:2:0]
@!P0 BRA #label(L_b590);[7:7:{1}:5:0]
```

| PHASECHK stall | BRA req | Result on M256 N128 K256 L1 |
|---:|---|---|
| 2 | {1} | 4/4 bit-exact |
| 1 | {1} | 4/4 mismatch at element 2048 |
| 2 | {} | 4/4 same mismatch |
| 1 | {} | 4/4 same mismatch |
| 5 | {} | 4/4 same mismatch |

Every mismatch was native `0xc3b4` versus replacement `0xc38c`. The older
third-region schedule reproduces that signature 3/3. Restoring the predicate
waits and their claim visibility gaps throughout that region passed 3/3.
Both the correct scoreboard number and its visibility at issue matter at
this site. All QMMA control words remain native in the single-pair experiment.

### Predicate completion and EXIT

At i306, PHASECHK claims SB1 for P0. Its immediate guard consumer i307 must
resolve P0 before either successor. After i307 waits on SB1, the producer's
write event has completed on the path to i2791. The verifier formerly kept
it live and requested another wait at the new PHASECHK. Synthesis can now
place the wait on the guard even if the slow-path mask is pinned empty. The
scheduler tracks this proof from the local SSA definition to its exec use
within one straight-line execution group. Other claims sharing SB1 retain their own obligations.

The address and phase inputs to PHASECHK have been consumed by the time its
predicate result is ready. When rd_sb is off, the solver can protect a later
source overwrite with the predicate writer's completion claim, including an
overwrite *before* the first predicate use. A separately named read claim
still has its own lifetime.

At i541–542, the analogous consumer is `@P0 EXIT`. EXIT is absent from the
dump's `CBU_OPS_WITH_REQ` list. A one-thread probe sets P0 to the opposite
of the known phase-test result and distinguishes fallthrough from exit via
a global store. For each expected polarity, W2/{1} and W5/{1} gave 32/32
correct, while W2/{}, W2/{0} and W1/{1} gave 0/32. The sm120 policy accepts
EXIT as a wait carrier for this execution-predicate dependency. With one
independent W1 MOV between the W2 producer and EXIT, the correct SB gave
32/32 for each polarity. An empty mask and a wrong SB both gave 0/32.
Reproduce with [the EXIT probe](../../tests/asm_construct/probe_sm120_phasechk_guard_wait.py).

### Whole-kernel scheduling and checks

The probe reads the three BRX targets from the fixture's constant table and
checks the lifted instruction words against the ELF. The first pass leaves
all controls free at 2727 instructions. At 249 protocol instructions it pins
native write claims and req masks, preserving native read claims except for
112 disabled read fields on instructions with actual source operands. Those
fields remain available for conservative WAR protection. For example,
hard-pinning rd=7 at i397 (`ARRIVES.LDGSTSBAR [UR17]`) conflicts with a
later ULEA overwrite at i331 via the backedge. The first pass assigns rd=SB1.
Every stall and yield field is solved. The allocator tries jointly coloring the
outstanding claim domains and verifies the result before accepting it. A
conflicting coloring falls back to the existing search. One first-pass solve
took 6.34 s after import on this host.

The second pass keeps those claim assignments and unions the native waits
into the solved wait masks. It recomputes stalls and yield for the augmented
masks. The native masks supply external protocol information that the register
graph lacks. In the earlier reuse-dropping path, with `PYTHONHASHSEED=0`, the
first pass changed 2473 control words. The second added wait bits at 188
instructions and changed 2459 control words relative to native. All
non-control bits matched. Both outputs passed encoded schedule verification.

The harness reinitializes the GEMM workspace and poisons D before launching
the replacement. Each version passed eight runs at (M,N,K,L)=(256,128,256,1)
and two runs each at (256,128,128,1), (256,128,512,1), (256,128,1024,1),
(512,256,512,1), (384,256,256,2), and (512,512,1024,1).

### Reuse-aware rescheduling

The native fixture carries 268 reuse operands on 263 instructions:

| form | native reuse operands |
|---|---:|
| FFMA | 159 |
| FMUL | 33 |
| QMMA | 32 |
| ISETP | 9 |
| SHF | 10 |
| IADD / IADD3 | 15 |
| IMAD | 5 |
| LOP3 | 4 |
| FSETP | 1 |

The independent survey reports zero read-modify-write reuse hazards. The 87a
probe now supports three modes:

- `--reuse off` reproduces the previous behavior and drops reuse while
  scheduling;
- `--reuse preserve` pins and carries all native reuse through both passes;
- `--reuse planned` preserves native reuse and adds safe one-instruction
  producer/consumer pairs from the Machine IR planner.

Reuse pins are kept independently of the protocol scoreboard pins in both
passes. `preserve` left all 268 native operands unchanged. `planned` increased
the final count to 290, adding:

| form/slot | added |
|---|---:|
| ISETP.Ra | 15 |
| FFMA.Rb | 5 |
| IMAD.Ra | 1 |
| FSETP.Ra | 1 |

Both first-pass and final cubins contain 290 reuse operands with zero RMW
hazards. With reuse pinned, both passes changed 2297/2976 controls and added
native protocol waits at 188 instructions.

Runtime results:

- `preserve`: first and final replacement launches passed the main shape with
  bitwise native equality and the CUTLASS reference;
- `planned`: first and final replacement launches passed the main shape;
- planned final passed 8/8 repeated main-shape launches;
- planned final passed `(256,128,128,1)`, `(256,128,512,1)`,
  `(384,256,256,2)`, `(512,256,512,1)`, and `(512,512,1024,1)`;
- compute-sanitizer memcheck reported zero errors for the planned final image.

```bash
PYTHONHASHSEED=0 python3 tests/asm_construct/probe_cutlass_87a_schedule.py \
  /tmp/cutlass_87a_cubins/cutlass_87a.2.sm_120a.cubin /tmp/87a-protocol.cubin \
  --first-pass-output /tmp/87a-first.cubin --reuse planned
CUDA_VISIBLE_DEVICES=GPU-1649e0c9-dd89-4096-0096-67fa384dfb83 \
  /tmp/cutlass_87a_custom_cubin /tmp/87a-protocol.cubin \
  --m=256 --n=128 --k=256 --l=1 --iterations=0
```

### Remaining hang on the older image

Restoring the immediate PHASECHK waits throughout the old reschedule removes
the reproducible numerical failure but leaves occasional timeouts after the
replacement launch was submitted. That image also encoded W1 at i77
`FENCE.VIEW.ASYNC.S` before a matching req at i78. The claim-to-wait check
now covers encoded claims even with an empty register result. The native 87a
kernel has no W1 immediate matching req from these empty-effect producers.
The native i190 `BAR.SYNC.DEFER_BLOCKING` waits on {1,2,3,4}, and the older
schedule dropped those waits. Restoring only i77 W2, only the i190 mask, or
both still produced a timeout in the old PHASECHK-patched image. The identity
of the missing participant at 0x490 remains unresolved.

## Tested kernel

- CUTLASS version: `4.9.0`
- CUTLASS commit: `fec108a57c92430cf2802ca970302ba12fe01e5d`
- Example:
  `examples/87_blackwell_geforce_gemm_blockwise/87a_blackwell_geforce_fp8_bf16_gemm_blockwise.cu`
- Extracted kernel: `cutlass_87a.2.sm_120a.cubin`
- Function size: 2976 SASS instructions
- Main test: `M=256, N=128, K=256, L=1`
- Launch: grid `(1,2,1)`, block `(384,1,1)`, dynamic shared memory `80896`

The runtime harness reuses the example's own types, `initialize()`,
`args_from_options()` and lowered `GemmKernel::Params`.  It runs the statically
linked native kernel first, loads a replacement cubin through the CUDA driver
API, launches it with the same Params/grid/block/shared memory, compares output
bit-for-bit and finally runs the CUTLASS CPU reference.

## Confirmed findings

### 1. BRX target regions must not become CFG sinks

The kernel contains:

```text
LDC R10, c[0x2][R8]
BRX R10 -0x1160
```

The `.nv.constant2` table contains `0x3f30`, `0x2200` and `0x1160`.  Because the
BRX base is `next_pc=0x1160` and the displacement is `-0x1160`, the real target
set is:

```text
0x1160, 0x2200, 0x3f30
```

which maps to instruction indices:

```text
278, 544, 1011
```

Treating an unknown BRX as a CFG sink left a real target block with default W1
control words.  That block executed an ISETP followed immediately by a predicate
BRA, took the stale-predicate path and reached `0x12c0 BPT.TRAP`.

Current fallback behavior connects an untargetable indirect branch to all
in-kernel labels and drains all six scoreboards at the branch.  Exact targets
remain strongly preferred.

### 2. Opaque instructions can still produce ordinary predicates

`SYNCS.PHASECHK` is marked opaque for its caller-owned memory protocol, but it
writes a normal predicate:

```text
SYNCS.PHASECHK.TRANS64 P1, [R9+URZ+0x60], R4;[2:7:{}:2:0]
@!P1 BRA ...
```

The old opaque handling skipped all register hazards, including the P1
scoreboard dependency.  `@!P1 BRA` could therefore consume a stale predicate.
The scheduler now follows real GPR/PRED/UPRED effects of opaque instructions
while continuing to ignore their empty implicit external-memory claims.

### 3. `ARRIVES.LDGSTSBAR` is a valid copy completion channel

This kernel uses:

```text
LDGSTS ...
ARRIVES.LDGSTSBAR.64.ARVCNT [barrier]
SYNCS.PHASECHK ...
LDS ...
```

The generic `copy_protocol` previously accepted only `LDGDEPBAR` as a commit and
reported the later LDS as using an uncommitted copy.  `ARRIVES` is now modeled as
an external copy commit; the mbarrier path completes the copy without assigning
a normal DEPBAR copy scoreboard.

### 4. Historical runtime deadlock

An exact-target full reschedule passed `verify_sass` and encoded all 2976 words,
but did not terminate in normal execution.  After 60-120 seconds, cuda-gdb
showed every resident warp parked or looping with no progress.  Warp 0/1 were
spinning at:

```text
0xae70 SYNCS.PHASECHK.TRANS64.TRYWAIT P0, [R2+URZ+0x90], R3
0xae80 @!P0 NANOSLEEP.SYNCS 0x989680
0xae90 @!P0 SYNCS.PHASECHK.TRANS64 P0, [R2+URZ+0x90], R3
0xaea0 @!P0 BRA 0xae70
```

At the interrupt, `R2=0x400`, so the unresolved object is the shared-memory
mbarrier at `0x490`.  This is a missing completion/incorrect path issue, not a
slow instruction sequence.

### 5. Region isolation

The following controls were measured using a generated schedule made before the
latest PHASECHK predicate fix.  They still narrow the fault to cross-region
interaction rather than arbitrary global corruption:

| scheduled instruction range | native remainder | runtime result |
|---|---|---|
| `0..277` before BRX | all native from 278 | Passed, bit-exact |
| `278..543` first BRX target region | all other controls native | Passed, bit-exact |
| `544..1010` second BRX target region | all other controls native | Passed, bit-exact |
| `278..1010` both regions together | native remainder | deadlock |
| `1011..2975` third BRX target region | native remainder | numerical mismatch |

The third-region mismatch started at output element 2048:

```text
native      0xc3b4
rescheduled 0xc38c
```

This indicates that individually legal local schedules do not compose across
the BRX-controlled warp-specialized control flow.

### 6. Historical static regeneration conflict

After enabling predicate hazards for `SYNCS.PHASECHK`, a new full exact-target
schedule stopped before encoding with:

```text
missing req={SB1} for SYNCS -> SYNCS [('PRED', 0)]
on path (306, 307, 2791)
```

This path crosses the fallback mbarrier spin reached from the branch at 307.
The immediate guard-consumer rule above resolves this conflict.

## Earlier solver performance

V2 `lbatch` scheduling reduced the number of full-map rescans and reached:

```text
reachable instructions: 2017
basic blocks:            223
decisions:              292
edits:                 1000
backtracks:                0
elapsed:              ~395 s
```

With all BRX target labels made reachable conservatively, the CFG expanded to
2924 instructions and 473 blocks.  An exact-target run with partial manual pins
completed in ~533 seconds and 341 decisions.  The solver is progressing, not
deadlocked, but it is still too slow for routine iteration.

`SASS_SCHED_TRACE=1` prints decision/edit/backtrack/depth progress every five
seconds.

## Earlier hypotheses

- Predicate liveness through loops and alternate BRX target regions is not yet
  modeled with the same rigor as GPR scoreboards.
- `SYNCS.PHASECHK` both reads mbarrier state and writes a predicate; treating its
  external wait and predicate result in one scoreboard class may be
  insufficient.
- QMMA issue spacing remains a major difference from ptxas.  Many native QMMA
  controls use W11 or W8, while the generic scheduler often emits W1/W2.
  Tensor-pipeline admission may need its own fixed issue-gap rule.
- LDSM/STSM/shared-memory lifetime and TMA stage barriers may require explicit
  region ownership instead of generic register-only path analysis.
- The third BRX target region's numerical mismatch may be an independent QMMA,
  LDSM, STSM or epilogue synchronization defect.

## Reproduction

Build the harness with the external CUTLASS tree:

```bash
/usr/local/cuda-13.4/bin/nvcc -std=c++17 -O3 -arch=sm_120a \
  --expt-relaxed-constexpr \
  -I/home/cicuvc/cs/projects/cutlass/include \
  -I/home/cicuvc/cs/projects/cutlass/tools/util/include \
  -I/home/cicuvc/cs/projects/cutlass/examples/common \
  -I/home/cicuvc/cs/projects/cutlass/examples/87_blackwell_geforce_gemm_blockwise \
  -DCUTLASS_87A_SOURCE='"/home/cicuvc/cs/projects/cutlass/examples/87_blackwell_geforce_gemm_blockwise/87a_blackwell_geforce_fp8_bf16_gemm_blockwise.cu"' \
  tests/cutlass_87a_custom_cubin.cu -lcuda -o /tmp/cutlass_87a_custom_cubin
```

Run a replacement cubin:

```bash
/tmp/cutlass_87a_custom_cubin replacement.cubin \
  --m=256 --n=128 --k=256 --l=1 --iterations=0
```

## Related scheduler files

- [`assembler/sass_cfg.py`](../../assembler/sass_cfg.py) — BRX targets and CFG drain boundaries
- [`assembler/cfg_schedule.py`](../../assembler/cfg_schedule.py) — scoreboard, predicate and copy-path checks
- [`assembler/pinned_schedule.py`](../../assembler/pinned_schedule.py) — pinned/manual completion search
- [`assembler/targets/sm120/scheduling.json`](../../assembler/targets/sm120/scheduling.json) — supported forms and protocols
- [`notes/sm120/instr/rpcmov.md`](instr/rpcmov.md) — RPC.LO 17-cycle write/read rule

## Open questions

- What exact predicate/mbarrier lifetime must cross a BRX destination boundary?
- Which QMMA/STSM/STSM-TMA ordering produces the third-region numerical mismatch?
- Can the 2924-instruction conservative CFG be scheduled incrementally by region
  with proven scoreboard drain/merge points?
- Which warp-specialized participant is responsible for the unresolved barrier
  at shared address `0x490`?

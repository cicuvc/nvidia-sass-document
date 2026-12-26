# notes/sm120 — RTX Blackwell (sm_100/sm_120) encodings & silicon-verified behaviour

<!-- notes-status -->
**Status:** historical  
**Evidence:** mixed  
**Tier confidence:** medium  
**Last verified:** 2026-09  
**Probe:** not recorded in this note  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: 'silicon-verified' attestation

## Conclusion

This directory collects everything that is **specific to Blackwell** and therefore
does not belong in the sm_90 reference notes:

1. **Blackwell-only instruction encodings** — opcodes/variants that exist in
   sm_120 hardware (and/or the `sm_120` spec dump) but have **no counterpart in the
   sm_90 ISA**, or whose Hopper counterpart is a different mnemonic.
2. **Behaviour verified on Blackwell silicon only** (RTX 5090, GB202) where a real
   sm_90 re-test has not yet confirmed the same result.

Everything here was validated with: CUDA 12.8–13.1 ptxas/nvcc, driver 580.x,
RTX 5090, and the repo's SASS assembler (`assembler/`, arch=sm120) unless stated.

## Contents

| File | Topic |
|---|---|
| `encoding-addressing.md` | SM120 encoding substrate, control-word/stall encoding, `desc[UR]` cache-policy word decode, UTMALDG direct-pointer model, const-bank 0 layout, regcount rule, BSSY/SIMT-stack findings, S2R write-scoreboard requirement |
| `arch/local_memory_backing_va.md` | Silicon-derived local-address → backing-VA transform; warp/SM/CTA layout, SETLMEMBASE switching, and ptxas spill-frame EIATTR metadata |
| `arch/shared_memory_allocator.md` | Shared allocator: 100 KiB/SM pool, 128-byte quantum, 1 KiB static reserved prefix, USETSHMSZ accounting, and fragmentation probes |
| `subcore_compute_conflict.md` | GB202 per-subcore scalar/tensor execution conflicts, forwarding-based ALU topology, and raw NCU math/MIO throttle evidence |
| `fixed_admission_depth.md` | Corrected two-producer fixed scalar admission depths, complete mixed-leaf matrix, B200 comparison, and NCU leaf/throttle cross-check |
| `rf_writeback_conflict.md` | Even/odd 2R1W register-file writeback arbitration and same-subcore collision probes |
| `mio_lsu_xu_topology.md` | MIO/LSU/XU queue locality, LDG address-latch boundary, SM-wide LSU scaling, SHFL placement, throttle/OOO-completion behavior, and RF return paths |
| `adu_topology.md` | GB202 ADU placement after late MIO operand collection; BRX target replay, LDC/BAR classification, predication, and shared-vs-local scaling |
| `cbu_topology.md` | GB202 CBU queues and state paths; ADU-assisted group splitting, convergence fast path, scheduler stalls, effective credits, and cross-queue arbitration |
| [bar_defer_blocking_zh.md](bar_defer_blocking_zh.md) | NCU barrier stall PCs and pipe counts for 97 instruction cases after BAR.SYNC and BAR.SYNC.DEFER_BLOCKING (Chinese) |
| [mem_scbd_zh.md](mem_scbd_zh.md) | sm120 MEM_SCBD and MEM_SCBD_TYPE classification, MIN_WAIT_NEEDED, and two-warp BAR experiments (Chinese) |
| [icache_topology.md](icache_topology.md) | GB202 TPC-wide 64 KiB ICC, 32 sets × 16 ways × 128 B, VA[11:7] index, virtual tags, ~12-target trace buffer and multi-subcore lookup conflicts |
| [Constant caches](../../launchprobe/CMEM_SCOPE_zh.md) | GB202 per-SM IDC/DCC, per-TPC ICC, per-GPC GCC, invalidation scope and [GCC fill and contention measurements](../../launchprobe/IDC_DCC_GCC_zh.md) |
| `indexed_rf_topology.md` | Uniform-indexed GPR addressing (`R[URx]`) for MOV/HMMA: no extra pipe or throughput cost, early committed-URF selector snapshot, and no UDP forwarding |
| `udp_urf_topology.md` | GB202 uniform datapath: one fixed scalar UDP instruction/clock/subcore; 80-entry URF as 20 x 128-bit rows with a measured 1R2W throughput model |
| `gb202_sm_topology.svg` | Whole-SM architecture map synthesized from the frontend, RF, scalar/tensor, MIO, ADU/CBU, LSU/L1TEX, shared-memory, and LDGSTS probes |
| `gb202_compute_pipelines.svg` | One-subcore scalar/tensor pipeline hypothesis: RF collection, INT/FP family admission, specialized bodies, tensor subpipes, forwarding, and RF commit |
| `gb202_compute_pipelines.md` | Textual companion to the compute-pipeline diagram: measured hierarchy, family queue/pipe assignments, forwarding/writeback, and throttle relationships |
| `gsp_issue_rate.md` | GB202 5090 GSP/RM issue-rate values, the `FMLA32` tensor-throttle link established by Ada unlock A/B tests, and the remaining GB202 authenticated override work |
| [scalar_gpr_raw_recheck_zh.md](scalar_gpr_raw_recheck_zh.md) | 5090 标量 GPR 转发复核：59 种结果形式、区分原始 Ra 的输入对照及 36 条持续依赖链 |
| `fixed_pipeline_forwarding_latency_zh.md` | 固定执行管线转发延迟中文总表：各 scalar leaf、predicate、MIO/CBU/R2UR/UDP 边、旁路带宽与 RF commit 建模规则 |
| `fixed_pipeline_issue_to_use_zh.md` | 固定管线持续依赖链的真实 issue-to-use 周期：phase-safe 4-cycle scalar path、WIDE low/high 的 consumer-specific 2/3/4/5/7-cycle 路径、HI operand-specific 4/9-cycle 路径、predicate guard 分流和转发修正规则 |
| `fixed_pipeline_latency_handoff_zh.md` | 固定管线延迟研究暂停交接：已确认参数、探针入口、复现命令、设计陷阱、未完成矩阵和恢复检查清单 |
| `alulite_latency.md` | ALU-Lite GPR/predicate pipeline latency: consumer-specific bypass boundaries, selector-vs-guard predicate paths, and initial cycle-simulator parameters |
| `aluheavy_latency.md` | Complete ALU-Heavy latency matrix: same-leaf and cross-leaf GPR result visibility, predicate loopback, and guard/CBU distribution |
| `fmalite_latency.md` | FMA-Lite latency matrix: FP32 final-value boundaries and early Ra observed by ALU Heavy |
| `fmaheavy_latency.md` | FMA-Heavy latency matrix: early `Ra` payload, split WIDE low/high readiness, multiply `Pu`, and consumer-specific bypasses |
| `fp16_latency.md` | Coupled packed-FP latency: consumer-specific final-result windows, immediate-form `Ra` window, and HADD2.F32 crossing |
| `fp64_redirect_latency.md` | FP64/CLMAD redirected completion: layout-dependent unsafe visibility and the required event/scoreboard simulator model |
| `instr/getlmembase.md` | Silicon semantics of the warp-local backing base and its role in the local-address → device-VA transform |
| `instr/setlmembase.md` | Silicon proof that SETLMEMBASE redirects subsequent LDL/STL backing accesses |
| `instr/uclea.md` | sm120-only arithmetic semantics: fixed ×64 scale plus offset; `constSize` and `UPu` had no observable effect |
| `instr/yield.md` | sm120 runtime forward-progress behavior and the one-shot execution-group handoff boundary |
| `semantic_gaps.md` | Pure-compute instructions whose functional semantics is still unclear (tier A, 25), never verified on sm_120 (tier B, 60) or measured and clear (tier C), with the probe priorities |
| `semantic_gaps_rest.md` | The same three-tier register for the remaining non-graphics instructions (memory, TMA, sync, control, state, scheduling): 95 instructions, 29 unclear, 58 unverified, 8 text-form-only |
| `notes/sm120/l2_slice_probe.md` | Attempts to count L2 slices on GB202; single-L2-backend evidence |

## Per-instruction sm_120 reference (`instr/`)

`instr/` holds **177 notes**: one per compute mnemonic of the sm_120 dump (155), the four
control / local / system mnemonics that share the same thin-note problem (`EXIT`, `KILL`,
`S2R`, `LDTRAM`), the graphics and texture mnemonics (outside the compute documentation
scope, dumped for completeness), and four hand-maintained notes (`uclea`, `yield`,
`setlmembase`, `getlmembase`).

**158 of them are rendered by [`tools/sm120_instr_notes.py`](../../tools/sm120_instr_notes.py)**
as *dump + collected evidence*.  The CLASS list, FORMAT-derived operand shapes, the 128-bit
ENCODING map, PROPERTIES, legal-encoding conditions and pipe membership come from
`sm120.json` (the same text `tools/isa_coverage.py` renders for every other architecture);
in front of that block the note carries:

| section | source |
|---|---|
| `## Semantics` | curated in-place in [`instr/`](instr/) |
| `## Measured behaviour` | curated: the silicon facts recorded in `notes/sm90/instr/<mnem>.md` — mostly measured on the RTX 5090, i.e. sm_120 — plus the sm_120 latency/topology notes, each claim attributed to its host and source section |
| `## sm_90 ↔ sm_120` | computed from the two ISA dumps (added/removed operand shapes and opcodes) |
| `## Where the evidence lives` | computed index: the sm90-side note with its status block, the pipe-level measurement notes, decoders, models, probes and tests |
| `## Measurement status` | whether an sm_120 probe of *this* mnemonic exists, and what that means for the note's own tier |

The fragments are reviewed input, one file per mnemonic — not generated prose:
[`tools/sm120_instr_check.py`](../../tools/sm120_instr_check.py) enforces the section
contract, resolves every link, and requires every quantitative token to appear in a source
the fragment links.  The rendered notes keep `Evidence: spec`: a digest of somebody else's
measurement does not upgrade *this* note's tier, and the note says where the numbers live.

Machine registry of every measurement and the note that holds it:
[`measurements_index.md`](measurements_index.md) (`tools/sm120_measurements_index.py`).
The authoritative copy of each number stays in the note that produced it; the instruction
notes quote the decodable consequence with host + link, so a reader does not have to leave
the architecture to find out what the instruction does.

## Blackwell-only instructions referenced from these notes

| Mnemonic | Where documented | sm_90 relationship |
|---|---|---|
| QMMA / QMMA.SF / MXQMMA / OMMA | `instr/qmma.md`, `instr/mxqmma.md`, `instr/omma.md` (encodings) + `notes/sm90/arch/hmma_fda_model.md` §QMMA.SF, `tests/asm_construct/test_qmma*.py` (semantics, srcFmt enum E4M3/E3M4/E2M3/E5M2/E3M2/E2M1) | none — Hopper uses QGMMA/WGMMA |
| Uniform FP/convert/compare stack: `UFADD UFFMA UFMUL UFMNMX UFSEL UFSET UFSETP UFRND UF2F UF2I UF2IP UFHADD UFHFMA UI2F UI2I UI2IP UI2FP UIABS UIMNMX UVIADD UVIMNMX CS2UR` | `instr/<mnem>.md` | absent from the sm_90 dump — the sm_90 uniform ALU has no FP half |
| `UGETNEXTWORKID` | `instr/ugetnextworkid.md` | absent from the sm_90 dump |
| `UMEMSETS`, `UVIRTCOUNT` | `instr/umemsets.md`, `instr/uvirtcount.md` | absent from the sm_90 dump |
| Tensor-map helper contract (`cuTensorMap*` → 128-byte descriptor) | `notes/sm90/arch/cutensormap.md`, `tests/asm_construct/test_tmap_helper.py` | TMA descriptors exist on sm90 via UTMALDG/UTMASTG, but the helper bit-patterns recorded were probed on sm_120 |
| F2FP extra destination formats `.E2M1` / MXFP4 PACK_AB_MERGE_C nibble packing | `instr/f2fp.md` + `notes/sm90/instr/f2fp.md` "runs on sm120 hardware" rows | absent from the sm_90 spec dump — do not list them as sm_90 variants |
| CCTL.LDCU.IV.DEEP + UTMACCTL.IV pairing | `instr/cctl.md`, `instr/utmacctl.md` + `notes/sm90/instr/cctl.md` (empirically RTX 5090) | cctl/utmacctl exist on sm_90; this specific IV.DEEP pairing observed only on Blackwell |

## Silicon-only-on-Blackwell claims awaiting a real sm_90 verdict

Consolidated per-instruction register: see **`silver-status.md`**.
Rationale and run matrix: `notes/sm90/arch/sm90_resilver_audit.md`.
Section-level inventory of sm120 evidence still living under `notes/sm90/`:
[`notes/sm90/SM120_EVIDENCE.md`](../sm90/SM120_EVIDENCE.md), with machine-readable
line locations in [`notes/sm90/sm120_evidence.json`](../sm90/sm120_evidence.json).
Regenerate both with `python3 tools/sm90_evidence_inventory.py --write`.

Rules of thumb for what stays in `notes/sm90/…` vs moves here:

- The concrete semantic claim has only been measured on sm120 → keep the
  authoritative note here, even when the mnemonic also exists on sm90.
- Both sm90 and sm120 have independent silicon evidence → keep one
  architecture-specific note in each directory, linked to its counterpart.
- A cross-architecture synthesis with no single target ISA belongs in a
  top-level `notes/*.md` document instead of an architecture subtree.

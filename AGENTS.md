# AGENTS.md

## What this repo is
Reverse-engineering repo built around two nvdisasm-dumped ISA description files for the **Hopper (sm_90)** SASS instruction set. There is no build/test/lint — do not look for a package manager, CI, or entrypoints. The work is *reading and interpreting* these files to reconstruct how to decode SASS instructions (encoding, functional-unit grouping, latencies) and writing per-instruction reference docs. Tooling (`tools/`) + research notes (`notes/`) sit on top of the raw dumps.

- `sm_90_instructions.txt` (~159k lines) — full instruction/encoding spec.
- `sm_90_latencies.txt` (~441 lines) — pipe grouping, scoreboard/latency tables.

Both are grep-first: never `Read` them whole. Use `grep -n` to locate a section, then read a bounded window.

### Current state
- **197/207** compute instructions documented (notes + decoder + test kernel). Only `F2FP` and `RTT` remain unchecked.
- **1329 notes** (`notes/`, 1.58M words) — per-architecture compute-instruction references in `notes/sm<NN>/instr/` (sm70 63, sm75 99, sm80 107, sm89 112, sm90 207, sm100 169, sm103 163, sm107 160, sm120 158) plus the cross-cutting notes under `notes/sm<NN>/arch/` and 4 top-level docs. Counts and per-note status are **generated**; read `notes/AUDIT_BASELINE.md` or run `python3 tools/notes_audit.py`.
- **109 decoders** (`tools/decode_*.py`) — one per documented instruction, each validated against real cuobjdump vectors.
- **177 CUDA kernels** (`tests/*.cu`) + **87 assembler/round-trip tests** (`tests/asm_construct/test_*.py`) that build SASS by hand, load it through `assembler/`, and run it on a GPU.
- **158 sm_120 instruction notes carry the collected evidence**, not just the dump: each is rendered by `tools/sm120_instr_notes.py` from `sm120.json` **plus** a curated fragment in `notes/sm120/instr_src/` (semantics + measured behaviour, sourced from the `notes/sm90/` references and the sm_120 latency/topology notes), **plus** a computed `sm_90 ↔ sm_120` diff and evidence map; `tools/sm120_instr_check.py` validates the fragments.
- **127 tool scripts** total in `tools/` (incl. `parse_sm90.py`, `query_sm90.py`, decoders, `hmma_model.py`, the sm_120 note renderer/checker, shared libs).

### Current work
The repo now also ships a **working SASS assembler + GPU runner** (`assembler/`,
see `ASSEMBLER_MANUAL.md`) and a bit-accurate tensor-core fp16/bf16/fp8
reference model (`tools/hmma_model.py`).  Tests build kernels as SASS text,
assemble to cubin, and run them (HMMA/QMMA tensor-core, LDG/STG, cp.async,
memory model probes).

`viewer/` is a Vue 3 + Vite static instruction browser.  `npm run dev` and
`npm run build` invoke `tools/build_viewer_data.py`, which compiles
`sm*.json` + Markdown notes into a compact manifest and lazy-loaded
per-instruction JSON.  It is hash-routed for static hosting; raw ISA JSON is
never served wholesale.

## Tooling (`tools/`)
A stdlib-only extractor turns the spec into a queryable JSON DB — prefer it over ad-hoc `grep`/manual parsing for structured lookups.
- `python3 tools/parse_sm90.py` — parses both `.txt` files -> `sm90.json` (~21 MB, gitignore-worthy/regenerable). Has a built-in validation gate; a clean run prints `validation OK` with counts: **1589 variants** (1168 `CLASS` + 421 `ALTERNATE CLASS`), **238 mnemonics**, 414 enums, 84 tables, 2309 FUNIT fields, 277 pipe entries.
- `python3 tools/query_sm90.py <cmd>` — query `sm90.json`. Commands: `mnem <NAME>`, `class <name> [-v]`, `opcode <hex|0b|int>`, `layout <class>` (128-bit field map), `fields <regex>`, `enum <Name>`, `table <Name>`, `pipe <MNEMONIC>`, `stats`.
- Regenerate `sm90.json` after any parser change; trust the validation gate (asserts opcode presence + bit ranges ⊆[0,127] + width==Σ span per field).

Parser gotchas already handled (don't reintroduce): sub-section keywords and even the next `CLASS` can be **glued after `;` with no newline** (`;OPCODES`, `ENCODING!..._unused`, `;CLASS "..."`); multiple `BITS_` statements may share one physical line; field names can contain digits, so bit-pairs are consumed until their count equals the declared width; `imad_pseudo_*` classes carry a `REMAP "..."` directive instead of `BITS_` (no opcode field — expected).

## Assembler (`assembler/`)
A hand-written SASS → cubin toolchain targeting **sm_120** (regenerated `sm120.json`), plus a CTypes CUDA runner and a scoreboard dependency checker.  Full syntax and feature list: **`ASSEMBLER_MANUAL.md`** (read it before writing SASS-by-hand tests).  Cubin ELF 格式(段结构/EIATTR 编码/加载器硬性要求)的完整规范: **`notes/CUBIN_STRUCTURE.md`**.

Key entry points (`from assembler import ...`):
- `assemble(source, kernel_name="", check_deps=True, strict_deps=False) -> bytes` (cubin)
- `assemble_kernel(source, ...) -> AssembleResult` (also `.encoded` = list of `(lo64,hi64)`, `.params`)
- `assemble_flat(source) -> list[(lo64,hi64)]` — encode only, for decoder/round-trip tests
- `CudaModule(cubin)` — `launch(func, grid, block, args)`, `devmem_alloc/free`, `device_read/write`, `synchronize`; drives the GPU without nvcc at runtime

Source dialect essentials (see §3–§4 of the manual):
- Kernel: `#fn name(p1<4>, p2<8>) { ... }`; `<size>` is the parameter's byte
  width (pointer = 8, tensor map = 128), NOT the buffer size a pointer points
  at; `#param(name)` → `c[0x0][0x380+off]`; `#spec_const(SLOT_DEFAULT_CDESC)`
  → `c[0x0][0x358]` (default global cache descriptor); `#pragma NAME(value)`
  sets `MAXREG_COUNT`/`SHARED`/`SHADER_TYPE`/`MBARRIER_*`; labels via
  `#def_label(name)` + `#label(name)`.
- Scheduling bracket `[wr:rd:{req}:stall:yield[:batch_t]]` on every line; scoreboards are SB0–SB5 (7 = none, 6 rejected).
- **Cross-barrier waits MUST go in `{req}`, not `rd`** (probe-verified the hard way, sassdbg probe3): `rd=2` on a MOV32I did NOT wait (CALL target from LDC → 718 INVALID_PC), `rd=1` on an STG.64 did NOT wait the LDC address pair (garbage → 700); the same waits via `{2}`/`{0,1}` work. LDC/LDCU/LDG are variable-latency — the first consumer of ANY result register (incl. the UR4/UR5 desc pair) must wait its barrier via req; stall cycles do NOT cover it. (Re-claiming an already-used barrier (e.g. RPCMOV `wr=0` on top of LDCU's) lets one `req={0}` cover all outstanding claims on it.
- **S2R SR_CTAID.X is a SLOW scoreboarded read** (probe: /tmp bisect, m3c bring-up): nvcc claims a barrier on it and the consumer waits via req (`S2R R7, SR_CTAID.X;[0:7:{}:7:0]` … `IMAD …;[7:7:{0}:4:1]`).  Stall cycles alone need ≥8 NOPs (~100+ cyc) to be safe; a stall-5 consumer reads PER-LANE GARBAGE (launch residue), and different consumers in adjacent instructions can disagree.  Waiting the claimed barrier via `{req}` is exact even at zero padding.  SR_TID.X is fast (stall 5 suffices).  Local memory addressing gotcha re-confirmed during the same bring-up: `STL/LDL [RZ+imm]` must target ≥ LMEMHIOFF (0xfff9c0) — address 0 faults 700; and when fixing a 64-bit address by hand, add offsets to the LOW register of the pair.
- **64/128-bit operands MUST be explicit register groups** `{Ra,Rb}`/`{Ra,Rb,Rc,Rd}` (cuobjdump prints the scalar shorthand; the assembler source requires groups — this is the #1 gotcha).
- `LDCU` is the sm_120 name of `ULDC`.
- HMMA/QMMA results are NOT scoreboarded (COUPLED_EMULATABLE): pad **≥16 NOP** before reading `Rd` (fewer can fault 0x715).
- QMMA srcFmt enum (probed): `E4M3=0, E3M4=1, E2M3=2, E5M2=4, E3M2=5, E2M1=6`.
- `CudaModule.launch` packs pointer args as 8 bytes and `bytes` args (tensor
  maps) at their full size; param sizes are read from the cubin's KPARAM.
- **cuobjdump -elf requires `.debug_frame` at section index 4** (immediately
  after `.symtab`, mirroring every nvcc cubin): missing or at any other index
  → `cuobjdump fatal : Invalid ELF` (while the driver, `cuobjdump -sass` and
  nvdisasm all accept the file).  Content is never parsed (a zero stub
  passes); the builder emits the genuine template from `minimal.cubin`.
  `.rela.debug_frame` and program headers are NOT required.

Running tests: `python3 tools/run_tests.py [-j N]` (parallel processes; timing/descriptor-sensitive tests run serially — see `TIMING_SENSITIVE` in run_tests.py).  When adding a GPU test prefer independent buffers/streams; keep `test_cache_desc`-style per-stream state out of the parallel batch.

## Dynamic SASS instrumentation (`sassdbg/`)
Runtime SASS tracing/debugging built on the assembler. Grows out of `sassdbg/poc_code_patch.cu`
(device-side code patching) + the finding that **`CCTL.I.IVALL` invalidates the
non-coherent icache**, making re-patching of already-executed code work
(without it, stores land in memory but the SM keeps executing the stale line —
even across kernel launches).  Host `cudaMemcpy` cannot touch code VAs
("invalid argument"); patch via a device patcher kernel.  Static anchor trick:
put `asm("pmevent 0")` in a CUDA kernel → `PMTRIG` instruction → 16-byte
pattern-match in the cubin → replace with any assembled instruction.

- `sassdbg/instrument.py` — `instrument(source, undo=...)`: parses an
  assembler-dialect kernel, matches every instruction with `SassMatcher`, and
  emits a **write-set-only** trace (dest GPRs with width from `IDEST_SIZE`,
  P2R predicate snapshots, UR dests via `MOV R,UR`, MEM records with
  address+data, optional pre-store MEMOLD old-value loads for reverse
  execution).  Tracer registers R240–R253 + UR60/61 are reserved (kernel
  using them is rejected); **LDG rejects Rd ≥ R254** (window rule).
  Tracer STGs use bracket `[7:7:{0..5}:8:0]` — claiming rd=SB1 like the test
  kernels do causes anti-dep/divergent-retarget hazards with the interleaved
  record traffic.  Trace = fixed 32-byte records (STEP/REG/PRED/UREG/MEM/
  MEMOLD), per-thread 1 MiB region, running offset counter (loop-safe).
- `sassdbg/tracer.py` — runner + decoder + diff printer:
  `python3 -m sassdbg.tracer kernel.sass [--block N] [--no-undo] [--dump-source]`,
  `--demo` for a built-in kernel.  Launch is grid=(1,) 1-D only for now.
- `sassdbg/lift.py` — **M2**: cuobjdump→dialect lifter.
  `python3 -m sassdbg.lift x.cubin [--func F] [--roundtrip]` dumps dialect
  source (scheduling brackets decoded from the raw control bits); the
  `#fn` header carries the real param signature read from the cubin's
  per-function `.nv.info.<func>` KPARAM ELF records.  `--roundtrip`
  re-assembles and byte-compares against the original text section — the
  full tests/*.cu corpus (153 nvcc sm_120 cubins) round-trips exactly.
  `normalize_source()` runs the repair loop that rewrites cuobjdump
  spellings the dialect rejects (bare base reg of a 64/128-bit operand →
  explicit `{Ra,Rb}` group, integral float immediates → `0f...`).
  `python3 -m sassdbg.tracer x.cubin --func F` lifts + instruments + runs
  an arbitrary cubin kernel end-to-end (auto-args: 8-byte params get a
  64 KiB scratch buffer, scalars 0).  Smoke test:
  `tests/asm_construct/test_sassdbg_m2.py` (+ `tests/m2_smoke.{cu,cubin}`).

Roadmap: M3 (runtime breakpoints via device-side patching — DONE,
`patch.py` + probe findings below); M4 = single-step / reverse
execution from MEMOLD undo records.

M3 probe findings (`sassdbg/probe_patch.py`, all experiments pass):
- **cuModuleLoadData / first cuLaunchKernel of a module BLOCKS while
  another kernel spins on-device** (lazy-load path).  Warm up every tool
  kernel (launch once + stream_sync) BEFORE launching a spinning target.
- Host↔device control uses device memory + cuMemcpy polling (~10-20µs);
  `cuMemAllocManaged` fails with 201 under the driver API here, and
  device-side STG to cuMemAllocHost memory faults 700 via the default
  cache descriptor.  `cuCtxSynchronize` waits for ALL kernels — never
  call it while a target is parked (use `stream_query`/`stream_sync`).
- **CCTL.I.IVALL is SM-LOCAL** (no GPU scope exists in the spec: COP =
  IVALL/IVALLP/WBALL/WBALLP only).  A patcher-side invalidate reaches
  the target only if both CTAs coincidentally share an SM.  Reliable
  mechanism = TARGET-side invalidation: debugger prologue reports its
  code base via `LEPC` (= own instruction VA; kernel base = LEPC −
  index*16, verified against the assembled encoding via an LDG
  readback kernel), parks at a start gate, then runs IVALL once after
  release — any patch stored while parked is visible on first fetch.
- **IVALL races in-flight fills**: a lone `CCTL.I.IVALL; BRA target`
  can still deliver one stale execution of the target line (the fill
  is discarded from the icache, so exactly one stale iteration).
  Hardened prologue = `IVALL; NOP×32 (stall 8); IVALL; BRA` → 30/30
  reliable.  Resume paths are safe unhardened when no fill of the
  restored line can be in flight (parked warp nowhere near the line).
- **RETRACTED — "tight loops defeat IVALL"**: the original 4096-iteration
  `probe_patch.py` target often finished before the asynchronous patcher was
  admitted, falsely producing zero transitions.  With 262144 iterations,
  every valid GB202, B200, and H100 sample sees the replacement under
  per-iteration `CCTL.I.IVALL`.  The stronger frozen-warp M11a probe agrees:
  on GB202 no IVALL kept the old word in 29/30 reruns (one uncontrolled fresh
  fetch), while one IVALL with zero NOPs gave the new word 30/30; Modal H100
  gave 29/29 valid stale controls and 30/30 fresh IVALL samples.  GB202 still
  has a counter-visible ~12-entry target/trace structure, but it is not an
  IVALL-resistant loop buffer.  H100 counter-visible capacity remains unknown
  because Modal has no NCU.
- **H100 ICC timing topology** (`notes/sm90/arch/h100_icache_loop_replay.md`):
  nominal 128 KiB shared per SM, 128B lines, with a conflict-free sequential
  boundary through 127 KiB.  Best shared-cache model is 64 sets x 16 ways.
  Address-controlled JMP rings additionally expose a 32 KiB-equivalent
  target/fetch level (2-KiB equal-index period, 16-way-like, 128B granularity)
  replicated/partitioned across independent subcore streams; same-subcore
  scheduler contention prevents deciding per-subcore versus per-warp ownership.
- **B200 has the same partitioned frontend level**: one 16-line same-index
  ring costs 30.827 cycles/visit; two different-subcore rings cost 30.831 each
  at 2x aggregate throughput; four cost 30.870--30.877 each at 4x.  Thus its
  2-KiB-period, 16-way-like, 128B-granularity structure is also per-subcore/
  stream, in front of the separately established shared 32 KiB main ICC.
- **M3v2: slot-less breakpoints via CALL.ABS + RPCMOV**
  (superseded by M3v3 below; probes: `sassdbg/probe_callheap2.py` =
  user's, `probe_callheap3.py`):
  the site word is overwritten with the CONSTANT word
  `CALL.ABS.NOINC PT, {R252,R253}, 0x0` (prologue preloads R252/253 with
  the handler VA from ctrl+0x20).  The breakpoint HANDLER is
  **heap-resident** — plain devmem written by host cuMemcpy; the GPU
  fetches/executes SASS from device memory with no icache ceremony.
  Handler entry: `RPCMOV.32 R248/249, Rpc.LO/HI` → **RPC = VA of the
  CALL instruction itself** = the breakpoint identity (no slots, no hit
  ids, no per-site relocation).  It saves the kernel's PR (P2R→ctrl+0x18),
  reports the site VA (ctrl+0x10), and spins on a GENERATION counter
  (ctrl+0x08; a shared one-shot flag + self-reset races — a generation
  compare never does).  Resume = restore site word + clear hit + bump
  gen; the handler restores PR (LDG→R2P stall-13), runs the hardened
  IVALL; NOP×32; IVALL, and `RET.ABS.NODEC PT, {R248,R249}, 0x0` back to
  the SITE — re-executing the restored original instruction.  The RET
  target lives in registers and the site line is cold (warp was parked
  in the heap) → no hot-line patch race at all.
  - **CALL/RET truth** (probe3 matrix): `CALL_DEPTH.INC`/`RET_DEPTH.DEC`
    only maintain a hardware call-depth counter — the jump target is
    ALWAYS `Ra + disp` (**disp in bytes**); nested INC/DEC with correct
    register VAs works at depth 2; `RET.DEC RZ` faults 700.  `CALL.REL`
    never writes RPC (RPCMOV reads indeterminate); `CALL.ABS` does.
    `CALL.ABS` immediate form (field = VA>>2, encoding verified) faults
    jumping anywhere — use the register form.  Divergent CALL.ABS works
    (each group gets its own RPC).  See notes/sm90/instr/{call,ret,rpcmov}.md.
  - The patch word is deliberately UNCONDITIONAL (@PT): a breakpoint
    fires when execution REACHES the site, pre-predicate; the stepper's
    arm-the-successors model depends on it (a predicate-preserving patch
    silently skips a predicated-off `@P0 BRA` site and the kernel runs
    to completion instead of hitting the fall-through bp).
  - **BRX is the RELATIVE twin** of JMX (target = next_pc + Ra + off —
    Ra kernel-relative; absolute VA faults 700).  notes/{brx,jmx}.md.
- **M3v3 (current): multi-warp breakpoints via per-warp blobs**
  (probe `sassdbg/probe_mwarp.py`, E2E
  `tests/asm_construct/test_sassdbg_m3w.py`):
  - Patch word = CONSTANT `CALL.ABS.NOINC PT, {R252,R253}, 0x80000` —
    R252/253 = the PER-WARP blob base, so one word serves all sites and
    all warps.  Kernel reservation dropped to **R252/R253 only** (v2
    needed R246–R253 + UR60/61).
  - Per-warp blob (1 MiB devmem, warpid = SR_CTAID.X*ctawarps +
    SR_TID.X>>5, ctawarps passed via ctrl+0x28; multi-CTA supported,
    E2E `tests/asm_construct/test_sassdbg_m3c.py` = 2 CTAs x 2 warps;
    **HARD constraint: all CTAs must be CO-RESIDENT** — parked warps
    never exit, so a grid exceeding resident capacity deadlocks at the
    gate; LMB verified per-warp even across CTAs by
    `sassdbg/probe_lmbshare.py`):
    [0,0x20000) local backing / [0x40000,...) comms (gen + hit VA) /
    [0x80000,...) handler code.  The prologue runs **SETLMEMBASE once,
    permanently** — the blob doubles as the warp's local backing, so the
    handler spills/restores R246–R251 + PR with `STL/LDL [RZ+uImm24]`
    (zero scratch register needed — breaks the "need a register to save
    a register" bootstrap).  Comms are **desc-less**
    `STG/LDG.E.STRONG.GPU [{R252,R253}+COMMS+k]` (URs freed).
  - The handler returns through a **self-constructed
    `RET.ABS.NODEC RZ, imm`**: RPCMOV → site VA → bit-surgery compose
    (imm = va>>2, SCALE 4: field[7:0]→lo[23:16], [37:8]→lo[63:34],
    [55:38]→hi[17:0]; `compose_ret_word()` in patch.py) → STG.E.128
    over the handler's OWN last line → hardened IVALL covers the fetch.
    NOTE: CALL.ABS imm form faults 700 (probe3 P4) but RET imm form
    WORKS (probe P6b).  When validating via the assembler pass the BYTE
    address (it does the /4); self-modifying code must >>2 itself.
  - **SETLMEMBASE has a settling latency**: local accesses in the first
    ~10s of cycles after it are flaky (lane-split LMB views, 700s on
    never-device-written addrs).  The prologue's gate spin provides the
    settling window — never let the first local access be time-critical
    or a host-data read.  STL/LDL `[RZ+uImm24]` reach only the low
    0x640 dwords of the local window (LMEMHIOFF+0x640 crosses 2^24);
    deeper frames need register-based local addressing.
  - Host: `Debugger(src, max_warps=N)`; `wait_hit()` sets `bp.warp`;
    `resume(bp)` bumps the generation of exactly the warps parked at
    that site (one resume releases a multi-warp pile-up at one site).
    M2/M3/M4/M5 tests + full serial regression all pass (127/128, the
    one failure = known test_uimad self-bug — since fixed: its REF table
    skipped the duplicated plain-LO encoding (6 source lines vs 5 REF
    entries) and its plain-UIMAD==HI expectation contradicted the file's
    own header note; both corrected, test now passes clean).
- `sassdbg/patch.py` — M3v3 host API: `inject_debugger(source, max_bps)`
  (prologue: LEPC base report at inst 1 + per-warp blob setup + gate +
  hardened IVALL, reserves R252/R253 only; extra `dbgctrl<8>` param),
  `Patcher` (warm-up launch mandatory — host cuMemcpy cannot
  write module code space), `Debugger`: `launch(args, grid, block)`
  (parks at the gate), `arm(orig_inst_index)` / `disarm` / `wait_hit`
  (maps site VA → bp) / `resume` / `wait_done` (stream_query-based;
  never cuCtxSynchronize while parked).  Resume consumes the bp (re-arm
  to break again).  E2E: `tests/asm_construct/test_sassdbg_m3.py` (5/5),
  `test_sassdbg_m3w.py` (2-warp, 3/3).

M4 (`sassdbg/wtrace.py` + `sassdbg/reverse.py`) — warp-level trace +
forward/backward state replay.  DONE: instrumenter, decoder, reverse
engine, E2E test (`tests/asm_construct/test_sassdbg_m4.py`, divergent
if/else kernel: forward replay == device ground truth, step_back to any
point, partial-replay equivalence).

- Warp-unit records: one record = 32 lane values contiguous (one
  coalesced STG per lane); every record starts with a 32-lane TAG
  subblock (`0x5A000000|kind<<16|aux`; predicated-off lanes leave zeros).
  Four sections per warp region (MAIN/SGPR/PRED/UP, sizes in wtrace.py),
  section header word = claim counter, data from section_base+0x80.
  STEP carries BMOV MACTIVE; REG aux = `reg|nlog2<<8`; MEM/MEMOLD =
  tag + addr(8B/lane) + data(size/lane); UREG adds an idx subblock.
- **Divergence-safe allocation**: per-lane register counters CANNOT
  survive divergence (split groups' counters drift; REDUX.MAX at a
  reconvergence point only reconciles the group with itself — observed:
  both branch bodies' records lost to overlapping writes).  Instead each
  instrumented instruction CLAIMS its frame bytes per section with a
  single-lane atomic RMW + broadcast:
  `P2R save; BMOV MACTIVE; FLO.U32 (bfind = MSB set bit);
  ISETP.EQ P6 vs laneid; @P6 ATOMG.E.ADD.STRONG.GPU; SHFL.IDX broadcast;
  R2P restore`.  Claim order == issue order across groups, so the STEP
  stream is the control-flow history (reverse PC chain = stream walked
  backwards; a divergent if/else shows both bodies + the join steps once
  per group with complementary masks).
 - Claim-phase gotchas (all verified): ISETP with stall 13 REQUIRES
   yield=1 (`[7:7:{3}:13:1]`; `:13:0` trips the opex
   batch_t/usched_info illegal-encoding table — assemble_flat does NOT
   catch it, only full `assemble`); FLO.U32 = bfind (MSB index);
   SHFL.IDX form `SHFL.IDX PT, Rd, Ra, Rsrc_lane, Rbound` claims its own
   wr SB (per-section SB assignment main=4/sgpr=3/pred=2/up=1 to avoid
   double-claim); ATOMG result lands on wr=SB5; 64-bit dest pairs must be
   EVEN-aligned (MISALIGNED_REG_ERROR) — `{R233,R234}` is illegal.
   **depcheck is ON for all sassdbg-generated code** (patch.py, cli.py
   assemble with check_deps=True; default-on in assemble already); it
   caught two real wtrace bugs, now fixed: the head's per-warp region
   IMAD.WIDE now req-waits the `__trace` LDC (`{1}`), and the claim
   phase's BMOV MACTIVE claims SB2 with FLO.U32 req-waiting it (`{2}`) —
   BMOV is variable-latency, its result was previously unscoreboarded.
- Tracer registers R224-R245 + UR59/60/61 (M3v3 debugger reserves only
  R252/R253 — its handler scratch R246-R251 is spill-restored via local;
  disjoint by design).  `instrument_warp(source, undo=True)` appends the
  `__trace<8>` param; grid=(1,) only; host must zero the region (claim
  counters start at 0).
- `reverse.py`: `WarpReplay(sidecar_json, trace_bytes, warp=0)` —
  parses sections (4B-resync tag scan, tolerant of zero gaps), merges
  aux-section records into per-STEP frames by idx (stream order matches
  execution order per group), `replay(n_frames=None, state=None)`
  (resumable), `step_back(state)` (REG/PR/UR/UPR from value-history
  stacks; MEM from the paired MEMOLD old-bytes — undoing the first
  traced store restores the host-written pre-kernel image; ATOM/RED
  without MEMOLD: the restored Rd IS the old memory value, so REG undos
  run before MEM undos within a frame).

M5 (`sassdbg/stepper.py`) — source-level single-stepping + reverse
from a breakpoint.  DONE: CFG/next_pcs static analysis, Stepper,
wtrace+debugger composition, E2E test
(`tests/asm_construct/test_sassdbg_m5.py`).

- `Cfg(source)`: original-source instruction indices; `next_pcs(idx)`
  = fall-through (+ label target for predicated BRA; BSSY falls through;
  BSYNC → matching BSSY target via nested stack scan; EXIT/RET/KILL →
  none; BRX/JMX/CALL raise — dynamic targets).
- `Stepper`: park at bp → arm ALL of next_pcs (safe while parked) →
  resume → whichever slot hits is the path taken → disarm the losers.
  The hit sequence IS the executed path (verified: exact 26-step path
  through a 5-iteration loop, correct result).  Self-edge steps arm
  after resume (best effort — resume restores the site word).
- **Multi-warp (M3v3)**: `Stepper(..., max_warps=N)` +
  `run_to_entry_all()` / `step_all(state)` / `run_all(state)` drive
  every parked warp in lockstep: union-arm successors → resume all
  current bps (one resume releases a same-site pile-up) → deferred-arm
  successors that coincide with a parked site → collect each warp's
  next hit (`bp.warp`) → disarm untaken sites.  Boundary invariant:
  armed sites == parked sites.  Per-warp paths in `st.paths[w]`.
  A warp MAY re-park at its current site if another warp's successor
  re-armed it before its refetch — a harmless duplicate step (the
  original instruction still executes exactly once, one step later).
  E2E: `tests/asm_construct/test_sassdbg_m5w.py` (2-warp divergent
  if/else, exact per-warp paths, 3/3 repeat runs).
- **Two M3 latent bugs found & fixed by M5** (M3 never saw them: it
  resumed within ~1 ms and m2_smoke left P0=0):
  1. The slot spin's `ISETP` (stall 4) feeding `@!P0 BRA` hit the
     ISETP→BRA CBU predicate-forwarding floor (needs stall ≥13, and
     yield=1 — `:13:0` trips the opex table): a stale P0=1 (left by the
     gate) made the first spin iteration FALL THROUGH to a JMX to an
     unwritten return VA (=0) → error 700 within milliseconds of
     parking.  Fixed: slot+gate ISETPs now `[7:7:{5}:13:1]`.
  2. **The slot clobbered the kernel's P0**: the spin ISETP leaves
     P0=(release!=0)=1, so a resumed kernel branch on P0 took the wrong
     path (observed: loop ran one extra iteration).  Fixed: slots
     save/restore the full PR file through the ctrl buffer (P2R→STG on
     entry, LDG→R2P stall-13 before the JMX; per-slot word at
     ctrl+0x20+4*max_bps+4*slot).  The gate's ISETP still leaves P0=1 at
     kernel entry (predicates are architecturally 0 there; harmless in
     practice — documented).
  3. Hit id is now the SLOT number (slots recycle; the global bp id
     counter outgrew them → "unknown hit id" once slot 0 recycled to
     bp id 33).  `wait_hit` maps slot→armed bp.
     (All three are v1-slot history: M3v2's CALL+RPCMOV heap handler
     has no slots and no hit ids — the site VA IS the identity — but
     the PR save/restore and ISETP stall-13-yield-1 lessons carry over
     to the handler.)
 - Reverse-from-bp composition: `Debugger(instrument_warp(src).source,
   allow_cdesc_urs=True)` (accepted for API compat; v3 touches NO uniform
   registers, so wtrace's UR60/61 cdesc usage composes freely).
   wtrace R224-R245 vs debugger R252/R253 are disjoint by design (the
   v3 handler's R246-R251 scratch is spill-restored via local).  The
  bp-replaced instruction's post-records never emit, so
  `WarpReplay.replay()` lands on pc=bp step with pre-instruction state;
  step_back walks backwards (pc=N semantics: frames 0..N applied).
- Hand-scheduled kernel gotcha (test kernels, not the tools): ALU→ALU
  chains need the house-style `[7:7:{}:5:1]` brackets — stall 4 lets the
  consumer read launch residue (0x3F800000 high bits observed).

M6 (`sassdbg/cli.py`) — interactive CLI frontend (cmd.Cmd REPL,
scriptable via stdin).  DONE: E2E smoke
`tests/asm_construct/test_sassdbg_m6.py`.

- `python3 -m sassdbg.cli --sass k.sass | --cubin x.cubin [--func F]
  [--grid G] [--block B] [--max-warps N] [--trace]` — auto-args (8-byte
  params get a zeroed 64 KiB scratch buffer, scalars zero-filled;
  `--trace` appends the wtrace region).  Launches parked at the gate.
- Commands: `b N`/`d N` (arm/disarm, ORIGINAL-source instruction
  numbering — with --trace the CLI maps through the wtrace scaffolding
  internally), `info b`, `r` (run_to_entry_all), `c` (resume all parked,
  wait next hit), `s` (step_all lockstep), `w`, `p [w]` (per-warp
  paths), `l [N]`, `back [w]` / `regs w lane Rx` (--trace reverse via
  WarpReplay; updated on warp-0 hits), `dump w [lane] Rx…` /
  `set w [lane] Rx val` / `exec w <sass line>` (M7 injection on a
  PARKED warp), `q` (resumes anything parked so the kernel can
  finish).
- Limitations: don't mix manual `b` with `s` (step_all manages its own
  armed set; arming an already-armed site raises); a bp is CONSUMED on
  resume; --trace is single-CTA (wtrace region index = tid>>5, no
  CTAID) and reverse replay is single-warp.

M7 (patch.py `exec_cmd`/`dump_regs`/`set_reg` + CLI `dump`/`set`/`exec`)
— on-demand command injection at a breakpoint: dump/set ANY register of
a PARKED warp (per-lane), probe architectural state, repeatable until
resume.  DONE: E2E `tests/asm_construct/test_sassdbg_m7.py` (E1-E5) +
CLI smoke (test_sassdbg_m6.py section D).

- Blob layout gains [0x90000=CMD_OFF,...) command buffer; comms gains
  +0x18 cmd_seq (host bump) / +0x1c ack (handler echo) / +0x100 results
  window.  Handler spin loop polls BOTH gen and cmd_seq (baselines in
  local spill slots 7/8); dispatch = update slot8 → hardened
  IVALL;NOP×32;IVALL → `CALL.ABS.NOINC PT, {R252,R253}, 0x90000` →
  command code ends with `RET.ABS.NODEC PT, {R252,R253}, cmdret_off`
  back to the spin top (anchors found by two-pass `_handler_anchors`).
- Command contract: R246-R251 + P0-P6 are free scratch (kernel's values
  live in local slots 0-6); WRITING R252/R253 is rejected (dest-parse;
  read-only use as STG address base allowed); control-flow mnemonics
  rejected; straight-line only.  Result readback via `cmd_read` /
  STG to [{R252,R253}+0x40100+k].
- Per-lane dump/set: `_LANE_PRELUDE` computes SR_TID.X&31 → lane*4
  address pair {R248,R249} (64-bit groups must be CONSECUTIVE — {R249,
  R253} is a SyntaxError); results window is reg-major ×32 lanes
  (reg i at +0x40100+4*i*32, lane at +4*lane).  set_reg predicates on
  `ISETP.EQ.AND P0, PT, R250, <lane>, PT` (imm-compare form NEEDS the
  bool-op suffix `.AND` — bare `ISETP.EQ ... imm` fails to match).
  P2R PR packing: bit i → Pi (P0 = bit 0).
- `assemble_flat` takes PLAIN SASS — wrapping the command in
  `#fn cmd(){}` silently yields ZERO instructions (the handler then
  CALLs a zeroed buffer → 715).  Assert `enc` non-empty.

M8a (`sassdbg/probe_groups.py`, 5/5 ×3 runs) — **resume thunks**:
resume no longer restores the site; the host builds a per-warp thunk in
the blob arena ([THUNK_OFF=0xA0000, 1 MiB), 128B-strided) holding
`INST1; JMP imm site+0x10`, and the handler RETs into it (comms
+0x20=COMMS_RTGT override, 0 = legacy site-RET; the RET bit-surgery
moved from handler entry to the exit path).  Site stays patched for the
bp's whole lifetime → the icache restore race against running groups
disappears at the root, and bps become persistent (gdb-style; disarm
only at a parked boundary).

- **JMP imm (0x94a, UImm(57) SCALE 4, [80:34]∥[23:16]) is the absolute-
  jump primitive** — probe_rpc_writers proved it transfers to a devmem
  VA and preserves RPC; prefer it over RET.ABS imm for thunk jump-backs
  (RET carries DEPTH baggage; RET.ABS imm's RPC effect untested).
  Conditional BRA emulation: `@P0 JMP T; JMP ft` (the bp fires
  pre-predicate, so the thunk re-evaluates it).
- BSSY thunk = verbatim instruction (Sa target inert — bssy.md
  "Resolved"); the participant mask collected in the thunk equals the
  site execution's mask.  BSYNC groups of one warp share the warp's
  blob → same thunk VA → same-PC rendezvous by construction (E4).
- **E1: persistent bp inside a 64B TIGHT LOOP re-hits reliably** (3/3
  hits, one arming) — the patch stays, so loop-buffer replay is a
  non-issue (the old restore direction was the one replay defeated).
- **KEY FINDING (E4): a tight handler spin STARVES its divergent
  sibling** (same mechanism as test_yield: the spin monopolizes the
  warp's issue slots; without a yield the sibling never parks, >5 s).
  **FIX: `NANOSLEEP 0x100;[7:7:{}:5:1]` in the handler spin loop** —
  the sibling then reaches its patched site and parks promptly (E4:
  all 32 lanes parked, ONE resume releases both groups into the
  shared BSYNC thunk, rendezvous correct).  NANOSLEEP, not YIELD:
  YIELD only relinquishes ONE scheduling decision, so a parked
  handler would regain control only when the sibling groups happen
  to yield back — command injection (M7 exec/dump/set) and even
  release polling could stall behind a long non-yielding stretch
  (yield.md).  NANOSLEEP deschedules the warp for a bounded ~256 ns
  and self-wakes, so the spin re-polls on its own; its RPC=next-PC
  side effect is harmless (handler captured the site VA at entry).
- **E5: with starvation cured, simultaneous-park at DIFFERENT sites is
  the norm — and per-warp gen+RTGT+hit-word provably cannot serve it**:
  one resume releases BOTH groups into ONE thunk (asserted: no second
  hit, kernel completes with the sibling's lanes corrupted).
  => M8b mandatory: per-group hit slots + per-lane release words +
  per-group RTGT (or per-group thunk VA table).
- E4's prompt event-loop variant also works (release on each hit; the
  thunk's BSYNC convergence wait schedules the sibling) — keep as the
  stepper's barrier-assist fallback.
- Kernel-scheduling gotcha found: S2R SR_TID.X consumers need req-wait
  on its barrier in practice (`S2R R2,SR_TID.X;[5:7:{0,1}:5:1]` then
  consumer `[7:7:{5}:5:1]`, m5w house style) — stall-5 without req gave
  non-deterministic per-lane garbage at the ISETP (late S2R write
  restored the final R2, hiding it from late dumps).  depcheck flagged
  exactly this.
- Deferred to M8d: BAR/WARPSYNC cross-PC rendezvous probe (E6).

M8b (patch.py, DONE) — **per-group comms**: simultaneous-park at
different sites is the norm, so comms are per-GROUP/per-LANE, not
per-warp.  E2E `tests/asm_construct/test_sassdbg_m8.py` (T1-T4).

- New comms regions (zero-init at both __init__ and relaunch):
  `COMMS_HSLOTS=COMMS+0x400` = 32×16B hit slots `{u32 mask, u32 va_lo,
  u32 va_hi, u32 seq}` indexed by **leader lane = FLO(MACTIVE)** (FLO
  of disjoint masks is disjoint — no atomics, no URs);
  `COMMS_RLGEN=COMMS+0x600` = 32×u32 per-lane release generations;
  `COMMS_RTGTV=COMMS+0x680` = 32×u64 per-lane thunk VAs (0 = RET to
  site).  Handler: entry stores lane in local slot 11, reads its
  RLGEN baseline into slot 7, leader-only hit-slot RMW (seq LAST);
  spin polls its own RLGEN word + cmd_seq (+ the NANOSLEEP from M8a);
  exit reads RTGTV[lane] (IMAD lane*8) with a zero→slot-9/10 site-VA
  fallback.  Handler now 148 insts.
- Host: `_Group(mask, bp, slot, reported)`; `_poll_groups()` scans
  32 slots × warps and MERGES pile-ups at the same bp (`mask |=`,
  `reported=False` → re-reported); `wait_group_hit()` →
  `(warp, _Group)`; `release_group(w, g, insts)` = per-group thunk
  release; `_release_lanes` bumps the host-side RLGEN shadow and
  writes RLGEN+RTGTV images.  `resume()` keeps legacy semantics
  (restore site word, release ALL groups at the site, consume bp);
  `resume_thunk()`/persistent bps keep the site patched.  The
  `(warp, site)` thunk VA is CACHED while the bp stays armed so
  groups released by later calls share the VA (BSYNC/barrier
  same-PC rendezvous by construction).
- Alignment traps hit (handler rewrite): a 64-bit register/address
  group must be CONSECUTIVE **and EVEN-aligned** — `{R249,R253}` is a
  SyntaxError, `{R249,R250}` as an LDG address pair is
  MISALIGNED_REG_ERROR.  And the M7 `_LANE_PRELUDE` S2R consumer
  needed the req-wait (`{5}`) — stall-5 without it failed exactly on
  the SECOND park of a session (the M8a kernel lesson applied to
  injected commands).

M8c (stepper.py, DONE) — **group state machine**: stepping now uses
PERSISTENT bps + per-group thunk replay (the site word is never
restored → no restore-vs-refetch race; loop re-hits need no re-arm).
`step_groups([(warp, _Group)])` advances a set of parked groups one
instruction each; `step()`/`step_all()` are the non-divergent compat
wrappers (raise when a warp is parked as several groups).

- `_replay_insts(idx)`: plain instructions replay verbatim; BRA is
  PC-relative so it becomes absolute JMP(s) — predicated BRA keeps
  its guard on the target JMP and build_thunk's appended fall-through
  JMP completes it; BSSY's Sa is inert so it replays with a
  thunk-local label; `#param(name)`/`#spec_const(...)` are resolved
  to absolute `c[0x0][...]` (`res_params` = assemble_kernel's
  (ordinal, ABSOLUTE offset, size) tuples zipped with the source
  decl's param names — assemble_flat has no #fn context).
- Collection tracks each released group's REMAINING unaccounted lane
  mask: a hit may deliver a subset (the group SPLIT) or lanes of
  several groups at once (they MERGED at the site).  Terminal sites
  are resumed ONCE per bp (multi-warp same-site pile-up shares the
  bp; a second resume KeyErrors).
- **Barrier assist**: a group released FROM a BSYNC site replays the
  barrier in its thunk and may block waiting for lanes still in
  flight; when a hit lands at a BSYNC site while such an entry is
  pending, the stepper arms the barrier's successors and releases the
  freshly parked group immediately (same cached thunk VA →
  rendezvous), re-crediting its lanes to the pending entries.  FIRST
  assist version fired whenever ANY lanes were pending — spurious:
  a lone group passes its thunk BSYNC before the sibling arrives at
  any barrier (architecturally legal), which silently skipped the
  park-at-BSYNC state.  Gate the assist on a pending
  released-FROM-BSYNC entry.  Net effect: divergent groups step one
  apart through the barrier — a valid schedule; results verified.

M8d (cli.py + stepper.py + probe_bar.py, DONE) — CLI group display +
E6 BAR/WARPSYNC cross-PC probe.

- CLI: the user view is warp → [(inst, lane mask)] per parked GROUP
  (`_show_group_hit`); `w` prints one line per group with the mask;
  `c`/`s`/`q` drive off `Debugger._groups` (the authoritative parked
  set — the compat `_parked` warp→bp dict collapses groups and the
  stepper's `_parked` desyncs under manual b/c); `_wait_next` drains
  all queued hits (a divergent sibling usually parks in the same
  resume window).  `s` re-syncs `st._parked` from `_groups` first.
- **probe_bar findings** (subprocess-isolated, wedge-safe):
  - **E0b: WARPSYNC rendezvous requires the SAME PC** — two divergent
    halves at two DIFFERENT WARPSYNC.ALL sites deadlock with zero
    debugger involvement (confirms warpsync.md "reach the same PC").
  - **E2: BAR.SYNC arrival is PC-AGNOSTIC** — a thunk-replayed BAR
    rendezvous with an in-place BAR (CTA barrier counts arrivals,
    not fetch addresses).
  - E3/E4: a bp on a single WARPSYNC site works because the
    (warp, site) thunk-VA cache makes every released group execute
    WARPSYNC at the SAME blob VA — sequential releases rendezvous
    too (the assist pattern).
- Stepper barrier assist extended: `_BARRIER = {BSYNC, WARPSYNC, BAR}`
  for both the released-FROM flag and the assist trigger (the
  from-barrier pending entry may belong to a DIFFERENT warp for BAR —
  the `any()` scan is deliberately not warp-scoped).
- E2E: test_sassdbg_m8.py T5 (WARPSYNC stepping via assist) + T6
  (2-warp BAR stepping); probe_bar E0-E4 all OK.

M9 (DONE: probes `sassdbg/probe_stub.py`/`probe_stub2.py`, engine in
`sassdbg/patch.py`, all m3-m9 tests migrated; full serial 133/134, only
the known test_uimad self-bug — fixed since, see the M3v3 note) —
eliminate ALL reserved registers (drop
the R252/R253 reservation and the R246-R251 handler scratch; abandon
SETLMEMBASE/LMEM entirely).

- Motivation: real cubins have a compile-time register budget — a
  kernel may legitimately use every register, so no reservation is
  safe.  ptxas guarantees >= 24 registers (R0-R21 always exist) -> the
  stub borrows R0/R1, the handler borrows R2-R7, all spill-restored.
- **SETLMEMBASE abandoned** (user probe
  `tests/asm_construct/probe_setlmembase_lanes.py` +
  notes/sm120/instr/setlmembase.md): the base value is WARP-shared, so
  a debugger-set base disturbs sibling execution groups' local memory
  access.  Spills go to absolute devmem addresses instead.
- **probe_rpc_write.py**: RPCMOV register->RPC write forms exist and
  work (rpcmov_dstPc_ 0x352 = 32-bit PC_REG<-Register:
  `RPCMOV Rpc.LO, R0` / `RPCMOV Rpc.HI, R1`; rpcmov_dstPc64__Imm 0x954
  = RPC<-UImm(57)).  JMP IMM preserves RPC (does NOT write it) — so RPC
  is a usable 64-bit spill slot across a JMP.
- New patch scheme (probe-verified): the site word is overwritten with
  a per-site constant `JMP <stub_va>` (JMP IMM 0x94a, UImm(57) SCALE 4,
  [80:34]||[23:16]; pass the BYTE address to assemble_flat, it does the
  /4).  Each bp owns a 0x100 stub slot in a shared devmem arena; the
  stub JMPs to ONE shared handler; resume goes through a per-site thunk
  + a shared epilogue.
- Stub (borrows R0/R1 only, ~14 insts):
  `RPCMOV Rpc.LO, R0 / RPCMOV Rpc.HI, R1` (kernel R0/R1 -> RPC);
  `S2R R0, SR_CTAID.X; IMAD R0, R0, K, RZ` (K = ctawarps*32, baked);
  `S2R R1, SR_TID.X; IADD3 R0, R0, R1` (f = global lane-frame index —
  key identity `gwarp*32+lane == ctaid*(ctawarps*32)+tid`, so no
  laneid/warpid extraction is needed); `MOV32I R1, pool_lo;
  IMAD R0, R0, FRAME, R1` (lo32 must NOT carry); `MOV32I R1, pool_hi`;
  `JMP handler_va`.  ctawarps/FRAME/pool are baked immediates written
  at launch/relaunch time.
- Frame (per (warp,lane), FRAME=0x40): +0x00..0x14 R2-R7 spill, +0x18
  PR (P2R), +0x1C hits, +0x20 kernel R0/R1 (8B — MUST be 8B-aligned;
  0x1C faulted 716 MISALIGNED_ADDRESS), +0x28 release generation.
- Handler (shared; borrows R2-R7 + P0): spill R2-R7+PR; RPCMOV
  R2/R3 <- Rpc.LO/HI + STG.E.64 -> frame (kernel R0/R1); read the
  release BASELINE **before** the hit-report STG (host race: the host
  bumps release the moment it sees hits++, so a baseline read after the
  report can sample the already-bumped value -> deadlock); hits++
  (STRONG.GPU); spin `NANOSLEEP 0x100` + LDG release != baseline (M8a
  starvation lesson); restore PR (LDG->R2P, stall 13 **yield=1** —
  `:13:0` trips the opex illegal-encoding table) + R2-R7 (all LDGs
  chain-claim SB2 — one req{2} covers all outstanding claims); JMP
  thunk_va.
- Thunk (per-site, host-built): `replay ; JMP epi_va`.  The replay
  instruction carries req{2} -> covers every restore LDG.  BRA sites
  become absolute JMP(s) with the predicate re-evaluated (M8c rules).
- Epi (shared): `LDG.E.64 {R0,R1}, [{R0,R1}+0x20]` — one 64-bit load
  self-restores kernel R0/R1 (address regs are read before the write);
  then a dummy `MOV R1, R1;[7:7:{2}:5:1]` scoreboard-waits the restore
  so the kernel never reads a pending variable-latency R0/R1; JMP
  site+0x10.
- **RPC lifetime rule**: RPC holds kernel R0/R1 from the stub until the
  handler's frame store; NO RPC-writing instruction (NANOSLEEP/BSYNC/
  WARPSYNC/CALL/RET/BRX — rpcmov.md RPC_WRITERS) may execute before
  that store.  Afterwards RPC is dead (the epi restores R0/R1 from the
  frame, not from RPC), so the spin's NANOSLEEP and an RPC-writing
  replayed site instruction are both safe.
- Site identity (planned for the rewrite): the stub spills R2/R3 to the
  frame right after computing {R0,R1}, then MOV32I R2/R3 = baked site
  VA + `STG.E.64 [frame+F_SITE]`; the handler reads the site VA from
  the frame and runs the M8b hit-slot RMW with a GLOBAL slot index
  `gwarp*32+FLO(MACTIVE)` (stubs are shared across warps, so per-warp
  comms indexing is impossible).  ~14 insts fits the 0x100 stub slot.
- probe_stub.py OK + probe_stub2.py OK (10 bp round trips: out=70, and
  R4-R7 constants + P1-P3 folded to exactly 0xA00 — spill/restore
  lossless).  Probe-phase bugs fixed, all must be respected by the
  rewrite:
  1. A kernel that parks MUST be launched on a NON_BLOCKING stream —
     synchronous cuMemcpyDtoH queues behind a default-stream spinner
     and deadlocks the host poll loop.
  2. 64-bit frame slots need 8B-aligned offsets.
  3. R2P (like ISETP) needs yield=1 at stall 13.
  4. Baseline-before-report ordering (above).
  5. **Arena slot overlap**: the handler is ~45 insts — a too-small
     code slot silently SPLICES the next slot's code into the live
     stream (the "hit 2 never arrives" bug: thunk/epi overwrote handler
     insts 16-26).  Always assert `len(enc)*16 <= slot_size`.

M9 rewrite (patch.py, DONE — supersedes the planned details above where
they differ): per-bp stub (0x200 slot) borrows R0/R1 (RPC spill), JMPs to
a PER-WARP handler copy (0x1000 stride, borrows R2-R7 + P0/P6); the
per-(gwarp,lane) frame (FRAME=0x80: F_R2..F_R7=0x00-0x14, F_PR=0x18,
F_R01=0x20, F_SITE=0x28, F_RELEASE=0x30, F_F=0x34, F_RTGT=0x38,
F_CMD=0x40, F_RELBASE=0x44, F_GOBASE=0x48) lives in a global pool
indexed by `f = ctaid*(ctawarps*32) + tid`.  Leader election per group
= `ELECT P6, URZ, PT` (candidates = MACTIVE); the hit-slot RMW is
leader-only with seq written LAST.  Release = per-lane F_RTGT/F_RELEASE
writes, then ONE per-warp GO-word bump — the spin polls GO first, then
its own F_RELEASE, so a released group exits CONVERGED (no per-lane drip
-> no fragmented thunk BAR/WARPSYNC arrivals).  Command dispatch saves
the release/GO baselines to F_RELBASE/F_GOBASE first (injected commands
may clobber R2-R7) and cmdret reloads them.  Patch word = `JMP stub_va`
with **req={0,1,2,3,4,5}** (waits every outstanding in-flight producer
before the stub spills R0-R7+PR wholesale).

- **THE M9 hazard class (flaky 700s at arm(0)-style fast-arrival
  sites): LDG.E samples its ADDRESS registers AFTER issue** — a
  following `MOV32I R4, ...` can overwrite R4 before an in-flight
  `LDG.E R7, [{R4,R5}]` sampled it -> wild address -> 700 (found by
  EXIT-bisection of the handler: insert EXIT after instruction k in a
  subprocess; 700 gone = everything up to k is clean).  depcheck does
  NOT catch this anti-dep class.  Same for STG late reads of its
  address AND data registers.  **Fix pattern: the memory op claims a
  READ scoreboard (rd field, e.g. `[3:1:{}:8:0]`) and the overwriting
  instruction waits it via req (`[7:7:{1}:5:1]`)**.  Notes:
  * Waiting an instruction's wr barrier also covers its source reads
    (the claim completes only after sources are consumed) — no separate
    rd needed when a wr claim exists and gets waited.
  * Re-claiming the same barrier along a chain lets one req cover all
    outstanding claims on it (spill-STG chains use rd=0/rd=1 chains).
  * Scoreboard claims SURVIVE a CALL/RET — the handler's first P2R R2
    req-waits the stub's last STG's rd claim (stub->handler R2/R3
    hand-off hazard).
  * CBU register-target reads (CALL.ABS/RET.ABS {Ra,Rb} forms) are also
    late — pad the target-producing MOV32I/IADD3 to stall 13 (+yield=1).
  * All of this is in the stub/handler/command-epilogue brackets; when
    in doubt add the rd claim + req wait — it only costs cycles, never
    deadlocks (claims are per-warp and self-clearing).
  * Debugging tooling: compute-sanitizer CANNOT be used — it flags the
    patcher's code-space STG as OOB (module text is not a tracked
    allocation) and kills the kernel; cuda-gdb is useless (the
    assembler emits no debug info).  Use STG-marker instrumentation
    (per-frame scratch slots, clobber only R4-class reloaded regs) or
    EXIT bisection.
- Test migrations: `COMMS_RESULTS` is gone — the results window is
  per-warp (`lay.results + warp*RESULTS_SZ`), addressed in commands by
  baked MOV32I absolutes (64-bit address pairs must be EVEN-aligned:
  `{R2,R3}` not `{R3,R4}`).  exec_cmd's scratch view is R2-R7 — a raw
  `exec` on R2-R7 sees handler scratch, while `dump`/`set` on R2-R7 go
  to the FRAME (kernel view); the two are consistent only for
  non-scratch registers (m6 test uses R10 for exec-then-dump).  The
  exec guard now rejects R0/R1 writes (frame pointer), not R252/R253.

Roadmap: debugger feature-complete (M1-M7: trace, lift, breakpoints,
multi-warp/multi-CTA, stepper, reverse, CLI, command injection).
M8 divergence-aware breakpoints DONE (M8a probes, M8b per-group
comms, M8c group stepper, M8d CLI groups + BAR/WARPSYNC probe).
M9 (zero register reservation) DONE — full serial 133/134, only the
known test_uimad self-bug (fixed since).

M10/M11 (per-warp private heap code, `SASSDBG_WARP_PRIVATE_PLAN.md`):
M11a (freeze protocol + minimum-IVALL production probe) DONE on sm_120
AND on Hopper H20/sm_90 (`sassdbg/probe_warp_mutable.py`: multi-warp/
multi-CTA matrix, staggered release, C1 command-buffer/self-modified-
retline case, 10k shortest-sequence gate PASS at warps=1 and 3 on both
GPUs; on the H20 use `ASSEMBLER_ARCH=sm90` + `--handoff nanosleep` and
~10.7k iters to clear `--gate-min 10000` given the ~1.5%/warp NANOSLEEP
handoff setup skips).  **Gotcha that cost a day of debugging**: in ANY
wrapper-JMP-to-heap scheme the wrapper cubin's declared REGCOUNT is
auto-computed from the wrapper's own registers ONLY (16 from R4/R5);
heap code executing registers beyond that window is undefined — at
<= 2 warps the overrun lands in unallocated RF space (harmless), at
>= 3 warps the CTA's RF allocation geometry changes and it faults 715
before any heap store lands.  The wrapper must declare
`#pragma MAXREG_COUNT` computed over every word the GPU can execute
from the heap (`CubinBuilder._compute_regcount`; see the probe's
run_child).  M9's stub/handler never tripped this because it only
borrowed R0-R7, inside the guaranteed minimum.

M11b DONE in `sassdbg/warpcode.py`: immutable `CodeTemplate`, per-warp
`CodeInstance`/address maps, breakpoint overlays/epochs/masks, explicit arena
`Layout`, and fail-closed copyability analysis.  M11c implementation is in
`sassdbg/private.py`: source and real-cubin entry trampolines feed an immutable
R0-R5 heap dispatcher, which maps CTAID/TID to a private canonical code image;
source parameter offsets and pragmas are preserved (trailing `dbgctrl<8>`),
real cubins change only their entry 32 bytes, and relaunch reconstructs code.
The dispatcher and its dependency schedule pass 48 static tests under sm_120
and sm_90.  M11c is DONE on RTX 5090/sm_120: the hardware E2E
(`test_sassdbg_m11c.py`: 1/4 warps, 2 CTAs, divergence+tight loop, relaunch,
real cubin) passes four consecutive runs, and M10/M2 regressions pass.  The
sm_90 dispatcher has static assembly/dependency coverage but has not yet had
an M11c hardware run.  Full runner is 134/137 with every sassdbg test green;
the failures are the known `test_uimad` self-bug (fixed since) plus
`test_hadd2_hmul2` and
`test_hfma2`, which reach their optional `import numpy` and fail because NumPy
is not installed in the current system Python.

M11d DONE on RTX 5090/sm_120 (`sassdbg/private.py`,
`test_sassdbg_m11d.py`).  Breakpoint sites are direct per-warp heap writes;
the shared 24-inst stub derives the private site from a host-seeded per-lane
code-base frame field and enters a 38-inst per-warp tight-freeze handler (no
NANOSLEEP/YIELD).  Mutation publication is executable metadata/words ->
per-warp code epoch -> COMMIT; the handler performs exactly one
`CCTL.I.IVALL`, writes ACK while still frozen, and only then can the host write
RELEASE.  Persistent sites replay through per-warp thunks; disarm restores the
materialized immutable canonical word.  Every executable write passes an
arena bounds check and is journaled; tests prove module text is never a runtime
write destination.  Relaunch reconstructs canonical images and persistent
overlays; breakpoint-capable dispatchers run one launch IVALL to cover reused
heap VAs and wpc-dependent stubs.  E2E x5: mutate warp 0 while warp 1 advances,
2-CTA independent sites, tight-loop re-hit, restore, 1x64->2x32 relaunch, and
real-cubin FFMA replay.  sm_120/sm_90 static tests: 50 pass (one nvcc skip).
Full runner 136/138, all sassdbg green; only the two optional-NumPy FP16 tests
fail because NumPy is absent.  M11d accepts only full/zero masks; partial masks
and cooperative group collection are M11e.

M11e DONE on RTX 5090/sm_120 (`sassdbg/private.py`, private branch in
`sassdbg/stepper.py`, `test_sassdbg_m11e.py`).  The shared stub loads the
per-(warp,slot) stop mask and compares it with the current execution-group's
MACTIVE: a disjoint group restores state through its immutable site epilogue
and transparently replays the displaced instruction; an intersecting group
publishes a leader-lane hit slot.  `cooperate(warp)` uses NANOSLEEP so sibling
groups can report, while `freeze(warp)` reacquires a no-yield boundary before
any executable write.  `PARKED_COOPERATIVE` is deliberately not a legal code
mutation state.  A freeze following cooperative execution uses the hardened
IVALL/NOPx32/IVALL commit sequence to drain a sibling's in-flight fetch.

`Stepper.step_groups()` now has a warp-private path whose desired overlay is
`warp -> {successor: lane_mask}`, eliminating the old global union-successor
false-hit.  Replay/restore thunks are immutable per `(warp, orig_index)` and
survive stub-slot recycling.  BSSY replay relocates Sa from the thunk VA to
the private reconvergence target.  Barrier assist tracks groups blocked in
the replay thunk: BSYNC/WARPSYNC rendezvous by the shared per-warp/site VA;
BAR rendezvous is CTA-wide and PC-independent across private warps.  M11e E2E
covers transparent filtering, dual-mode collection/freeze, the adversarial
split/merge stepper case, BSYNC, WARPSYNC and two-warp BAR.  Full runner in
the `blkw` conda environment: 139/139 pass.

M11f DONE on RTX 5090/sm_120.  The private handler polls a per-warp command
generation, records baseline/completion in every selected lane's spill frame,
and intersects the requested mask with MACTIVE before a group-uniform command
CALL; P6 guards the requested lanes inside the command.  Command return
reconstructs handler-private R4/R5, and generated memory readbacks wait their
read barrier before reusing R2/R3.  `exec_cmd`/`dump_regs`/`set_reg` cover
frame-backed R0-R7/PR plus live high GPRs.  The CLI accepts
`--backend warp_private` and `b N [warp W] [mask M]`.
`test_sassdbg_m11f.py` covers two warps with two divergent groups each,
disjoint commands, stale-image prevention, validation, resumed output and CLI.

M11g DONE on RTX 5090/sm_120.  `sassdbg.real.CubinDebugger` and the CLI real-
cubin path now default to `PrivateKernel`; `backend="shared"` is the explicit
M10 fallback and is never selected after a private preflight failure.  Real
cubin templates derive BRA/BSSY replay plans from the lifted CFG and trim
cuobjdump section-padding NOPs to ELF symbol.size (including nonzero entries).
Whole-function text relocations and PC-sensitive code fail before module load
with actionable diagnostics.  `test_sassdbg_m11g.py` covers entry 0, multi-
warp persistence/inspection, Stepper, entry outputs, nonzero entry, multi-CTA,
CLI and fallback; the M10 shared suite remains green.  Source `Debugger`
default migration and legacy cleanup remain M11h.  The M11g regression found
one latent M11e barrier-assist ordering bug: a barrier hit must advance only
the pending groups intersecting that hit, never an in-flight sibling merely
because it expects the same site.  Otherwise the first group waits at the
replay-thunk WARPSYNC PC while the sibling executes WARPSYNC at the private-
code PC.  Fixed in `Stepper._step_private_groups`; M11e repeated 5/5 and the
`blkw` serial full runner is 141/141.

M11h DONE on RTX 5090/sm_120.  `sassdbg.patch.Debugger(source)`, `Stepper`, and
all CLI input modes now default to `PrivateKernel`; the M9/M10 classes are
named `SharedDebugger`/`SharedCubinDebugger` and require
`backend="shared"`.  The default factory never constructs `Patcher`; runtime
executable writes remain arena-only and copyability failures never silently
fall back.  Legacy M3–M10 tests explicitly select shared so the rollback path
stays covered for one release cycle.  `test_sassdbg_m11h.py` covers CPU-only
factory selection, default private Stepper, divergent WARPSYNC, fail-closed
LEPC, source CLI scope, and private wtrace reverse.  Release stress: 168 loop
iterations = 1015 actual private step transitions, M3–M11 mixed batches 3/3,
full `blkw` serial regression 142/142.  M11 is complete; M12 owns device-call
closure and advanced relocation.

Assembler fixes made for M2 (all covered by the corpus round-trip +
`tools/run_tests.py`):
- `sass_elf.py`: `total_ps` is now `max(offset+size)` — summing param
  sizes undercounted when a 4-byte param precedes an 8-byte one
  (alignment gap), and the driver rejected the launch with error 701.
- `sass_matcher.py`: address-width pins (`ONLY64`/`U32ONLY`) join their
  operand group so a 64-bit address can't match the U32 class (ATOMG bit
  63); plain `[Ra+off]` may match a UR-index slot defaulted to URZ
  (STAS/REDAS); MEM_ADDR operands never match DESC-composite groups
  (STL memdesc); `TMA` composite (UBLKPF `desc[...]`);
  `ZeroUniformRegister`/`NonZeroUniformRegister` operand types; B3B0
  byte-select suffix `.B0`–`.B3` on UREG operands (UR2UP); first-operand-
  group binding tie-break (BAR single-register IR-vs-RI); IMAD/UIMAD
  LO-vs-HI preference; HFMA2-family packed f16x2 immediates.
- Wide-operand/group-size errors carry `operand #i` + an explicit
  `{Ra,...}` suggestion — lift.py's repair loop consumes them.

## Documentation workflow (current effort)
Goal: write a per-instruction reference doc for every **compute** SASS instruction. Split across sessions.
- Scope: every **compute** SASS instruction (197/207 done). Texture/surface/graphics instructions and pseudo/lowered opcodes are intentionally excluded. Shape/width/uniform/extended variants collapse to one instruction, so their docs may be consolidated.
- `notes/sm90/instr/*.md` — per-instruction reference docs (207). `notes/sm90/arch/*.md` — cross-cutting topic notes (35: `scoreboards`, `memory_model`, `cbu_state`, `iswz`, `hmma_pipeline`, `div`, `fp64_control`, `tma_mbarrier`, `tensorcore_microarch_speculation`, `wgmma`, `usched_latency`, `ldc_admode`, `tcgen05_vs_wgmma`, `encoding_classification`, …). Cross-ISA syntheses such as [`CONTROL_CODES.md`](CONTROL_CODES.md) live at the top level. Each note records: spec-grounded facts, external-reference reconciliation, empirical corroboration (cuobjdump mining), and open questions.
- `sm90.json` is gitignored/regenerable.

### Note conventions (enforced — read before editing or adding a note)

Every note under `notes/` carries a **status block** directly under its H1 title, and is
zoned as `## Conclusion` → evidence/`## Evidence` → the note's reference sections →
`## History / retracted hypotheses`. The block is the single source of truth for *where*
the note's evidence came from:

```
<!-- notes-status -->
**Status:** active|historical|superseded|stub
**Evidence:** spec|synthetic|mixed|sm90-silicon|sm120-silicon|sm90+sm120-silicon|…
**Tier confidence:** high|medium|low|unverified
**Last verified:** YYYY-MM or YYYY-MM-DD (or `unknown`)
**Probe:** the hardware/tool line, verbatim
**Open items:** count
**Audit:** how the tier was derived
```

Rules that the tooling checks:

- **`notes/sm90/` documents the sm_90 ISA, but most of its silicon evidence was collected
  on an RTX 5090 (sm_120).** Never write an unqualified "verified" in that tree: state the
  host, or the tier is `sm120-silicon`. The audit reports `unpinned`/`unverified` rather
  than guessing a host.
- **Refuted claims move, they are not deleted.** Put them under
  `## History / retracted hypotheses` (with the date and what replaced them). If a
  retraction is quoted *in place* because it justifies the current conclusion, the note
  needs a `<!-- curated: … -->` annotation saying so.
- **Refuted/never-settled sections are `## History`.**  Open questions are *not* history:
  they live in their own `## Open questions` block after it, and each bullet carries its
  disposition annotation (see the phase 4 workflow below).
- Sections that merely cite the toolchain (`## Verified encodings`, cuobjdump vectors) are
  **not** silicon evidence; they get a `<!-- provenance: … -->` note, not a tier upgrade.
- Only the first H1 is the title; `## Resolved:` headings are legacy and read `## Verified:`.

Tools:

```
python3 tools/notes_audit.py                    # inventory + issue counts
python3 tools/notes_audit.py --check            # non-zero exit on convention violations
python3 tools/notes_audit.py --tiers --undated  # proposed tiers / missing dates
python3 tools/notes_audit.py --json out.json --write-baseline notes/AUDIT_BASELINE.md
python3 tools/notes_migrate.py --status --sections --ledger [--apply]   # idempotent
python3 tools/sm90_evidence_inventory.py --write  # sm120 evidence embedded in sm90 notes
python3 tools/sm90_evidence_inventory.py --check  # fail when the generated inventory is stale
```

`notes/sm90/SM120_EVIDENCE.md` and `notes/sm90/sm120_evidence.json` separate the
directory's target ISA (`sm90`) from the silicon hosts that supplied its evidence.  The
ledger records status-tier confidence, exact sm120 verification headings/prose lines,
status-only assumptions with no locatable evidence, and cross-reference-only mentions.

`notes/notes_status_overrides.json` holds the hand-confirmed tiers where the note text
does not pin the measurement host; `notes/AUDIT_BASELINE.md` is the frozen pre-cleanup
snapshot. The migrator refuses to run if a migration would lose a line of prose or a
title. It skips `notes/sm<NN>/instr/` — those notes belong to their generator.

### Per-architecture compute-instruction reference (generated)

Every architecture dump in the repo has a compute-instruction reference under
`notes/<arch>/instr/`, **one note per mnemonic** (the mnemonic's CLASS variants are rows in
that note — never one file per variant):

| arch | compute mnemonics | dump | latencies |
|---|---:|---|---|
| sm70 | 63 | `sm_70_instructions.txt` | – |
| sm75 | 99 | `sm_75_instructions.txt` | – |
| sm80 | 107 | `sm_80_instructions.txt` | – |
| sm89 | 112 | `sm_89_instructions.txt` | `sm_89_latencies.txt` |
| sm90 | 136 | `sm_90_instructions.txt` | `sm_90_latencies.txt` |
| sm100 | 164 | `sm100_instructions.txt` | `sm100_latencies.txt` |
| sm103 | 162 | `sm_103_instructions.txt` | `sm_103_latencies.txt` |
| sm107 | 160 | `sm_107_instructions.txt` | `sm_107_latencies.txt` |
| sm120 | 155 | `sm120_instructions.txt` | `sm120_latencies.txt` |

In scope: mnemonics whose variants sit on a **compute pipe** (`int_pipe`, `fe_pipe`,
`fmalighter_pipe`, `fp16_pipe`, `fma64lite/heavy_pipe`, `udp_pipe`).  Memory, data-mover,
CBU and tree-traversal units are documented elsewhere.

```
python3 tools/parse_all_arch.py [--only sm103|--list]     # build every sm<NN>.json
python3 tools/isa_coverage.py                             # coverage / manifest
python3 tools/isa_coverage.py --write [--arch sm89]       # generate notes + MEASUREMENTS.md
python3 tools/isa_coverage.py --write --fill-gaps         # add only missing mnemonics
python3 tools/isa_coverage.py --check                     # fail when a note is stale
python3 tools/sm120_instr_notes.py --write                # sm_120: dump + curated evidence + maps
python3 tools/sm120_instr_notes.py --check [--strict]     # sm_120 notes stale / uncrated
python3 tools/sm120_instr_check.py                        # fragments: links + numbers + hosts
```

Rules this setup encodes:

- **A generated note is owned by the generator.** `notes/sm<NN>/instr/` is never hand-edited;
  `notes_migrate.py` skips it and `isa_coverage.py --check` fails when it drifts.
- **sm90 and sm100 notes are hand-maintained** (measurements, history, cross-references), and
  sm120 was regenerated into this format when the two generators collided.  `--fill-gaps`
  adds only mnemonics with no note at all and never rewrites an existing one.
- Every generated note says `Evidence: spec`: the encoding, the operand shape and the
  legal-encoding conditions are the **dump's claims**, not measured behaviour.
- **`## Measurement (placeholder)`** is reserved for the hardware run — host, probe,
  measured behaviour, and the tier after the run.  The per-architecture queue is
  `notes/<arch>/MEASUREMENTS.md`, which also points at any note that already holds measured
  numbers.  A tier is never upgraded without a recorded measurement.

The sm_90↔sm_120 mnemonic diff and the sm_120 measurement registry remain useful:

```
python3 tools/isa_diff_sm90_sm120.py [--mnem NAME|--write-report PATH]
python3 tools/sm120_measurements_index.py [--write|--check]
```

### Open questions — disposition workflow (phase 4)

Every question bullet under an open-questions heading carries its disposition as a comment
on the bullet itself, so the note can be read without a second file:

```
- Is the ALTERNATE ever emitted?  <!-- open-question: answered by "§Verified encodings" in this note -->
- Why does the boundary move?     <!-- open-question: open blocked-by "blocker (inferred): needs an H100 session" -->
- Is `UMOV.64` emitted on sm_90?  <!-- open-question: obsolete premise no longer holds -->
```

The classes are `answered`, `open`, `duplicate`, `obsolete`. For `open`, the annotation
must say **what is blocking it** — the inferred blocker names what to acquire (a Hopper
session, NCU, a toolchain run, a spec reference, a new probe), and is marked inferred so a
later session corrects it instead of trusting it.

```
python3 tools/open_questions.py                       # classify and summarise
python3 tools/open_questions.py [--write|--check|--list open|--json out.json]
python3 tools/annotate_open_questions.py [--dry-run|--apply]   # write the dispositions
```

`notes/OPEN_QUESTIONS.md` is the generated ledger. `open_questions.py --check` fails when
it is stale; the annotator is idempotent and never overwrites an existing disposition, so a
hand-written verdict survives the next sweep. A question that is genuinely settled should
be *deleted* from the note and its answer recorded in the relevant section — the ledger is
a work queue, not an archive.

### Phase 2 — Refinement workflow
With the first doc pass complete, focus shifts to **note quality and consistency**:
1. **Cross-check descriptions** against `notes/` sibling instructions — e.g. VIMNMX vs IMNMX, VSADD vs VABSDIFF, all MMA variants consistent in terminology.
2. **Resolve open questions** — many notes have `## Open questions` sections; answer or prune stale ones.
3. **Consolidate** related instructions (e.g. HADD2/HADD2_F32 into one note, DADD/DADD_F64, IMAD/IMAD_WIDE/IMAD_HI/IMAD_X).
4. **Verify encodings** — run decoder round-trips against real cuobjdump vectors (decoder scripts should all pass).
5. **Improve cross-references** — link between notes (e.g. SHF → PRMT, I2FP → I2F, RED → ATOMS).

Key conventions for notes:
- Record both spec-derived facts AND empirical observations
- If the compiler does something unexpected (lowers to different instruction, prefers uniform regs, skips a variant), document it
- When an instruction exists in spec but ptxas doesn't emit it (e.g. IMNMX on sm_90), document the relationship and the arch that does emit it
- Latency tables: map the instruction's pipe to the correct row in TABLE_TRUE/TABLE_OUTPUT/TABLE_ANTI

### Per-instruction documentation steps (the repeatable recipe)

Follow this flow for every new instruction. Each step feeds the next; skip a step = miss a detail.

**Step 1 — Spec lookup (`query_sm90.py`)**
```bash
query_sm90.py mnem <NAME>        # variant count, opcodes, format preview, pipe
query_sm90.py pipe <NAME>        # pipe membership (maps to latency section)
query_sm90.py class <name> -v    # full CLASS block: FORMAT, slots, PROPERTIES, PREDICATES, CONDITIONS, ENCODING
query_sm90.py layout <class>     # 128-bit field map (table + ASCII visual)
```
From the CLASS output, read:
- `FORMAT` — slot names & their types (Register, Predicate, UniformRegister, F32Imm, etc.)
- `ENCODING` — exact bit positions; note gaps, `*<n>` fills, TABLE-based fields (opex)
- `PROPERTIES` — INSTRUCTION_TYPE, IDEST_SIZE, ISRC_A/B/C/E_SIZE (0 = absent operand)
- `PREDICATES` — operand sizes that feed latency connector math
- `CONDITIONS` — register-range constraints and illegal-encoding guards

**Step 2 — Enum cross-check**
```bash
query_sm90.py enum <TypeName>    # modifier value maps: FCMP, MUFU_OP, REDUX_SZ, Round1, ...
```
Map each format modifier to its numeric encoding. Note any `INVALID*` values that trigger `ILLEGAL_INSTR_ENCODING_ERROR`.

**Step 3 — Disassembly hunting (cuobjdump)**
```bash
# Check cublas for real-world usage (fast grep; timeout if needed)
cuobjdump -arch sm_90 -sass /usr/local/cuda/lib64/libcublas.so | grep -A1 "<MNEMONIC>" | head -20

# Check both hex lines — sm_90 is 128-bit: lo64 (first /*...*/) + hi64 (second /*...*/)
# Decode one by hand to confirm opcode bits [91]∥[11:0] match the spec
```
Collect a few representative encodings: plain form, negated operand, all modifier combos visible.

**Step 4 — Write a test kernel (`tests/<mnem>_test.cu`)**

Cover every observable variant + modifier:
- Plain form (C++ or PTX inline asm)
- Negate/absolute on each source operand
- Each rounding mode (.RM, .RP, .RZ, .RN default)
- Saturation (.SAT)
- Flush mode (.FMZ/.FTZ if applicable)
- Immediate operand (trigger RIR/RRI variant)
- Uniform register variant (trigger RUR/RRU by loading params into uniform regs via `ULDC` — ptxas on sm_90 often does this automatically for kernel parameters)

For instructions the compiler won't emit from C/C++ (e.g. legacy IMNMX on sm_90), try:
- `nvcc -arch=sm_75` (older arch may emit different mnemonic)
- PTX inline asm with the exact PTX mnemonic
- If neither works, document the compiler's chosen mnemonic (e.g. VIMNMX vs IMNMX) and note it as a relationship

**Step 5 — Compile & disassemble**
```bash
nvcc -arch=sm_90 -O3 -cubin -o tests/<mnem>_test.cubin tests/<mnem>_test.cu
cuobjdump -arch sm_90 -sass tests/<mnem>_test.cubin
```
Verify: every case generated the expected SASS mnemonic. If some cases lowered to different instructions (e.g. `-a*b` → FFMA instead of FMUL, or compiler split into UISETP+USEL), record the pattern in the note.

**Step 6 — Write a decoder (`tools/decode_<mnem>.py`)**

Minimal Python script that:
- Extracts fields from lo64+hi64 via bit positions from ENCODING
- Reconstructs the full SASS assembly as cuobjdump would print it
- Validates against the test vectors from Steps 3 & 5
- Prints match/mismatch for each test vector

Spec essentials:
- 128-bit instruction = hi64 (bits [127:64]) + lo64 (bits [63:0])
- Opcode is 13-bit: `{bit[91], bits[11:0]}`
- Bit positions in `BITS_<width>_<hi>_<lo>` are MSB:LSB, so extract MSB-first
- Registers: 8-bit for normal (R0–R255, where 0xFF=RZ), 6-bit for uniform (UR0–UR63)
- Predicates: 3-bit (P0–P6, 7=PT), plus a 1-bit `.not` at the adjacent position
- Immediate floats: 32-bit IEEE754 at [63:32], big-endian (use `struct.unpack('>f', struct.pack('>I', val))`)

**Step 7 — Write the note (`notes/sm90/instr/<mnem>.md`)**

Structure (follow existing notes for consistency):
```
# MNEMONIC — One-line description
**Opcode mnemonic:** ...  |  **Pipe:** ...  |  **INSTRUCTION_TYPE:** ...
## Semantics
## Variant overview (table with opcodes)
## Modifiers (table with field positions)
## Bit layout (128-bit map)
## Cross-comparison (vs related instructions, if applicable)
## Latency (from sm_90_latencies.txt)
## Verified encodings (table with Lo64/Hi64 → Disassembly)
### PTX→SASS mapping
## Open questions
```

Key conventions for notes:
- Record both spec-derived facts AND empirical observations
- If the compiler does something unexpected (lowers to different instruction, prefers uniform regs, skips a variant), document it
- When an instruction exists in spec but ptxas doesn't emit it (e.g. IMNMX on sm_90), document the relationship and the arch that does emit it
- Latency tables: map the instruction's pipe to the correct row in TABLE_TRUE/TABLE_OUTPUT/TABLE_ANTI

## Critical gotchas
- **Explicit register groups in hand-assembled SASS**: every 64/128-bit operand lists
  **all** its registers as `{Ra,Rb}` / `{Ra,Rb,Rc,Rd}`. The legacy implicit forms are
  rejected by the parser/matcher: `R6.64`, `LDC.64 R6`, `LDCU.64 UR4`,
  `desc[UR4]`, `MOV.64 R0` (single-reg dest) — all must be rewritten
  (`LDC.64 {R6,R7}`, `desc[{UR4,UR5}]`, `STG desc[{UR4,UR5}][{R6,R7}+0x0]`).
  This is why the UR4/UR5-descriptor and R6/R7-address reuse bugs are gone: the
  pair is explicit, and the matcher cross-checks the group width against the
  matched variant's `IDEST_SIZE`/`ISRC_*_SIZE` (a single register on a 64-bit
  slot, or a mismatched group width, is an error). Note this is the **assembler
  source dialect only** — cuobjdump still *prints* `[R6.64+0x0]`/`desc[UR4]`
  and the tools decoders keep parsing that printer syntax.
- The header says `ARCHITECTURE "Volta"` and `WORD_SIZE 64`, but this is the **sm_90** file and each SASS instruction is **16 bytes / 128 bits** (`FUNIT uC` -> `ENCODING WIDTH 128`; bit positions in `BITS_*`/`FUNIT` masks run [127:0], MSB-left). Trust the 128-bit width, not `WORD_SIZE`.
- Opcode names carry a pipe suffix in the latency file (e.g. `IADD3` and `IADD3int_pipe` are the same op; the suffixed form is the pipe-bound variant). Both appear in OPERATION SETS.
- "Illegal encoding" tables (`TABLES_*_illegal_encodings`) map input tuples to error codes; they are *rejections*, not valid decodes.

## `sm_90_instructions.txt` layout (locate via `grep -n`)
Top-level sections in order:
- `ARCHITECTURE` / `RELOCATORS` (line 1+) — ELF ids and `R_CUDA_*` relocation bitfields.
- `PARAMETERS`, `CONSTANTS` (~158+) — enums referenced everywhere: `VQ_*` (virtual queue / functional unit), `INST_TYPE_*` (scoreboard class), `IOPERAND_TYPE_*`, `IERROR_*`, `ISHADER_*`.
- `REGISTERS` (~307) — register-class and `SIDL_NAMES` definitions.
- `TABLES`, then many `TABLES_<name>` (~1771+) — reusable decode tables (e.g. `FixLatDestMap`, `DestPred`, `IntSize`) plus per-opcode `TABLES_mem_*`, `TABLES_opex_*`, `TABLES_op_*`, `TABLES_URb_*`; `*_illegal_encodings` list forbidden tuples.
- Enum definitions (~1326+) — modifier value maps like `ATOMICINTSIZES "U32"=0 ...`, `UniformRegister "UR0"=0 ...`. These decode modifier/subop fields to names.
- `OPERATION PROPERTIES` / `OPERATION PREDICATES` (~5042) — the list of per-class property/predicate keys.
- `FUNIT uC` (~5106) — control-bit bitfield layout. Each line is `Name '<128-char mask>'` where `X` marks the bits (MSB-left). This is the schedule/control-word field map (e.g. `Pred`, `PredNot`, `Dest`, `RegA/B/C`, `Imm32`, `Sync`, `NODEP`).
- `CLASS "..."` blocks (~7422 onward, **1168 primary + 421 `ALTERNATE CLASS` = 1589 encoding variants**; note one `CLASS` is glued after a `;`, so `grep "^CLASS "` undercounts by 1) — one per instruction encoding variant.

### Anatomy of a `CLASS` block (the core decode unit)
Each `CLASS` has these sub-sections:
- `FORMAT` — assembler syntax template of named **slots** written `Type("default"):slotname` (modifiers use a leading `/`, e.g. `/AIO("I"):io`; operands like `Register:Rd`, `SImm(11)*:Ra_offset`). The `slotname` after the `:` is exactly the identifier used on the RHS of `ENCODING` `BITS_...=` lines, and `Type` is the enum from the value-map section (`AIO`, `AInteger`, ...) that converts the mnemonic to the field's numeric value. See "FORMAT->ENCODING" below.
- `CONDITIONS` — legality assertions. Each is `<ERROR_TYPE>` / `<predicate>` `:` / `"message"`; the **predicate must hold, and the named error fires when it is FALSE** (e.g. `OOR_REG_ERROR` lists the *valid* register set). `ERROR_TYPE`s and their severity (`ERROR`/`WARNING`/`INFO`) are declared in the header `CONDITION TYPES` block (~line 136). Predicate language: FORMAT slot names as operands (`Rd`, `sz`, `io`, ...); `` `Type@value `` enum-literal compares (`` sz==`AInteger@"64" ``, `` Rd==`Register@RZ ``); `%NAME` = `PARAMETERS`, `$NAME` = `CONSTANTS`; `A -> B` implication (gates a requirement on a modifier/size slot); `DEFINED TABLES_x(...)` / `!DEFINED TABLES_x_illegal_encodings(...)` table-membership guards. Size-driven idiom: `(sz==`AInteger@"64") -> (Rd==RZ || Rd<=%MAX_REG_COUNT-2)` (multi-reg operands need room + N-alignment); `(Rd+(Rd==`Register@RZ))%2` adds 1 so `RZ` always passes.
- `PROPERTIES` — `INSTRUCTION_TYPE` (`INST_TYPE_*`), `MEM_SCBD*`, `VALID_IN_SHADERS`, per-operand `*_OPERAND_MAP`/`*_OPERAND_TYPE`.
- `PREDICATES` — operand sizes (`ISRC_A_SIZE`, `IDEST_SIZE`, ...) that drive register-range math (`RaRange` etc.).
- `OPCODES` — exactly two lines, `<name><pipe_suffix> = <op>;` and `<name> = <op>;`, both the same value. The opcode is a **13-bit** field but the `0b` literal drops leading zeros (e.g. `ACQBULK = 0b100000101110;` and `ALD = 0b1100100001;` both fill the same 13-bit slot).
- `ENCODING` — the bit-to-field mapping. Field names encode their bit position:
  `BITS_<width>_<hi>_<lo>[_<hi2>_<lo2>...]_<name> = <source>;`
  e.g. `BITS_3_14_12_Pg = Pg` (3 bits, [14:12]). `<hi>_<lo>` may repeat to span disjoint bitfields: the opcode is always `BITS_13_91_91_11_0_opcode` = bit [91] (MSB) concatenated with [11:0]. RHS may be a literal, a modifier field, `*<n>` (default/reserved), or a `TABLES_*(...)` lookup.

### FORMAT->ENCODING (how slots become bits)
The `ENCODING` RHS references `FORMAT` slot names. Verified RHS forms:
- `slotname` — value parsed for that slot; converted via the slot's enum `Type` (e.g. `AIO "I"=0,"O"=1` -> `BITS_1_79_79_op=io`).
- `slotname@attr` — an operand sub-attribute: `Pg@not` (predicate negate), `Sb@negate`/`Sb@absolute` (const-operand `[-]`/`[||]`).
- `TABLE(slot,...)` — one or more slots re-encoded through a `TABLES_*`/relocator fn; the LHS may list several `BITS_` targets at once, e.g. `BITS_5_58_54_Sb_bank,BITS_14_53_40_Sb_offset = ConstBankAddress2(Sb_bank,Sb_addr)`. Multiple slots can also fuse into one field: `BITS_8_..._opex=TABLES_opex_0(batch_t,usched_info)`.
- `*<n>` (`*7`,`*0`,`*255`) — fixed/reserved fill when no operand drives the field (an optional `$(...)$` scoreboard group absent -> `*7`; present -> `VarLatOperandEnc(src_rel_sb)`).
- `*<slotname>` — a slot the class pins/reserves rather than freely encoding (e.g. `*Ra` when `Ra` is constrained to `RZ`/non-`RZ`; `*dstfmt.srcfmt` mandatory discriminator with no default).

## `sm_90_latencies.txt` layout
- `OPERATION SETS` — functional-unit pipe membership: `int_pipe`, `mio_pipe`, `fe_pipe`, `fmalighter_pipe`, `fp16_pipe`, `cbu_pipe`, `fma64lite_pipe`, `fma64heavy_pipe`, `udp_pipe`, plus derived sets via set algebra (`FXU_OPS = int_pipe + fe_pipe - ...`). This is the authoritative **functional-unit grouping**.
- `HARD RESOURCE`, `CONNECTOR NAMES`, `CONNECTOR CONDITIONS`/`SETS` — register files (`GPR`, `UGPR`) and per-operand range formulas keyed on the `*_SIZE` predicates from the instruction file.
- `TABLE_TRUE` / `TABLE_OUTPUT` / `TABLE_ANTI` (GPR and UGPR) — producer×consumer **latency matrices** (true/output/anti dependency cycles). Rows/columns are pipe-group×operand-role; the trailing numbers are latencies in cycles.

The `*_SIZE`/`*Range` predicates tie the two files together: instruction `PREDICATES` set sizes, latency `CONNECTOR CONDITIONS` convert them to register spans used to index the latency tables.

## PTX→SASS quick reference (`~/cs/project/documented-ptx/`)
NVIDIA PTX ISA 9.3 documentation converted to markdown, plus empirical PTX→SASS mapping files. Use these when documenting an instruction to map user-visible PTX constructs to the SASS encodings studied here.

- `ptx2sass-int-mad.md` — `mad`/`mul`/`mad.cc`/`madc` → IMAD/IMAD.WIDE/IMAD.HI/IMAD.X/UIMAD (verified sm_90, CUDA 13.1).
- `ptx2sass-int-add.md` — `add`/`sub`/`add.cc`/`addc` → IADD3/IADD3.X/UIADD3 (verified sm_90, CUDA 13.1).
- `instructions/` — per-PTX-instruction reference files (216 files).
- `09.7.*.md` — per-instruction-family PTX spec chapters.

Workflow: when documenting a SASS instruction, first check this dir for a PTX mapping file. If none exists for that instruction family, create one by writing a small CUDA kernel → `nvcc -arch=sm_90 -O3 -cubin` → `cuobjdump -arch sm_90 -sass` → cross-reference with `tools/query_sm90.py opcode <hex>`.

## Reference (unreliable, use with care)
`~/cs/project/crucible-notes` — AI-generated RE notes on NVIDIA/other toolchains; explicitly "best-guess, not authoritative." The `ptxas/extracted/*.json` files are the most relevant cross-check (e.g. `opcode_pipeline_map.json`, `per_sm_latency_tables.json`, `encoding_*`, `opcode_master.json`). Treat these two txt dumps as the source of truth over the notes when they conflict.

# NVIDIA SASS Document

Dissecting the NVIDIA **SASS** instruction set and GPU microarchitecture
across nine architectures — Volta (**sm_70**), Turing (**sm_75**), Ampere
(**sm_80**), Ada (**sm_89**), Hopper (**sm_90**), Blackwell
(**sm_100 / sm_103 / sm_120**), and Rubin (**sm_107**) — starting from
`nvdisasm`-dumped ISA description files.

The project has six layers.

1. **Decode** the ISA: parse the dumps into queryable DBs, reconstruct encoding
   bit layouts, functional-unit grouping, and scoreboard/latency behavior, and
   write per-instruction reference docs for every compute instruction.
2. **Measure** the microarchitecture: hand-built SASS kernels + `CS2R` clock
   windows (and NCU where available) to pin down pipeline structure, register-file
   organization, scheduler/yield behavior, and memory topology per chip.
3. **Build** on top of it: a full SASS → cubin assembler with a CTypes GPU
   runner (`assembler/`), and a runtime SASS debugger (`sassdbg/`) with
   breakpoints, single-stepping, reverse execution, and per-warp private code.
4. **Simulate** sm_90, sm_100 and sm_120 cubins on the CPU with
   [semu](semu/README.md). Check numerical results, replay CUDA kernels or
   diagnose register hazards and memory races.
5. **Drive the GPU directly**: `launchprobe/` reverse-engineers the CUDA kernel
   launch protocol (driver/libcuda ↔ GPU command traffic) to the point of
   launching a cubin from a fully userspace-constructed command segment.
6. **Compile LLVM IR** directly to sm_120 SASS and cubin using
   [GlobalISel](llvm-sass/README.md). Edit instruction choices, ordering
   and register placement through the [agent interface](sassllvm/EDITING.md).

The reference material can be read directly. Each tool documents its own build and test workflow.

## Layout

| Path | What it is |
| --- | --- |
| `sm_*_instructions.txt`, `sm_*_latencies.txt` | Raw nvdisasm ISA/encoding specs + pipe/latency dumps for sm_70/75/80/89/90, Blackwell sm100/103/120, and Rubin sm_107. Grep-first; never read whole. |
| `tools/` | stdlib-only parsers → queryable JSON DBs, query CLIs, 113 per-instruction decoders, bit-accurate tensor-core model (`hmma_model.py`), test runner. |
| [`llvm-sass/`](llvm-sass/README.md) | LLVM 23 target, selection driver, build instructions and IR examples for sm_120. |
| [`sassllvm/`](sassllvm/EDITING.md) | Python compiler and JSON-lines interface. Includes [aligned register allocation and RF read-bank balancing](sassllvm/ALLOCATION.md). |
| `assembler/` | SASS → cubin assembler and `CudaModule` GPU runner. The sm_120 backend also provides Machine IR, automatic control-code scheduling, and schedule verification. [Assembler manual](ASSEMBLER_MANUAL.md) |
| `sassdbg/` | Runtime SASS debugger: instruction tracing, cuobjdump→dialect lifting, breakpoints via device-side patching, multi-warp/multi-CTA stepping, reverse execution, CLI, on-demand command injection, per-warp private heap code. |
| [`semu/`](semu/README.md) | C++20 SASS simulator for Hopper and Blackwell. Includes a cubin loader, CPU execution backends, debugger and profiler. [User guide](semu/docs/USER_GUIDE.md) · [C++ examples](semu/docs/API_EXAMPLES.md) |
| `launchprobe/` | CUDA kernel-launch protocol RE: intercepts driver↔GPU traffic (`libnvtrace.so`) and hand-builds QMD/command segments to launch cubins entirely from userspace. See `launchprobe/CONTEXT.md` + `NOTES.md`. |
| `notes/sm90/` | Hopper: 207 per-instruction docs (`instr/`) + 35 cross-cutting arch notes (`arch/`). |
| `notes/sm100/`, `notes/sm103/` | Blackwell datacenter: instruction notes, tcgen05/wgmma successor analysis, RF bank probe, `sm100/OVERVIEW.md` change summary. |
| `notes/sm120/` | GB202 (RTX 5090) microarchitecture campaign: pipeline topology, per-pipe latencies, RF banks/writeback, scheduler yield cost, L2 slices, icache, LSU/MIO/XU topology. |
| `notes/sm89/`, `notes/sm80/`, `notes/sm70/` | Ada/Ampere scalar-math pipeline characterization + register banks; Volta register banks. |
| `notes/ARCH_DIFF.md`, `notes/CONTROL_CODES.md`, `notes/CUBIN_STRUCTURE.md`, `notes/DEVICE_PRINT.md` | Cross-arch encoding/control-word synthesis, cubin ELF format spec, device printf notes. |
| `viewer/` | Vue/Vite web instruction viewer generated from the ISA JSON databases and Markdown notes. |
| `tests/` | 218 CUDA (`.cu`) kernels that force specific SASS encodings + 286 assembler round-trip / GPU probes (`tests/asm_construct/`). |
| `ASSEMBLER_MANUAL.md` | Full assembler syntax, scheduling brackets, and usage. |

## Tooling

The specs are parsed into queryable JSON DBs (gitignored, regenerable) — prefer
them over ad-hoc `grep`.

```bash
# Parse a dump pair -> JSON DB (each parser has a built-in validation gate)
python3 tools/parse_sm90.py                                    # sm90.json
python3 tools/parse_sm100.py                                   # sm100.json
python3 tools/parse_sm100.py --instructions sm_103_instructions.txt \
  --latencies sm_103_latencies.txt -o sm103.json
python3 tools/parse_sm75_80.py                                 # sm70/75/80/89 -> sm*.json

# Query (same subcommands for query_sm90.py / query_sm100.py)
python3 tools/query_sm90.py mnem <NAME>       # variants, opcodes, format, pipe
python3 tools/query_sm90.py class <name> -v   # full CLASS block
python3 tools/query_sm90.py layout <class>    # 128-bit field map
python3 tools/query_sm90.py opcode <hex|0b|int>
python3 tools/query_sm90.py enum <Name>       # modifier value map
python3 tools/query_sm90.py pipe <MNEMONIC>   # functional-unit membership
python3 tools/sm90_evidence_inventory.py --write  # sm120 evidence embedded in notes/sm90
```

`tools/decode_<mnem>.py` are minimal per-instruction decoders: extract fields
from a 128-bit encoding (lo64 + hi64) and reconstruct the SASS assembly,
validated against real cuobjdump vectors.

### Web instruction viewer

```bash
cd viewer
npm install
npm run dev
```

The header architecture selector covers sm70 through sm120. `npm run build`
first regenerates the compact browser catalog with
`python3 tools/build_viewer_data.py`, then emits a static hash-routed site in
`viewer/dist/`.

### Run a cubin on the CPU with semu

semu reads the target architecture from the cubin. The CLI builds from the
checked-in ISA tables with CMake 3.20+ and a C++20 compiler. This example
requires no CUDA toolkit, driver or GPU.

```bash
cmake -S semu -B semu/build
cmake --build semu/build --target semu --parallel 4
SEMU=semu/build/cli/semu
"$SEMU" capability --arch=sm90
"$SEMU" run --precise --summary \
  --global=0000803f000000400000000000000000 \
  --param-hex=0000000000000000080000000000000002000000 \
  tests/m2_smoke.cubin k 1 32
```

The [bundled sm_120 kernel](tests/m2_smoke.cu) computes `y = 2*x + 1`.
The input floats 1 and 2 start at byte 0 of simulated global memory.
The output starts at byte 8. The returned `global` field should be
`0000803f00000040000040400000a040`, with 3 and 5 in the last two words.

| Mode | When to use it |
| --- | --- |
| `--precise` (default) | Check rounding, conversions and [matrix arithmetic](semu/docs/MATRIX.md) against reference outputs. |
| [`--fast`](semu/docs/FAST_BACKEND.md) | Run larger grids with CPU workers, masked SIMD and optional LLVM JIT. Floating-point results may differ. |
| [`--mechanism`](semu/docs/MECHANISM.md) | Investigate issue order, scoreboard waits, barriers and races. Add `--issue-trace` to inspect individual warp instructions. |

Mechanism timing is approximate. In particular, the model can miss short
sm_90 BMMA accumulator dependencies and does not predict BGMMA throughput
across tile sizes. See [Triton replay](semu/docs/TRITON.md) for offline
operator tests and the [H800](semu/docs/H800.md) and [B200](semu/docs/B200.md)
reports for hardware comparisons.

### LLVM IR to SASS

With LLVM 23 development libraries and `llvm-tblgen` on the build machine,
run these commands from the repository root.

```sh
cmake -S llvm-sass -B build/llvm-sass -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DLLVM_DIR="$(llvm-config --cmakedir)"
cmake --build build/llvm-sass -j6
python3 -m sassllvm llvm-sass/examples/vadd.ll --schedule tuned
python3 -m sassllvm llvm-sass/examples/vadd.ll --emit cubin -o build/vadd.cubin
```

The [backend guide](llvm-sass/README.md) covers Clang IR, inline SASS and
hardware tests. See the [agent editing example](sassllvm/EDITING.md#first-edit),
[RTX 5090 scheduling measurements](experiments/sm120_schedule/snapshot-results.md)
and [中文快速上手与验证记录](llvm-sass/VALIDATION.md).

### Assembler and GPU tests

This sm_120 kernel writes one word to device memory. The assembler fills in
the control codes, including the scoreboard wait for the address loaded by
`LDC.64`.

```python
from assembler import CudaModule, assemble

source = """#fn write_word(out<8>) {
    LDC.64 {R2,R3}, #param(out);
    MOV R4, 42;
    STG.E [{R2,R3}], R4;
    EXIT;
}"""
mod = CudaModule(assemble(source, arch="sm120", auto_schedule=True))
ptr = mod.devmem_alloc(4)
try:
    mod.launch("write_word", grid=(1,), block=(1,), args=[ptr])
    mod.synchronize()
    assert int.from_bytes(mod.device_read(ptr, 4), "little") == 42
finally:
    mod.devmem_free(ptr)
```

Use `schedule_sass(source)` to inspect the generated control brackets.
The scheduler keeps instruction order and physical register assignments,
solves issue gaps across control-flow paths, and allocates scoreboard claims
and waits. For a kernel lifted from a cubin, import its native controls before
erasing them. Machine IR can then preserve a copy group's threshold and full
waits when assigning a new scoreboard. The caller supplies memory-order
dependencies and ensures shared tiles are safe to read or overwrite.
[Automatic control codes](ASSEMBLER_MANUAL.md#51-automatic-control-codes)

```python
from assembler import import_sass

scheduled = import_sass(source).schedule()
scheduled.verify_schedule()
print(scheduled.to_mir())  # SSA values, physical registers, and control attributes
```

RTX 5090 regressions compare rescheduled kernels with their native outputs.
They cover cuBLAS GEMM, CUTLASS, and both causal and noncausal FlashAttention
v2 forward kernels, including a partial final tile.
[Machine IR](ASSEMBLER_MANUAL.md#machine-ir) · [cuBLAS TF32 probe](tests/asm_construct/probe_cublas_tf32_schedule.py) · [CUTLASS replay](notes/sm120/cutlass_79bcd_schedule.md) · [FlashAttention results](notes/sm120/flash_attn_v2_fwd_schedule.md)

```bash
python3 tools/parse_sm120.py         # generate sm120.json for scripts that read the raw database
python3 tools/run_tests.py -j 5      # run timing-sensitive tests serially
```

### Fuzz sm120 schedules on the GPU

The [schedule fuzzer](tests/asm_construct/probe_schedule_fuzz.py) packs
independently seeded programs into a one-warp kernel. Run on
sm120, or add `--cpu-only` to generate, schedule and check the encodings.

```bash
python3 tests/asm_construct/probe_schedule_fuzz.py --seed 0 --cases 128 --regs 8 --length 96 \
    --modes scheduled reuse experimental
python3 tests/asm_construct/probe_schedule_fuzz.py --tail iadd3-iadd3 --mio-rate 0.65 \
    --modes scheduled experimental --reps 16
python3 tests/asm_construct/probe_schedule_fuzz.py --tensor-rate 0.25 --regs 16 \
    --cases 64 --modes scheduled reuse experimental
python3 tests/asm_construct/probe_schedule_fuzz.py --tail mma-mma --tensor-ops hmma imma qmma
python3 tests/asm_construct/probe_schedule_fuzz.py --seed 0 --tensor-rate 0.2 \
    --modes scheduled reuse experimental --randomize 3 --schedule-seed 31
python3 tests/asm_construct/probe_schedule_fuzz.py --memory --cases 32 --tensor-rate 0.2 \
    --modes scheduled reuse experimental --randomize 3 --randomize-fields all --sb-count 2
python3 tests/asm_construct/test_schedule_fuzz.py --gpu
```

The reference uses DRAIN, no reuse and `req={0,1}` on every instruction.
It claims SB0 for programmable write fields and SB1 for programmable read
fields. Two launches with different output fills must agree. The scheduled
versions preserve PCs, operands and all bits outside [124:105]. The `reuse`
mode enables the reuse planner, while `experimental` independently selects
the [optional RAW rules](assembler/latencies/sm120.raw-gap-rules.json).
The GPU regression checks two accumulations of all-ones fragments against
known results for all ten tensor forms. It also deliberately shortens an
IADD3 dependency to W2 to check that the comparison detects a stale result.

`--randomize N` adds N [Machine IR variants](ASSEMBLER_MANUAL.md#randomizing-a-machine-ir-schedule)
per mode, keeping the original candidate as a control. With `--schedule-seed 31`
and `--randomize 3` the seeds are 31, 32 and 33. To isolate
one field, use `--randomize-fields stalls` or `--randomize-fields end-groups`.
The default varies both. The probe checks the allowed bit changes against
each parent cubin and counts changed fields. To replay a timing variant
such as `reuse.seed-32`, keep the same case seed and batch layout and pass
`--modes reuse --randomize 1 --schedule-seed 32`.

Use `--randomize-fields scoreboards` to sample physical claims, co-claims,
wait locations and wait-then-reclaim. The stall solver runs again for each
allocation. Use `all` to also vary stalls and END_GROUP on that solution.
`--sb-count 1..6` selects a fixed pool size for these variants. A dual
read/write claim requires two distinct counters, including in `--memory`.
With `--sb-count 2`, any 15 consecutive case seeds visit every physical
pair. With `--sb-count mixed`, 57 consecutive cases visit every subset of
size 2 through 6 once per schedule seed. The pool order is shuffled and
the allocator seed depends on both the case and schedule seeds. Different
modes share these choices. Changing the batch size preserves the choices
but can move the instructions. To replay runs from before this change,
pass `--shared-sb-seed` with a fixed size.

```bash
python3 tests/asm_construct/probe_schedule_fuzz.py --memory --cases 57 \
    --randomize 2 --randomize-fields all --sb-count mixed \
    --modes scheduled reuse experimental --length 96 --tensor-rate 0.2 --mio-rate 0.55
```

The `sb.pool.025` counter records selection of SB0, SB2 and SB5.
`sb.used.025` counts bodies that actually claim exactly those counters.
Small programs may leave some counters unused. `sb.dual.25` counts a write
claim on SB2 and a read claim on SB5 in one instruction. `sb.multiwait.025`
counts instructions waiting on that exact set. Usage, dual claims and
wait masks come from encoded randomized bodies, excluding harness drains.
The report counts changed claim and req fields, dual claims, multi-counter
waits, reclaims and co-claims (`shared`). These are static counts in the
encoded schedules. The `rd.<opcode>` counts show which late reads are tested.
The final JSON's `sb_coverage` summarizes distinct combinations by size,
with `dual` counting ordered pairs.
The separate `test_schedule_fuzz.py --gpu` regression runs independent
LDG bursts on each single-counter pool. It also checks all 63 nonempty req
masks by issuing one LDG per selected counter with a single combined wait
on the first consumer, then comparing all results with DRAIN.

`--memory` adds 47 instructions before the random body in each case.
The window mixes independent LDG, LDS, LDC, MUFU, SHFL, BREV and DMMA.
Hot LDGs reuse input rows loaded by the prologue. Scattered LDGs rotate
across a 128 MiB read-only arena with distinct lane and bank values
(256 MiB allocation for alignment). This biases cache residency without
guaranteeing a miss. The window overwrites a load address, then tests
cold-to-hot WAW with both full and partial lane masks. Each STG, STS and
STL writes a private 64- or 128-bit slot, followed by writes to the address
and one data word in random order. Both the primary and alternate slots
are checked, including lanes that skipped the store. Only initialized,
bounded addresses participate. The independent GPU regression also checks
known per-lane results for these memory cases.

`--tensor-rate` sets the probability of an MMA in the random prefix. It
defaults to zero to preserve existing seeds. `--mio-rate` applies to the
remaining instructions. `--tensor-ops` selects dense forms for the prefix
and directed tails. The choices are `hmma` (BF16), `hmma-f16`, `hmma-tf32`,
`imma` (S8), `imma-u8`, `qmma`, `qmma-sf`, `mxqmma`, `omma` and `dmma`.
All use aligned register groups and a full warp. IMMA uses `UPT` to include
the accumulator. Block-scaled forms use GPR scales and selector `URZ`.

Use `--tail mma-mov` to read a result word, `mov-mma` to overwrite an
accumulator input, or `mma-mma` to repeat a live accumulation. These work
even at zero tensor rate. Fixed MMA dependencies can require up to 29
cycles. The generator adds NOPs where needed for encoding space, including
the reduced stall range with reuse. All versions share that layout.
`--length` excludes these NOPs. The `tail_gap` counters sum encoded stalls
across the final tensor pair including padding. DMMA uses scoreboard
claims and waits, so its encoded gap excludes the dynamic wait.

Each case initializes its own GPR, uniform and predicate inputs. Random
loads read a private immutable input region. `--tail` forces a specified
RAW pair at the end of the random body. The summary reports the
actual encoded stall of the penultimate instruction in each mode. Each
case compares its final register state and, with `--memory`, the
captured burst results and intermediate stores. Later writes can still
hide errors in the random body. The reference is an empirical check for
these forms. The generator excludes asynchronous copy protocols and
concurrent writes.

Use [structured CFG fuzzing](notes/sm120/schedule_fuzz_cfg_zh.md) to
prepend a branch or bounded loop to each case. The default stays linear.
`--cfg mixed` cycles through `diamond`, `if`, `loop`, `nested`, `loop-if`
and `lane-loop`. Pass a shape directly to focus on it. Each CFG runs
through the scheduler as one unit. Directed loads, stores and overwrites
span branch joins or loop backedges. A host oracle checks each lane's
path, trip count and selected results in the DRAIN snapshot. A separate
GPU process runs each batch with a 60-second timeout (`--cfg-timeout`).

```bash
python3 tests/asm_construct/test_schedule_fuzz_cfg.py --gpu
python3 tests/asm_construct/probe_schedule_fuzz.py --cfg mixed --cases 42 \
    --memory --length 32 --tensor-rate .25 --mio-rate .55 --guard-rate .3 \
    --modes scheduled reuse experimental --randomize 2 --randomize-fields all --sb-count mixed
```

The default CFG allocator waits before each ordinary claim. Add
`--cfg-scoreboards both` to compare it with [bounded sharing](ASSEMBLER_MANUAL.md#bounded-cfg-scoreboard-sharing)
in the same batch. Both policies use the same physical SBs and reuse bits.
Each pair may differ in req, stall and END_GROUP. The `cfgsb` counters
describe static schedule sites across candidates. `cross_block` counts
claims sharing a live counter along a CFG path that crosses a block boundary,
including the `backedge` subset. Use `--cfg-uniform-loop` for a fixed-trip
loop with an explicit group-wide branch and an independent header load.

```bash
python3 tests/asm_construct/test_cfg_scoreboards.py --gpu
python3 tests/asm_construct/probe_schedule_fuzz.py --cfg loop --cfg-uniform-loop \
    --cfg-scoreboards both --tensor-rate 1 --randomize 3 --randomize-fields all --sb-count 2
```

The [RTX 5090 paired run](notes/sm120/schedule_fuzz_cfg_zh.md) covered
3,544 seeds and 85,942 launches without a mismatch. Bounded sharing cut
static req bits by 34.27%. At 55,263 claim sites an earlier claim on the
same SB could reach the site across a block boundary without a wait.
The uniform-loop probe separately covered 276 sites across backedges.
These counts measure schedule coverage. Runtime speedup remains unmeasured.

The first mismatch stops the run and saves `report.json`, complete SASS,
cubins and binary buffers under `--artifacts` (default `schedule-fuzz-failures/`).
Use the report's `reproduce` command to regenerate the full batch with the
original PCs. Each snapshot stores one little-endian row of 32 lane words
per register, in case order, starting with the GPR pool at R8, followed by
UR8–UR11, P0, P1 and UP0. CFG cases add 11 directed result rows listed
in `schedule_fuzz_cfg.ROWS`. Memory cases append R180–R198, then STS and
STL readbacks (primary then alternate, four rows each). The final two STG
slots are read directly as 32 contiguous four-word lane records per slot.
The first mismatch identifies the case, lane and register or store component.

### SM120 scheduler validation with Triton

On an RTX 5090, **11,507 upstream Triton 3.7.1 tests passed with both
native and rescheduled cubins**, with no additional failures after
rescheduling. The passing tests launched 11,979 distinct kernel images
38,161 times per phase. Every image had at least one changed control word.

| Upstream selection | Passed with launches | Passed without launches | Skipped | Failed in both |
|---|---:|---:|---:|---:|
| Language `test_core.py` | 8,030 | 957 | 347 | 2 |
| Language `test_standard.py` | 177 | 0 | 0 | 0 |
| Matmul, descriptors, Gluon, conversions and other regressions | 3,300 | 860 | 10,437 | 39 |
| **Total across 15 files** | **11,507** | **1,817** | **10,784** | **41** |

The scheduler changed 2,977,087 of 4,758,376 static instruction words in
the passing images. All bits outside the control fields matched. The tests
exposed an FP64 stale operand after a spill and a missing issue gap from
`BAR.SYNC.DEFER_BLOCKING` to `UTMASTG`. Both fixes were checked on hardware.

This validates control generation for a fixed instruction order and register
assignment. Replay still imports selected completion and counter dependencies
from native controls. Code reachable only through a call retains its original
words. An LLVM backend must supply those protocol dependencies and schedule
the callees. See the [results, exclusions and reproductions](notes/sm120/triton_test_core_handoff_zh.md)
and [inputs required from the compiler](notes/sm120/auto_scheduler_required_inputs_zh.md).

### Run Triton correctness tests against rescheduled cubins

Use a Python environment with CUDA PyTorch, Triton, NumPy and pytest, and put
`cuobjdump` on PATH. The runner has been exercised with Triton 3.7.1 on an
RTX 5090. Pass the upstream pytest path, node ID, or selection after `--`.

```bash
python tools/port_validate.py pytest --output /tmp/portval --timeout 300 -- -q tests/triton/test_masked_add.py

# With TRITON_SRC pointing to a Triton 3.7.1 checkout
python tools/port_validate.py pytest --output /tmp/portval --jobs 8 -- \
  -q "$TRITON_SRC/python/test/unit/language/test_core.py" -k 'test_trans_4d'
```

The CLI runs the same selection in two fresh pytest processes. It clears
the run's private Triton compile cache between phases and reschedules the
retained native cubins offline. The second process replaces each cubin at
CUDA module load, including cache hits. Both use the test's own fixtures,
launcher, and reference assertions. Python, NumPy and PyTorch receive the
same per-test seeds. A validated case passed both runs and dispatched the same
native image identities the same number of times. This checks each output
against the test's oracle. Use numerical correctness tests for numerical coverage.

Both `port_validate.py schedule` and `port_validate.py pytest` accept
`--cfg-scoreboards bounded` to exercise the experimental policy at kernel
entry. Place it before the pytest `--` separator. The runner keeps
`scheduled.bounded.cubin` and `schedule.bounded.json` separate from the
default replacement and records the requested policy in its reports.

The [paired Triton 3.7.1 results](notes/sm120/schedule_fuzz_cfg_zh.md)
cover `test_core.py` and `test_standard.py`. Neither suite gained a failure.
In core, 125 validated images had a potential cross-block co-claim. The
report separates these paths from kernels where only unreachable padding
after EXIT triggered the multiblock allocator.

Each run prints its output directory. `report.json` lists per-case status
and totals. Phase logs and JSONL events include the last test started before
a timeout. The `kernels/` directory contains the native and replacement cubins
and each scheduler report. A scheduler failure, differing launch coverage,
failed pytest process, or zero validated tests produces a nonzero exit code
for CI. Tests with zero launches are listed separately. The load/launch hooks
cover one serial pytest process per phase on sm120. Tests that dispatch in
other processes or exclusively replay prebuilt CUDA graphs need a separate
coverage mechanism. `--timeout` is in seconds per phase.

### sassdbg (runtime debugger)

```bash
python3 -m sassdbg.cli --cubin x.cubin [--func F] [--grid G] [--block B]
```

Lift any cubin kernel to the assembler dialect, patch in breakpoints
(CALL/JMP-based, per-warp private code images — zero register reservation),
single-step divergent groups through BSSY/BSYNC/WARPSYNC/BAR, dump/set
registers of parked warps, and replay execution backwards from a warp-level
write-set trace (`sassdbg/wtrace.py` + `sassdbg/reverse.py`).

## Key facts about the ISA

- Each SASS instruction is **128 bits / 16 bytes** = hi64 `[127:64]` + lo64
  `[63:0]` (the file header's `WORD_SIZE 64` is a lie; Volta/Turing dumps are
  64-bit pairs of the same layout).
- Opcode is a **13-bit** field: `{bit[91], bits[11:0]}`.
- Registers: 8-bit GPR (`0xFF` = `RZ`), 6-bit uniform (`UR0`–`UR63`).
- Predicates: 3-bit (`PT` = 7) plus a 1-bit negate flag.
- Field names encode bit position: `BITS_<width>_<hi>_<lo>_<name>` (MSB:LSB).
- The **control/scheduling word** (`FUNIT uC` bit map) is stable across
  sm_90 → sm_120 — same control fields at the same bit positions.
- The scheduling bracket's `yield` bit is a warp-switch hint and the switch
  itself costs one dead issue cycle (verified on GA100, AD102, GB202).
  On sm_120, the end-group encoding excludes the three opex reuse bits.
  Scaled MMA encodes [Rh reuse separately](ASSEMBLER_MANUAL.md#machine-ir).

## Status

| Arch | Coverage |
| --- | --- |
| sm_90 (Hopper) | 197/207 compute instructions documented; 171 instr + 34 arch notes; 113 decoders validated on cuobjdump vectors |
| sm100/sm_103 (Blackwell DC) | 21 instr + 10 arch notes; sm_90→sm100 change analysis (`OVERVIEW.md`); B300 assembler target + RF probe |
| sm_120 (GB202) | Microarchitecture campaign: pipe topology/latency map, RF banks, scheduler/yield, memory hierarchy; 158 instruction notes plus architecture/topic notes |
| sm_80 / sm_89 | Scalar-math pipeline structure measured end-to-end (per-pipe rates, conflict matrices, scheduler quirks, FP64 placement) |
| sm_70 / sm_75 | Encoding DBs + register-bank notes; Volta assembly probes |
| sassdbg | Milestones M1–M11 complete (trace, lift, breakpoints, multi-warp, stepper, reverse, CLI, command injection, warp-private code) |
| [semu](semu/README.md) | Multi-architecture M1 supports sm_90, sm_100 and sm_120 in all three modes. [Validation results and known limits](SIM_PLAN.md#多架构里程碑-m1) |

Major microarchitecture topics in `notes/`: control codes and scoreboards,
memory model (incl. L2 NUMA on H800), tensor cores (HMMA pipeline, wgmma,
tcgen05, bit-accurate FDA model), TMA/mbarrier pipeline, CBU convergence state,
shared-memory bank conflicts, cubin/ELF structure, per-chip pipeline topology
and register-file organization, and scheduler/yield semantics.

See `AGENTS.md` for the spec-layout guide and the per-instruction
documentation recipe.

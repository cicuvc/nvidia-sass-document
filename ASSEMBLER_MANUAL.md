# NVIDIA SASS Assembler — Syntax, Features & Usage Notes

The `assembler/` package is a hand-written SASS parser,
matcher and encoder that turns source text into loadable cubin bytes, plus a
CTypes CUDA runner for executing those cubins on a GPU and a scoreboard
dependency checker.  It supports **sm_70/sm_80/sm_90/sm_100/sm_103/sm_120** ISA
databases (default `sm120.json`; select another with `arch=`); every SASS
instruction is **16 bytes / 128 bits**
(hi64 + lo64), regardless of the `WORD_SIZE 64` header line.

---

## 1. Entry points

For LLVM IR and bitcode inputs, start with the [sm_120 compiler](llvm-sass/README.md).
Its [agent interface](sassllvm/EDITING.md) supports transactional edits and uses
the assembler functions below for the final physical schedule and cubin.

| Function | Returns | Purpose |
|---|---|---|
| `assemble(source, kernel_name="", check_deps=True, strict_deps=False)` | `bytes` (cubin) | Full pipeline. Accepts a `#fn` kernel or standalone instructions (kernel_name required for the latter). |
| `assemble_kernel(source, check_deps=True, strict_deps=False)` | `AssembleResult` | Like `assemble` for a `#fn` block; also gives `.encoded` (list of `(lo64, hi64)`) and `.params`. |
| `assemble_flat(source)` | `list[(lo64, hi64)]` | Parse + encode only, no ELF. Fast for decoder/round-trip tests. |
| `import_sass(source, *, controls="observed", instruction_inputs=None, indirect_targets=None, required_reuse=None, scoreboard_streams=None, completion_waits=None, native_protocol=False)` | `MachineFunction` | Import sm120 assembler-dialect SASS, inspect physical register SSA and re-emit complete controls. See [Machine IR](#machine-ir). |
| `plan_reuse(function, *, required_reuse=None)` / `function.plan_reuse()` | `ReusePlan` | Conservatively add opex A/B/C reuse, preserve native reuse, enforce required operands, and report rejected candidates. |

`AssembleResult` fields: `code` (cubin bytes), `kernel_name`, `encoded`,
`params` (`[(ordinal, 0x380+ordinal, size)]`).

Architecture selection examples:

```python
cubin_b200 = assemble(source, arch="sm100")  # B200 / sm_100(a)
cubin_b300 = assemble(source, arch="sm103")  # B300 / sm_103(a)
cubin_rtx = assemble(source, arch="sm120")   # RTX Blackwell
cubin_hopper = assemble(source, arch="sm90")
```

`sm100`, `sm103` and `sm120` share the Blackwell parameter/cache-descriptor ABI but
emit different ELF architecture flags and use different instruction DBs.

CLI: `python -m assembler.sass_asm input.sass [-o out.cubin] [-n kernel] [--dump-text ...] [--strict-deps] [--no-check-deps] [--debug-tokens]`.

---

## 2. Kernel declaration

```
#fn my_kernel(out<8>, flag<4>) {
    ... instructions ...
}
```

- Parameters: `name<size>` where **`size` is the parameter's byte width in the
  kernel parameter block** — 8 for a pointer, 128 for a `__grid_constant__
  CUtensorMap — **not** the size of the buffer a pointer points at** (allocate
  buffers with `CudaModule.devmem_alloc`, don't write that size here).  Layout
  is computed with natural alignment (≤8 bytes, min 4) from a `param_base` of
  `0x380`.  Inside the body, `#param(name)` resolves to the parameter's
  `c[0x0][offset]`.
- **`#spec_const(NAME)`** resolves to a fixed const-bank slot; the only one
  defined is `SLOT_DEFAULT_CDESC` = `c[0x0][0x358]`, the per-kernel default
  cache descriptor used as `desc[...]` for global accesses.
- **`#pragma NAME(value)`** sets kernel attributes: `MAXREG_COUNT`,
  `SHARED`, `FRAME_SIZE`, `SHADER_TYPE`, `NUM_MBARRIERS`, `MBARRIER_*`.  These flow into
  the ELF pragma/metadata.  An explicit `MAXREG_COUNT` is authoritative and
  sets both the entry REGCOUNT and per-kernel maximum-register metadata; this
  distinction matters for `USETMAXREG`/PTX `setmaxnreg`, whose CTA-pool
  accounting starts from that entry allocation.  Without the pragma, the
  assembler conservatively grows REGCOUNT from decoded GPR operands.
- **`#pragma CONSTANT3(0x...)`** embeds 1 to 65536 bytes in the module's
  `.nv.constant3` section. Supply one hex pair per byte in increasing
  address order, including leading zeros. For example,
  `#pragma CONSTANT3(0x0000803f)` makes `LDC R0, c[0x3][0x0]` load the
  FP32 bit pattern for 1.0. Indexed loads use byte offsets in a GPR.
  The image is independent of the launch parameter block in bank 0.
- **`#pragma FRAME_SIZE(n)`** declares the per-thread local frame of a
  leaf kernel in bytes. Use a nonnegative multiple of eight. Zero and
  omission emit identical metadata. The [LLVM allocator](sassllvm/ALLOCATION.md)
  supplies this value automatically when it inserts local spills.
- Layout-sensitive EIATTR lists are generated from the final instruction
  stream. `EXIT_INSTR_OFFSETS` comes from every `EXIT`, and
  `INT_WARP_WIDE_INSTR_OFFSETS` comes from every `VOTEU`/`REDUX`.  The legacy
  `INT_WARP_WIDE_OFFSETS(...)` pragma is accepted only when it exactly matches
  the inferred list, so edits cannot silently leave stale metadata.
- **`#coop_group`** marks the next real instruction for
  `COOP_GROUP_INSTR_OFFSETS`; it occupies no bytes and may appear before a
  label.  `#coop_group(mask_regid)` additionally supplies the paired
  `COOP_GROUP_MASK_REGIDS` value; the default is `0xffffffff` (no explicit
  mask GPR).  Legacy numeric `COOP_GROUP_INSTR_OFFSETS(...)` and
  `COOP_GROUP_MASK_REGIDS(...)` pragmas remain supported, with count and
  annotation-consistency checks.
- Closed-set assembler builtins use the `#!name(...)` spelling.  They are
  implemented by the assembler; there is no user-defined macro language,
  textual substitution, recursion, or runtime call.  The initial TMEM
  allocation scope is:

  ```sass
  #!tmem_alloc_1cta(UR5, 32)
  // use the TMEM base written to shared memory at [UR5]
  #!tmem_dealloc_1cta(UR5, 32)
  #!tmem_relinquish_alloc_permit_1cta()
  ```

  All three directives are warp-level collectives and must currently appear
  exactly once in that order, with the same shared-address UR and column
  count.  In a multi-warp CTA only the owner warp executes them; CTA
  publication/quiescence barriers remain explicit user code.  Supported
  allocation sizes are 32, 64, 128, 256, and 512 columns.  The builtin
  silently selects the allocator lowering from the kernel's entry-fragment
  ABI.  The default/explicit
  `AT_ENTRY_FRAGMENT_TMEM_CTA1` contract uses V1 (`reserved+0x40` phase and
  the combined occupied/head bitmap at `+0x50`); adding
  `#pragma AT_ENTRY_FRAGMENT_TMEM_CTA1_V2(1)` selects V2 (separate occupied
  range and allocation-head masks at partition `+0x14/+0x18`, phase at
  `+0x1c`) without changing builtin source.
  On sm103 the B300 hardware accepts the actual V2 deallocation protocol but
  its `+0x14` occupied-range state does not satisfy the older sm100 software
  guardrail; the assembler therefore omits that one diagnostic trap while
  retaining the independent `+0x18` allocation-head check.  Hardware coverage
  currently includes 32-column V1/V2 (including sm103 V2) and 512-column V1;
  the intermediate widths and 512-column V2 have static lowering coverage but
  still require independent silicon validation before use in fault-sensitive
  experiments.
  Selecting both is an error.  Expansion happens before label/EIATTR layout
  and allocates scratch only from registers/predicates/scoreboards unused
  anywhere else in the kernel.  Resources are reused between the three
  non-overlapping builtins; insufficient scratch is a compile-time error.
- The initial mbarrier builtins cover the common explicit-phase lifecycle:

  ```sass
  #!mbarrier_init(UR6, 1)
  #!mbarrier_arrive(UR6)
  #!mbarrier_wait(UR6, 0)
  // the next automatically re-armed phase
  #!mbarrier_arrive(UR6)
  #!mbarrier_wait(UR6, 1)
  ```

  `UR6` holds the shared-memory address.  `mbarrier_init` accepts a 20-bit
  immediate expected-arrival count, elects one lane in the active warp to
  initialize the physical 64-bit state, and warp-synchronizes before return.
  In a multi-warp CTA the caller must still restrict initialization to one
  owner warp and provide CTA publication ordering.  `mbarrier_arrive` performs
  one ordinary arrival per active lane and deliberately discards the returned
  token.  `mbarrier_wait` takes a manually specified phase/parity immediate
  (`0` or `1`), converts it to the `PHASECHK` bit-31 representation, and polls
  until completion.  Its slow path follows the native suspend-hint pattern
  (`TRYWAIT` → predicated `NANOSLEEP.SYNCS` → `PHASECHK`) so a waiting
  execution group does not monopolize a divergent warp. The expansion uses two
  scratch scoreboards for source release and predicate completion. It drains
  both before returning the scratch registers to the caller. Syntactically
  distinct init-address URs infer the minimum `NUM_MBARRIERS`; an explicit
  smaller value is rejected.
- **CTA reductions** use `BAR.RED.POPC 0, P0` then `B2R.RESULT R2` for
  the count, or `BAR.RED.AND 0, P0` / `BAR.RED.OR 0, P0` then
  `B2R.RESULT RZ, P1` for a predicate. The scheduler accepts these blocking
  forms with an immediate slot and all CTA threads. Keep the result read
  next to the reduction. Another barrier can replace the
  [latched result](notes/sm120/arch/named_barrier_state.md).
- **`BAR.SYNC` requires a reconverged warp.** If preceding control flow split a
  warp into multiple execution groups, execute its matching `BSYNC` or an
  appropriate `WARPSYNC` before the CTA barrier. Having every group eventually
  execute the same static `BAR.SYNC` is not equivalent and has produced CUDA
  error 719 on B200. The TMEM allocation builtins reconverge their internal
  elected-owner branch before returning, but they cannot repair divergence in
  the caller surrounding them.
- **`#def_label(name)`** defines a label; **`#label(name)`** references one
  (used as the target of `BRA`, `BSSY`, `BSSY`-style branches).  A bare
  `name:` also defines a label.
- Bare labels (`.L_x:`) and `#def_label` are legal; control-flow targets use
  `#label(...)`.

Example used throughout the tests:

```
#fn k(out<8>) {
    LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
    LDC.64 {R6,R7}, #param(out);[1:7:{}:1:0]
    LDG.E.128 {R16,R17,R18,R19}, desc[{UR4,UR5}][{R6,R7}+0x0];[5:7:{0,1}:8:1]
    ...
}
```

---

## 3. Instruction syntax

```
[@[!]Px] MNEMONIC[.MOD]... op1, op2, ... ;[wr:rd:{req}:stall:yield[:batch_t]]
```

- **Predicate guard**: `@P0`, `@!P3`, `@PT` before the mnemonic.
- **Modifiers**: dot-separated, order-insensitive per matcher (`LDG.E.128`,
  `HMMA.16816.F32.BF16`, `QMMA.SF.16832.F32.E4M3.E5M2.E8`, …).
  Modifiers that the ISA `FORMAT` prints beside an operand are written in the
  same mnemonic modifier list in this dialect.  For example collector-A use is
  `UTCHMMA.1CTA.A_REUSE.A_KEEP gdesc[…], …`, not a suffix on `gdesc[…]`.
- **Operands** are comma-separated and match the instruction's `FORMAT`
  slots by type.

### 3.1 Operand kinds

| Kind | Example | Notes |
|---|---|---|
| Register | `R4`, `RZ` | `RZ` = 255, always means the zero register |
| Register group | `{R2,R3}`, `{R16,R17,R18,R19}` | See §4 — **mandatory for 64/128-bit operands** |
| Uniform register | `UR4`, `URZ` | Architecture-dependent encoding; sm_120 exposes UR0–UR79 and encodes URZ as 255 |
| Uniform-indexed GPR | `R[UR4]` | GPR number/group base comes from UR4; used by indexedRF MOV/HMMA |
| Predicate | `P0`..`P6`, `PT` | guard = `@Px` |
| Uniform predicate | `UP0`..`UP6`, `UPT` | used by some MMA/async forms |
| Special register | `SR_TID.X`, `SR_CLOCKLO`, … | via `S2R` |
| Const-bank | `c[0x0][0x358]`, `c[0x3][0x20]` | direct constant access |
| Cache descriptor | `desc[{UR4,UR5}]` | descriptor + address (global accesses) |
| Memory | `[R6.64+0x10]`, `[R6+0x10]`, `[UR4+0x0]` | address operand |
| Barriers | `B0`..`B15` | `B15` is special (global barrier) |
| Scoreboard | `SB0`..`SB5` | as `&req=` / `&rd=` forms where applicable |
| Immediate | `0x400`, `1`, `-1`, `0f3F800000` | `0f` + 8 hex digits = raw FP32 bits |

Register and register-group operands may carry instruction-specific suffixes.
For `FHADD` and `FHFMA` (and their uniform forms), `.H0` and `.H1` select
the low or high half of source A. `FHFMA` also selects source B independently.
For example, `FHFMA.BF16 R3, RZ, R57.H1, R2` uses the high half of R57.
Dense IMMA uses `.ROW` on its A group and `.COL` on its B
register, for example
`IMMA.16816.U8.U8 {R32,R33,R34,R35}, {R16,R17}.ROW, R20.COL, {R24,R25,R26,R27}, !UPT`.

### 3.2 Scheduling bracket

`[wr:rd:{req}:stall:yield[:batch_t]]`

- `wr` / `rd` — destination / source scoreboard (SB0–SB5, **7 = "none"**;
  **6 does not exist** and is rejected).
- `req` — comma-separated set of scoreboards to wait on before issue
  (`{0,1,4}`), encoded as a 6-bit BITSET (bits > 5 rejected).
- `stall` — on sm_120 ordinary Wn encodes 1–11, and WnEG encodes 1–15.
  `stall=0,yield=1` selects the distinct DRAIN code.
- `yield` — 0/1 (`?trans`-style yield hint).
- `batch_t` — optional 6th field (0–5).

`usched_info = stall + 16` when `yield == 0`, else `stall`.  The matcher
checks the resulting `opex` against the instruction's `TABLES_opex_*`; an
illegal combination raises `EncodeError: ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR`.

---

## 4. Register groups (the most important gotcha)

**Every 64-bit or 128-bit operand must list ALL its registers explicitly:**
`{Ra,Rb}` for 64-bit, `{Ra,Rb,Rc,Rd}` for 128-bit. Wide MMA accumulator
operands list the full group too: 8 registers for `HGMMA.64x16x16`, and
16/32/64/128 registers for the larger `HGMMA.64xNx16` shapes (e.g.
`{R24,…,R55}` for `64x64x16`). Legacy/implicit forms are rejected by the
matcher:

- `MOV.64 R0` ✗ → `MOV.64 {R0,R1}` ✓
- `LDC.64 R6` ✗ → `LDC.64 {R6,R7}` ✓
- `STG desc[UR4][R6.64+0x0]` ✗ → `STG desc[{UR4,UR5}][{R6,R7}+0x0]` ✓
- `LDG.E.128 R16` ✗ → `LDG.E.128 {R16,R17,R18,R19}` ✓

Notes:
- A **single register where a 64/128-bit operand is expected** raises the
  "list every register explicitly, e.g. `{R3,R4}`" error, not a silent
  reinterpretation.
- `RZ` is the exception: it encodes as 255 and is never expanded.
- **cuobjdump still *prints* the scalar shorthand** (`HMMA.16816.F32.BF16 R4, R4, R2, R8`,
  `LDG.E.128 ...`); the explicit-group requirement applies to the assembler
  *source dialect* only.  The `tools/decode_*.py` decoders accept the printer
  form.

---

## 5. Dependency checker (`sass_depcheck`)

`assemble`/`assemble_kernel` run a scoreboard/Raw/WAW dependency analysis by
default (`check_deps=True`).  It builds a CFG, classifies each instruction
via the spec's `INSTRUCTION_TYPE`/scoreboard properties, and reports:

- **missing_req** — a consumer reads a register produced by an instruction
  whose scoreboard isn't covered by the consumer's `req` set.
- **stall_too_small** — a true-dependency with insufficient stall.
- **war / raw hazards** around scoreboard reuse.

Diagnostics are printed to stderr in the form

```
[depcheck] k line:4 [missing_req] IADD3 R2, R0, R1, RZ: reads R0 produced by inst 0 (wr=SB0) ...
```

`line:N` is the 1-based source line of the offending instruction.  Warnings
are non-fatal; `strict_deps=True` turns them into errors.  `--no-check-deps`
skips the pass.

**Practical rule**: every producer you read must appear in the consumer's
`req`.  A classic trip-up in the test kernels is an LDG whose *address*
depends on a `S2R` (SB4), a `LDC` (SB1) *and* a desc load (SB0) — the LDG
must carry `req={0,1,4}`; a later store reading the loaded data needs
`req` covering the LDG's scoreboard too.

### 5.1 Automatic control codes

On sm_120, pass `auto_schedule=True` to `assemble`, `assemble_kernel` or
`assemble_flat`, or use `python3 -m assembler.sass_asm --auto-schedule input.sass`.
Terminate each instruction with a semicolon. To inspect the controls before encoding:

```python
from assembler import schedule_sass

print(schedule_sass("FFMA R8,R2,R3,R4; NOP; FFMA R9,R8,R2,R3;"))
# FFMA R8,R2,R3,R4;[7:7:{}:1:0] NOP;[7:7:{}:3:1] FFMA R9,R8,R2,R3;[7:7:{}:1:0]
```

For operand-specific exceptions, select the [sm120 RAW gap rules](assembler/latencies/sm120.raw-gap-rules.json).

```python
from assembler import schedule_sass, verify_sass

profile = "assembler/latencies/sm120.raw-gap-rules.json"
source = "IMAD R9,R4,R5,R6; IMAD.WIDE.U32 {R10,R11},R2,R3,{R8,R9};"
explicit = schedule_sass(source, latency_profile=profile)
verify_sass(explicit, latency_profile=profile)
```

The sample sets the first stall to 2. Changing the WIDE multiplicand from R2 to
R9 adds a second RAW through Ra and gives stall 4. This library describes selected
adjacent, unguarded register forms observed in [sm120 measurements](notes/sm120/cublas_fixed_raw_schedule_zh.md).
Use the target tables alone by omitting the profile.

The shipped sm_120 profile also records the 5-cycle adjacent,
unpredicated `ISETP.Pu → ISETP.Pp` and `IADD.Rd → IMAD.Ra` forms instead
of the 6-cycle generic PRED/GPR table entries. Other register numbers,
placement and predicate combinations retain the generic rules.

The [JSON schema](assembler/schema/raw-gap-rules-v1.schema.json) defines the rule format.

- Each endpoint selects a v2 variant ID, a mnemonic, or a named instruction set.
  An omitted endpoint matches any eligible direct fixed GPR access. A set is a union
  of selectors. Nested set references, bound numeric or symbolic enum `fields`,
  and `operands.<slot>.modifiers` can narrow a selector. Fields use catalog
  slot names and effective values, including defaults. Schedule and reuse fields
  are unavailable before control synthesis.
- `access.slot` selects the dependency connector, `word` indexes 32-bit
  words relative to that operand, and `width_bits` selects its bound width.
  `access.modifiers` tests this operand. `operands` can test a different
  register input on the same instruction. Boolean negate, absolute and invert
  tests and target halfword swizzle names (for example `H0_H0`) are supported.
- Each rule explicitly chooses `adjacent_in_block` or `any` placement.
  An exception can reduce a numeric fixed GPR RAW on each matching word.
  The smallest matching bound wins on that access. All other access edges,
  scoreboard waits and issue constraints still participate in the solve.
  Constraint diagnostics identify the selected rule and its change in cycles.
- To compose libraries, pass a list of paths as `latency_profile` or repeat
  `--latency-profile`. Set references may cross files. Share a set by defining
  it once or repeating the same definition. Rule IDs must be unique.

Schedule a complete in-kernel region, including its producers and consumers,
in one call. The scheduler preserves instruction order, physical register numbers
and surrounding text. It sets an unspecified END_GROUP when `stall >= 3`. Its issue-distance bound
is the sum of encoded stalls between two instructions. Extra idle time from
yield, contention or a dynamic wait contributes no credit to that bound.

1. The [integer solver](assembler/stall_solver.py) takes per-instruction minima
   and edges `T[j] - T[i] >= gap`. For a fixed order it minimizes total encoded
   stalls subject to those bounds and the 15-cycle field limit. An infeasible
   edge reports its instructions, resource, connectors and required gap.
   On sm120, `MIN_WAIT_NEEDED` sets the distance to the next issue on the
   same side. Fixed includes `INST_TYPE_COUPLED_MATH` except for the
   [MIO overrides](assembler/targets/sm120/scheduling.json) `UMOV`, `ULEPC`,
   `VOTEU`, `NOP` and `DEPBAR`. MIO includes these five and all decoupled
   instructions. Register latency, reuse and scoreboard rules still use the
   original ISA class. For example, `BAR.SYNC.DEFER_BLOCKING` can issue with
   stall 1 when an intervening `UIADD3` contributes another 5 cycles before
   `UTMASTG`. Plain `BAR.SYNC` also blocks fixed work and requires a stall
   of at least 6 on the BAR itself. `DEPBAR` retains its own minimum stall of 4.
   See the [RTX 5090 measurements](notes/sm120/bar_defer_blocking_zh.md).
2. The assembler reads [its private dependency configuration](assembler/latencies/sm120.dependencies.json).
   To regenerate it, run
   `python3 tools/lift_latencies.py sm120_latencies.txt assembler/latencies/sm120.dependencies.json`.
   The lifter preserves operation-set algebra, connector conditions and ranges,
   dependency matrices and resource defaults. Pipeline occupancy belongs to
   throughput estimation.
3. The [operand binder and graph builder](assembler/sass_dependencies.py)
   use the matched ISA variant. RAW, WAR and WAW track individual GPR, UGPR,
   PRED and UPRED words, including tuple overlap, descriptor registers,
   predicate guards and whole-file predicate operations. A guarded definition
   leaves earlier definitions live. For example, `ISETP.Pu → SEL.Pp` takes
   6 cycles and `ISETP.Pu → MOV.Pg` takes 14. The singleton CGABARRIER
   resource covers SET/ARV → GET/WAIT/ARV. The RPC table constrains issue
   before USETMAXREG. RPCMOV reads and writes are bound by RPC half. A
   same-half RPCMOV write → read reports a missing TRUE rule in the dump.
4. For straight-line input the [control-code pass](assembler/sass_schedule.py) assigns a write claim
   to a variable result with a later use or overwrite, and a read claim to
   a late reader with a later overwrite. The wait goes in `{req}`. Independent
   deadlines can use SB0–SB5, co-consumed results can share, and pressure
   triggers an early drain. A guarded wait is repeated until an unconditional
   drain when needed. The final controls are checked against the encoding.

On sm_120 the minimum encoded issue distance from either claim (`wr` or
`rd`) to a matching ordinary `req` is **2 cycles**, including when the
waiter itself claims that slot. The distance is the sum of stalls starting
at the producer and ending immediately before the waiter. W2 or two W1
instructions suffice. END_GROUP contributes zero cycles to this bound.
An explicit DEPBAR operand can wait at **1 cycle**. A `req` bit on the
same DEPBAR instruction still requires 2 cycles from its matching claim.
DEPBAR.LE with immediate threshold zero, its scoreboard list, and DEPBAR.ALL
can discharge register obligations for their fully drained slots. Positive
or dynamic thresholds keep the named slot's outstanding obligations live.
[Native cuBLAS measurements](notes/sm120/cublas_end_group_zh.md#scoreboard-claim-到首次等待或首次读结果)

#### Automatic controls and memory protocols

Supply ordered SASS with omitted or complete brackets. `schedule_sass` and
`auto_schedule=True` allocate fresh claims, waits, stalls and yield bits.
A complete bracket records the original encoding for ordinary assembly,
Machine IR inspection and verification. Partial brackets containing `?` are
rejected. The six-field form can also record native operand reuse.

Represent a memory protocol by naming the completion event each consumer
needs. For example, a fence can produce a completion with no register result:

```python
source = "FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR9],UR4; MEMBAR.ALL.CTA;"
waits = {1: ((0, "wr_sb"),), 2: ((1, "wr_sb"),)}
explicit = schedule_sass(source, completion_waits=waits)
verify_sass(explicit, completion_waits=waits)
```

The allocator chooses the physical board for each claim. Use an empty tuple
to declare a protocol site with no incoming protocol dependency. Barrier
identity, phase and transaction counts are caller responsibilities.
Builtin expansions supply their own internal dependencies. For threshold
counters, use `ScoreboardStream` on Machine IR as described below.

#### Checking the scheduler with Triton

The [Triton 3.7.1 campaign](notes/sm120/triton_test_core_handoff_zh.md)
checked 11,979 distinct kernel images from passing tests on an RTX 5090.
The rewriter keeps instruction order and physical operands fixed, verifies
the original words after lifting, and checks every replacement instruction
outside bits 105–124. The [pytest runner](README.md#run-triton-correctness-tests-against-rescheduled-cubins)
uses the upstream launchers and assertions in both phases.

For a backend producing SASS from IR, supply logical completion edges and
counter streams before allocation. The replay path can recover these from
the original cubin. See [Machine IR](#machine-ir) and the
[compiler input contract](notes/sm120/auto_scheduler_required_inputs_zh.md).

#### Branches, loops and schedule verification on sm_120

Direct BRA displacements are in bytes from the next PC. Labels and metadata
occupy zero issue slots. Predicated branches and exits retain fall-through,
and BSSY, BREAK and BSYNC fall through. A loop can have multiple entries.
For BRX, BRXU, JMX, JMXU or an absolute JMP, supply every possible in-kernel
destination. Sites and targets accept labels or zero-based real instruction
indices. The target set is a caller assertion.

Every CALL waits on SB0–SB5, including a relative call to a known local label
and a register call with supplied targets. Scheduling resumes at the caller's
continuation. The first eligible carrier on each returning path waits on all
six boards before consuming results. A control-only BSYNC can precede it.
The allocator gives reaching variable-latency inputs and late reads claims
and uses the worst modeled fixed gap into the callee. The ordinary ABI must
provide ready fixed results and waitable asynchronous claims on return.

Code reachable only through a CALL retains its supplied control words.
Provide those controls when assembling a local helper from source. The
cubin rewriter preserves the original words for those instructions.
External memory protocols still require their usual synchronization.

```python
from assembler import schedule_sass, verify_sass

# dispatch and both case labels occur in switch_source.
targets = {"dispatch": ["case_a", "case_b"]}
explicit = schedule_sass(switch_source, indirect_targets=targets)
verify_sass(explicit, indirect_targets=targets)
```

When the destinations are unavailable, pass `indirect_policy="drain"` as a
deliberate conservative fallback. An untargeted indirect transfer waits on all
six scoreboards (`{0,1,2,3,4,5}`), so every pending asynchronous register or
memory completion before the transfer is settled. With no exact target set,
the scheduler conservatively treats every in-kernel label as reachable from the
transfer, ensuring that all candidate target regions are scheduled instead of
being left with default controls. No register or scoreboard liveness is carried
from the source region into the destination region. Prefer explicit targets
whenever they are known. The default `indirect_policy="require"` keeps the hard
error.

Use `--verify-schedule` to check hand-written controls from the CLI and
`--indirect-target dispatch=case_a,case_b` to declare jump destinations.
`--indirect-policy drain` selects the conservative fallback.
Verification decodes the encoded batch/reuse field and accepts legal native
reuse controls. Diagnostics identify the physical word, the missing claim or
wait, or the required and actual issue distance along a particular path. Each
path index names a real instruction.
A repeated index can denote the next iteration.

The [CFG scheduler](assembler/cfg_schedule.py) seeds basic blocks with the
straight-line solver. For each physical access it checks the shortest path on
which that access still reaches a conflicting use or overwrite. Every edge
counts the issuing instruction's encoded stall. When a path is short, it
increases stalls along that path and checks again. This minimizes stalls
within the initial straight blocks and finds a feasible cross-block schedule.
For an adjacent HMMA → MOV requiring 28 cycles, an intervening NOP supplies a
second stall field. The assembler leaves this source edit to the caller.
`StallCapacityError` exposes the physical instruction path, cycle deficit
and limiting dependency. The [LLVM backend](sassllvm/padding.py) uses these
fields to insert padding and retry with a fresh physical schedule.

For unconstrained SASS and Machine IR, the [event scheduler](assembler/event_schedule.py)
propagates sets of future accesses backwards to a fixed point over the CFG.
A reverse scan of each block finds the first local conflict or a demand on a
successor. Dead results and source operands with no later overwrite need no
claim. The allocator assigns from all available boards, using deadlines and
occupied predecessor boards to guide the choice. A full board set triggers
an early wait. By default ordinary multiblock claims carry pre-claim waits
to limit counter sharing across execution groups. Machine IR also offers
[bounded sharing](#bounded-cfg-scoreboard-sharing). Each reaching path
must settle its own obligation.
For a CBU consumer without a modeled req connector, a legal intervening
instruction can carry the wait. All wait positions and physical claims are
established before solving timing. Within each block, fixed and scoreboard
gaps share one interval solve; cross-block paths are repaired to feasibility.
The final schedule passes encoding and CFG verification.

For asynchronous copies the scheduler assumes a race-free, fixed-order program.
The author or upstream IR determines which group makes a shared tile ready,
when that tile can be reused and where a CTA rendezvous is needed. LDGDEPBAR
contributes a credit to a logical stream. DEPBAR samples its counter, and an
ordinary wait on the stream drains it. Shared accesses introduce the usual
physical register dependencies, including the WAR on an LDGSTS address
register reused by a younger writer. CFG analysis keeps both successors of a
guarded branch when checking these hazards.
[Cross-block regression](tests/asm_construct/test_cfg_schedule.py) ·
[cuBLAS END_GROUP survey](notes/sm120/cublas_end_group_zh.md)

The sm_120 hardware regression loads the assembler-built cubin directly on
RTX 5090 (driver 615.71.10) and checks every lane. The ELF writer uses the
same header flags as a SASS-only image returned by `cuLinkComplete`
(`0x06007804`). The CUDA 13.4 ptxas image containing a Mercury capsule
uses `0x06007802`.
[Solver and graph tests](tests/asm_construct/test_stall_solver.py) · [Encoding and hardware regression](tests/asm_construct/test_auto_schedule.py)

Target-specific fixed scheduling fields are allocation policy, not Python
special cases. For example, sm_120 configures ptxas' invariant ERRBAR DRAIN
encoding in [allocation.json](assembler/targets/sm120/allocation.json):

```json
"fixed_controls": {
  "ERRBAR": {"stall": 0, "yield": 1}
}
```

The synthesizer and verifier read the same policy.
Conflicting explicit controls are rejected; `stall=0` is accepted only as
DRAIN (`yield=1`). Additional fixed policies can therefore be added without
naming the instruction in Python.

Run `python3 tests/asm_construct/test_reschedule_cubin.py` on an sm_120 GPU
to test control synthesis on compiled CUDA kernels. It lifts the native text,
checks a bit-exact round trip, removes every scheduling bracket, solves new
controls and verifies that every instruction retains its other 108 bits.
It then runs both images against CPU reference outputs. The corpus includes
a constant-memory loop, lane-dependent early exits, a four-way switch with
reconvergence, and a 16-round FP32 multiply-add chain. Each run identifies
which inputs came from existing cubins and which were built with nvcc.

The [cuBLAS GEMM probe](tests/asm_construct/probe_cublas_gemm_schedule.py)
extracts the shipped sm_120 FP32 `gemmSN_NN_kernel` from cuBLAS 13.7.0.27
in CUDA 13.4. Run `python3 tests/asm_construct/probe_cublas_gemm_schedule.py`.
It captures a public `cublasSgemmStridedBatched` call in a CUDA graph, checks
the dispatched symbol, and replays its launch parameters with the original
and rescheduled functions. On RTX 5090 all three versions matched the CPU
reference bit for bit on 21 cases, including odd tile tails and device-resident
alpha and beta. Of the 451 instructions through the last EXIT, 378 received
different controls. A fourth image with four zero-valued output stores checks
that replacing the graph's kernel function takes effect.

The [BF16 GEMM probe](tests/asm_construct/probe_cublas_bf16_schedule.py)
uses CUPTI to capture the native module selected by `cublasGemmStridedBatchedEx`.
Run `python3 tests/asm_construct/probe_cublas_bf16_schedule.py` on the same
setup. The CUTLASS 32×32 kernel has four static `HMMA.16816.F32.BF16`
instructions. All three versions matched the CPU reference on 34,221 FP32
outputs apiece, including a K=33 tail and device-resident scalars.

The [TF32 CUTLASS GEMM probe](tests/asm_construct/probe_cublas_tf32_schedule.py)
captures the module selected by `cublasGemmStridedBatchedEx` with
`CUBLAS_COMPUTE_32F_FAST_TF32`. The selected `s1688gemm_64x64_16x6`
kernel has 1016 instructions, including 16 `HMMA.1688.F32.TF32`, six
`LDSM.16.M88.4`, and 48 `F2FP.TF32.F32.PACK_B`. It matched the CPU
reference bit for bit on 12 cases and 247,524 outputs per version, including
an M=68/N=67/K=36 tile tail and device-resident scalars. The scheduler now
feeds LDSM, F2FP and VOTEU through the same generic effect, dependency and
scoreboard machinery as the other instructions. It does not whitelist only
the forms observed in this kernel; the probe is intended to expose gaps in
that generic treatment.

The [FP16 HGEMM probe](tests/asm_construct/probe_cublas_hgemm_schedule.py)
captures both native `cublasHgemm` epilogues. `beta=0` selects a 560-instruction
`bz` nvjet kernel; `beta!=0` selects a 696-instruction `bx` kernel. The probe
imports native completion edges for the TMA protocol and reschedules the
kernel, including ELECT, through the generic graph.
Both variants are byte-exact on GPU, including device-resident scalars for the
`bx` beta path.

This kernel exposed a constant-load hazard in the address calculation for
the old C matrix. Four consecutive `LDC.64` instructions shared SB0. The
earlier allocator consumed the first load's wait at the next claim. With
nonzero beta the epilogue could then read C from batch 0 for batch 1.
Adding SB0 at the consuming `LEA` corrected the observed result. Synthesis
and verification now retain a wait at the first encodable use of each
reaching `LDC` or `LDCU` register word on each path.

#### Native cuBLAS claim-to-wait regression

A historical random-control experiment on RTX 5090 with cuBLAS 13.7.0.27
exposed an early wait in a scheduled FP32 kernel. Two schedules passed the
old verifier and produced incorrect values on the GPU.

In the reduced kernel pair, every stall and END_GROUP field is identical.
Instruction indices below are zero-based. In the failing version the load
at 235 claims SB0, and the first unpredicated wait at 236 is too early.

| Instruction | Operation | Relevant controls in failing version |
|---:|---|---|
| 235 | `@P0 LDG.E.CONSTANT R7, desc[…][{R6,R7}]` | write SB0, read SB1, req={0,1}, stall 1, END_GROUP 0 |
| 236 | `FMUL R18,R11,R38` | req={0}, stall 1 |
| 237 | `FMUL R19,R19,R38` | req={}, stall 1 |
| 238 | `FMUL R9,R15,R38` | req={}, stall 1 |
| 239 | `@P0 FMUL R17,R7,R38` | req={}, first reader of R7 |

Adding just the SB0 wait bit at 238 repaired both 15×4×7 (output word 45)
and 513×4×32 (word 1539). Clearing that bit in the passing version
reproduced the small GEMM failure. With the load's write claim renamed
to a private SB5, a wait on SB5 at 236 failed, a wait at 237, 238 or 239
passed, and a wait at 240 was too late. Keeping the wait at 236 and
changing only instruction 235 to stall 2 or END_GROUP 1 also passed.

The scheduler and verifier enforce two encoded cycles before every matching
ordinary req. This catches the premature wait at 236 even when another
wait is present at 238. A later unpredicated wait can discharge the event
before the reader.
The solver still requires a definite drain for multi-block SB reuse, so
even schedules passing these two GPU shapes can be rejected at other PCs.

The standalone probe checks LDG, predicated LDG.E.CONSTANT, LDS, LDC,
S2R and SHFL with four instruction alignments and three launches each.
Every active lane returned a wrong value for the lone adjacent wait at
stall 1 / END_GROUP 0. All lanes passed with a wait one instruction later,
stall 2, or END_GROUP 1. The CUDA 13.4 TMA fixture exhibited the same
boundary at a SYNCS.PHASECHK predicate write followed by a waiting BRA.
The read-release scoreboard and the underlying hardware mechanism remain
unmeasured in this experiment.
[Standalone GPU probe](tests/asm_construct/probe_scoreboard_claim_visibility.py) ·
[Earlier LDG WAW measurements](notes/sm120/rf_writeback_conflict.md#older-mio-writer-put-the-wait-on-the-overwriting-instruction)

#### Target descriptions and assembler refactor

On sm120, the Python API and CLI use the generated v2 catalog and profile.
The runtime resolves ordered operand patterns, checks, field values, physical
effects and ELF facts from the selected record. The original ISA dump and v1
catalog are generation and differential-test inputs. The architecture-specific
scheduling policy still defines which forms the solver supports.

`assemble`, `assemble_kernel`, `assemble_flat`, `schedule_sass` and
`verify_sass` accept `instruction_inputs` keyed by zero-based final instruction
index or label after builtin expansion. The CLI accepts the same mapping via
`--instruction-inputs FILE.json`. For example, `{3: {"warp_wide_site": False}}`
suppresses the source-level warp-wide annotation at instruction 3. For
`MOV R[UR5],R16`, `{"dynamic_register_range": {"URd": [40, 43]}}` bounds the
possible destination base to R40 through R43. Callers supply the same facts when
reassembling or verifying rendered SASS. Alias and byte-count inputs describe
memory operations; the automatic scheduler retains the existing explicit scoreboard
requirements for manual memory protocols. [Binding inputs](assembler/targets/sm120/v2/README.md#binding-caller-inputs)

The [per-variant contract](assembler/schema/README.md) and
[JSON Schema](assembler/schema/variant-catalog-v2.schema.json) describe the target format.

The assembler will maintain a private description for each instruction
variant. An offline importer will extract encoding and latency facts from the
ISA dumps and their JSON translations. Project-maintained rules will supply
operand effects, control-flow semantics and measured scheduling constraints.
Each target manifest will explicitly select its ISA, latency model, ABI and
default scheduling policy. A rule measured on sm_120 will carry its scope and
evidence when considered for another target. [Existing latency importer](tools/lift_latencies.py)

**The unit of description is a concrete form.** Authors can share templates
across forms and specialize individual slots or modifiers. Each expanded record
will be inspectable by stable project ID, with the source dump class and the
origin of each rule. The importer must preserve reviewed additions across
regeneration and report conflicting definitions or references to missing slots.

| Part of a variant | Information available after binding |
|---|---|
| Form and encoding | Mnemonic, syntax, aliases, modifier domains, variant selection, opcode, bit slices, units and packing operations. |
| Operands and effects | Typed register file, slot, width in words or width expression, read/write/read-write direction, conditional or partial writes and latency connector. Descriptor, address and data slots have separate effects. Implicit resources include predicates, RPC halves and CGABARRIER. |
| Legal controls | Conditional stall ranges or sets, allowed or required `END_GROUP`, special modes such as `DRAIN`, reuse eligibility by source operand, batch/reuse combinations and fixed or programmable scoreboard fields. |
| Control flow | Fallthrough, target source, addressing base and scale, taken and untaken conditions, call/return/exit behavior. A separate synchronization effect records operations such as arming or joining a reconvergence barrier. |
| Events and metadata | Write completion, late source release, wait kind and threshold, async group actions, and facts needed by cubin layout such as register footprint, barrier use and EIATTR sites. |

**Control legality is a relation over the fields.** On sm_120,
`ffma__RIR_RIR` binds `Rd, Ra, imm, Rc` and fixes both scoreboard claim
fields to 7. With batch zero, its ordinary WAIT modes have the following
domain. An editor can therefore explain why encoding stall 13 requires
`END_GROUP` and rules out reuse. [FFMA variant and conditions](sm120_instructions.txt#L38866) · [opex table](sm120_instructions.txt#L4590)

| Reused operands | Stall with `END_GROUP` clear | Stall with `END_GROUP` set |
|---|---|---|
| None | 1–11 | 1–15 |
| Any nonempty subset of `Ra, Rc` | 1–11 | No legal encoding |

The importer will check the decoded control domain against `TABLES_opex`
and variant `CONDITIONS` by enumerating input tuples and comparing both
legality and output bits. An unexplained tuple can retain an exact encoding
with an explicit semantic coverage gap. Report encoding, effect-analysis
and auto-scheduling coverage independently. Keep the instruction's minimum
issue spacing and the allocator's default `stall >= 3` yield preference
separate from the encoding domain.

**PC successors and synchronization effects can coexist.** In the current
sm_120 model, BSSY falls through and arms a barrier, BSYNC falls through
after reconvergence, and a predicated EXIT can leave a fallthrough path for
surviving lanes. DEPBAR falls through and has an explicit scoreboard wait.
Its ordinary control-word req is a separate event. The conservative sm_120
claim-to-wait constraints are two issue cycles for ordinary req and one for
the explicit DEPBAR operand, including when both occur on one instruction.
CFG traversal, obligation propagation and stall solving stay in code.
Memory protocols that require information from the caller retain explicit
completion edges. [CFG implementation](assembler/sass_cfg.py) · [Scoreboard checks](assembler/cfg_schedule.py)

**Implemented on sm_120 (stages 1 and 2).** Edit the reviewed rules, run
`python3 tools/import_sass_variants.py` to regenerate the pilot catalog, or
pass `--show ffma__RIR_RIR` to inspect an expanded record. Operand access
defaults come from the typed slot and destination roles. Reviewed per-slot
overrides take precedence. The importer checks control legality and packing
against the dump. The matcher binds the chosen record and its physical
operands. Other sm_120 forms use the same operand conventions and shared
effect binder with their existing width predicates and latency connectors.
The other targets retain their previous depcheck path. Run
`python3 tests/asm_construct/test_variant_catalog.py` for the native word and
checker regressions. [Reviewed variants](assembler/targets/sm120/reviewed.json)
· [Physical effects](assembler/sass_effects.py)

**Stage 3 on sm_120.** The scheduler and verifier read the same target
description for control layout, ordinary and explicit scoreboard wait gaps,
implicit issue constraints, counter capacity and form-specific memory
protocols. Each `scoreboard_effects` rule selects mnemonics or variant IDs
and can restrict their ordered modifiers. A form overrides the mnemonic's
defaults. The solver tracks each issuing event separately even when several
events share one physical SB.

The target's `issue_read_connectors` lists sources sampled at issue. On sm120,
`Pg` and `UPg` retain their numeric predicate WAR constraints. A source-release
claim protects words also read through a late operand. A variable-latency
predicate producer still requires a completion wait when its result guards an
instruction.

| Rule | Effect on scheduling |
|---|---|
| `covers` | A claim can prove another event on the same instruction. For PHASECHK, `{"wr_sb": ["rd_sb"]}` protects source WAR when the read claim is off. An explicitly assigned read claim retains its own lifetime. |
| `result_wait: "first_access"` | Track each result word through the CFG to its first read or overwrite. Unrelated ordinary waits leave this placement obligation live. |
| `wait_for_exec` | A wait can resolve the SSA definition feeding the execution predicate. The proof covers this producer within a straight-line execution group, including across independent instructions. Reassignment, a group boundary or a join limits the proof. |
| `signals` and `requires` | A named completion creates an order edge even when the producer discards its GPR result. The sm120 cache-read rule conservatively covers all CCTL forms. |
| `external` | The caller declares dependencies on the completion events available on the selected form. Physical register hazards and claim-to-wait visibility are checked independently. |

An `async_groups` entry identifies the instructions that commit a copy group.
The copy FIFO backpressures issue when full on sm120. The default multiblock
allocator keeps a pre-claim wait for each ordinary claim. Dedicated counters
keep their protocol bindings under both CFG policies.
[Target rules](assembler/targets/sm120/scheduling.json) ·
[Allocation policy](assembler/targets/sm120/allocation.json)

**Stages 4 and 5.** Each supported target ships a compiled `isa.json.gz`.
Operand groups and encoding operations are built offline. To inspect the exact
slots, operations and bit destinations for a class, run
`python3 tools/import_sass_variants.py --arch sm120 --show hfma2__RIR`.
Omit `--show` to regenerate the target from its dump database. An unsupported
encoding operation reports the selected class, field and source expression.

The CLI and Python entry points expand builtins, resolve labels and bind each
instruction once. The scheduler, verifier, encoder and cubin metadata collector
use the same bound operands and physical PCs. On sm_120, `schedule_sass`
renders builtin expansions with their scratch assignments and inferred pragmas,
so assembling the returned text reproduces the same cubin. Source assembly
derives GPR usage and EIATTR events from operand ranges and variant rules.
`CubinBuilder.set_code(words)` retains inference from machine words for raw
callers. An indexed register address still needs a caller-supplied register
budget when its runtime range exceeds the statically visible operands.
[Target importer](tools/import_sass_variants.py) ·
[Program binding](assembler/sass_program.py) ·
[Metadata events](assembler/targets/cubin_metadata.json) ·
[Frontend parity test](tests/asm_construct/test_bound_program.py)

**Migration and acceptance**

1. Build the private schema, offline importer and inspectable expanded records.
   Start with register and immediate FFMA forms, descriptor LDG, BRA, BSSY,
   BSYNC and DEPBAR. Check operand effects and successors against reviewed
   examples, control domains exhaustively, and encoded words against native
   examples before switching consumers.
2. Extend the existing match result to bind the selected variant once. Give
   depcheck and the scheduler the same physical effects. Regress the missing
   LDG wait on ordinary GPR R63 with R62/R64 controls, then cover wide
   operands, P/UP mask updates and RPC half accesses.
3. Move target timing constraints, protocol bindings and allocator preferences
   into their respective descriptions. Verify emitted fields, path
   and loop obligations, DEPBAR wait forms, annotated TMA and cuBLAS FP32/BF16
   numerical results with partially retained native controls.
4. Migrate matcher and encoder families incrementally. Compare all 128 bits
   in cubin round trips and identify the exact variant and field on unresolved
   encoding rules.
5. Route CLI and library assembly through builtin expansion, variant binding,
   optional scheduling, final layout and encoding. Feed bound register ranges
   and metadata events to the ELF writer. Preserve the raw-machine-word
   builder entry point. Compare text and EIATTR records and exercise cubin
   loading and execution.

### Machine IR

The Python prototype imports one sm120 kernel or instruction sequence into an
ordered physical-register Machine IR. The importer expands assembler builtins,
binds each instruction once against v2, and retains its form, slots, source line,
kernel parameters, pragmas and cooperative-group annotations. Instruction IDs
start at zero after expansion. Labels and in-function relative branch targets
refer to IDs. Encoding resolves them against the final layout. BSSY retains its
reconvergence address and has the next instruction as its executable successor.
Unreachable instructions remain available for inspection and re-emission.

```python
from assembler import import_sass

f = import_sass("""
    SYNCS.PHASECHK.TRANS64.TRYWAIT P0,[R2+URZ+0x90],R3;[1:7:{}:2:0]
    @!P0 SYNCS.PHASECHK.TRANS64 P0,[R2+URZ+0x90],R3;[1:7:{1}:2:0]
    @!P0 BRA #label(done);[7:7:{1}:5:0]
    #def_label(done) EXIT;[7:7:{}:5:0]
""", controls="observed")
ssa = f.register_ssa()
p0 = ("PRED", 0)
assert {v.site for v in ssa.origins(ssa.reads[2, p0])} == {0, 1}
assert ssa.exec_value(f.instructions[2]) == ssa.reads[2, p0]
assert f.instructions[2].controls["req_bits"] == {1}
words = f.encode()  # (lo64, hi64) pairs
```

Use `completion_waits` to supply an ordinary memory-protocol dependency
without choosing a physical scoreboard. Each entry names a consumer ID and
the producer events whose completion it requires on reaching paths.
`wr_sb` denotes write completion and `rd_sb` denotes source release.
For example, initialization of a shared barrier can require these two edges.

```python
f = import_sass("FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR9],UR4; MEMBAR.ALL.CTA;",
                completion_waits={1: ((0, "wr_sb"),), 2: ((1, "wr_sb"),)})
g = f.schedule()
g.verify_schedule()
```

A manual protocol site's entry may have an empty tuple when the caller has
determined it has no incoming external dependency. Ordinary register hazards
still apply. The caller supplies all external edges, including a wait carried
by a different opcode. A consumer with several possible producers lists each
one. A full drain earlier on a path can settle an event. The Machine IR
verifier checks the supplied edges as well as physical hazards. Import a
complete native schedule with `controls="observed"` to leave its fields free.
The TMA regression builds these edges for the fence, exchange, arrive and
transfer sites and executes the resulting cubin with eight data patterns.

For replay of a complete sm120 kernel with observed controls, enable
native protocol import before replacing the controls.

```python
f = import_sass(lifted_source, native_protocol=True)
for edge in f.native_completions:
    print(edge.consumer, edge.producer, edge.field, edge.board, edge.wait)
g = f.schedule()
g.verify_schedule()
```

`lift_native_protocol(f)` applies the same pass to an existing Machine IR.
It starts at kernel entry with empty scoreboards. Each claim remains pending
until a covering full wait; CFG joins union the reaching claims. The importer
collects events when the target marks either endpoint as a manual protocol
form or the corresponding claim/wait field as external. It also retains
observed waits carried by CALL and RET. It merges these edges
with caller and builtin dependencies. ELECT uses ordinary scheduling. A
wait on ELECT for a FENCE completion is still imported because FENCE marks
its claim as external. A positive or register-valued DEPBAR
threshold retains the counter in a `ScoreboardStream`. The original SB in
the evidence identifies the observed wait; the allocator selects fresh boards.
The pass assumes the original fixed-order memory/barrier protocol is correct.
Resolved indirect branch targets can be supplied via `indirect_targets`.

A threshold dependency names the claim sites that feed a logical counter and
the instruction sites that sample it. Each dynamic execution contributes to
the counter, including repeated loop iterations and alternative CFG arms.
The threshold stays on the consuming instruction as an immediate or UR operand.

```python
from assembler import ScoreboardStream, import_sass

copies = ScoreboardStream("copies", claims=((0, "wr_sb"), (1, "wr_sb")), waits=(2,))
f = import_sass("LDGDEPBAR; LDGDEPBAR; DEPBAR.LE SB2, 1;",
                scoreboard_streams=(copies,))
g = f.schedule()
assert all(g.instructions[i].controls["wr_sb"] == g.instructions[2].slots["sbidx"] for i in (0, 1))
assert g.instructions[2].slots["cnt"] == 1
g.verify_schedule()
```

Each stream gets a dedicated physical counter. The allocator binds its claim
fields, threshold selectors and ordinary `full_waits` together. An ordinary
wait can share an instruction with a new claim. A source such as
`@!PT MOV ...;[7:7:{3}:4:1]` still carries a full wait on the stream occupying
SB3. The threshold and the independent list on a DEPBAR retain their meanings.
A positive threshold permits outstanding groups. Register users still need
completion when the counter may be nonzero.

Lift the native controls **before erasing them**. The importer records each
claim contributing to a copy counter, every threshold and ordinary wait on it,
and its membership in literal list operands (`list_waits`). The Machine IR can
then discard the observed controls. A complete kernel starts with empty copy
counters. For a fragment with incoming credits or unknown transfers, supply
the counter protocol explicitly. Bare SASS with one unambiguous named group
can be scheduled directly. Multiple candidate groups require explicit
`scoreboard_streams`; an erased ordinary wait needs caller input as well.
The text scheduler preserves the literal DEPBAR operand, while the IR encoder
can relocate its selector.

In the 1,016-instruction cuBLAS TF32 fixture the importer groups eight
LDGDEPBAR sites with the threshold waits at i302, i456 and i515 (4, 4 and 0).
On RTX 5090, relocating this stream from SB0 to SB5 and rescheduling matched
the native GEMM bit-for-bit in 12 cases (247,524 FP32 outputs per version).

Use `print(f.to_mir())` for a linear inspection view. A definition such as
`%23@R7` binds value 23 to R7; subsequent uses print `%23`. Tuples list
the contributing words in register order. PHI lists predecessor/value pairs
and MERGE_WRITTEN names the fresh and preserved values of a partial write.
A machine instruction has a named `inst.exec` operand. Its connector is the
selected form's `Pg` or `UPg`. The MIR prints a register guard as `exec=!%6`.
Negation belongs to this use. The default constant PT or UPT is elided.
`!PT` and `!UPT` print explicitly and have no register dependency.
`ssa.exec_value(inst)` returns the SSA definition read before this instruction
writes any results. It returns `None` for literals and for group controls
whose encoded predicate is ignored. Inspect `inst.exec.literal` and
`inst.exec.consulted` to distinguish those cases.

`inst.data_reads` contains the other explicit and implicit reads.
For `@!P0 BRA P0, target`, the combined `inst.reads[("PRED", 0)]` contains
both `Pg` and `Pp`. Both uses see the same incoming value. Source release,
ordinary wait and completion retain the guards in their target events.

Braces show the current control fields. An omitted bracket has no observed controls. Unreachable blocks retain
their physical operands. Use `f.to_mir(ssa=False)` to inspect physical code
even when a reachable indirect transfer lacks a summary. The text is a
display format; SASS remains the import syntax.

`MachineInst.reads` and `.writes` map physical words to v2 connector names.
A masked write creates a definition for the lanes or bits it updates and a
merge with the previous value. The previous value participates in liveness.
Only actual operand accesses appear in `ssa.reads`. Width-four GPR accesses
cover four separate words. PRED and UPRED are separate files. Entry live-ins
represent unknown incoming values. Block arguments record predecessor-specific
inputs, including loop backedges and the initial entry into a loop. The
analysis visits reachable blocks and conservatively includes possible paths.

A complete bracket imports observed controls. Its sixth field defaults to zero.
`encode()` requires complete fields and re-emits them, including reuse bits.
Use `verify_schedule()` to check timing and completion dependencies.

Use the same sm120 solver directly on an imported snapshot:

```python
f = import_sass("LDG.E R8,[{R2,R3}]; MOV R4,R8;")
scheduled = f.schedule()
assert scheduled.instructions[0].controls["wr_sb"] in scheduled.instructions[1].controls["req_bits"]
scheduled.verify_schedule()
words = scheduled.encode()
```

`schedule()` returns a new function with complete controls. The input retains its observed controls. Both methods accept `latency_profile`
and `indirect_policy`. The text and cubin assembly entry points lower to this
same IR after selecting variants once. The gap and scoreboard solvers use the
physical accesses, connector names, execution predicates and issue paths.
Execution-predicate waits use the local SSA definition. Register SSA also
exposes block arguments and merges for provenance analysis. Scheduling accepts the
imported instruction order and operand bindings. Reimport after a semantic edit
to rebuild effects and flow. The baseline control pass leaves automatic reuse
off; `plan_reuse()` layers it on top. Callee effects remain outside schedule
verification. The intraprocedural scheduler follows call continuations.

#### Randomizing a Machine IR schedule

For scoreboard coverage, pass an integer `scoreboard_seed` to
`MachineFunction.schedule()`. The allocator samples a pool of ordinary
counters after reserving the declared protocol streams. `scoreboard_count`
limits the pool to 1–6 counters (default 6). The unseeded default preserves
the standard coloring policy. A dual read/write claim needs at least two
available counters. To test specific physical counters, pass a collection
of distinct IDs such as `scoreboard_pool=(0, 5)`. The allocator excludes
reserved protocol counters from this collection before applying the count
limit. The pool restricts ordinary claims and leaves protocol waits and
mandatory drains intact.

```python
from assembler import import_sass

body = import_sass("LDG.E R8,[{R2,R3}]; MOV R2,R4; MOV R9,R8;")
for seed in range(8):
    trial = body.schedule(scoreboard_seed=seed, scoreboard_count=2)
    trial.verify_schedule()
    trial.randomize_schedule(seed=seed).verify_schedule()
```

The allocator may place a req early or align it with a pending wait.
On straight-line paths unguarded claims can share a counter across
different deadlines. The earliest deadline covers all outstanding claims.
A wait can also reclaim a counter on the same instruction. The normal
path checks, first-access waits, capacity checks and claim-to-req gaps
still apply. Each new allocation solves timing afresh, so block totals
can change between allocations.

#### Bounded CFG scoreboard sharing

Pass `cfg_scoreboards="bounded"` to `MachineFunction.schedule()` for an
experimental sm120 policy. It assumes **one converged execution group per
warp and empty ordinary counters on entry**. A fresh kernel entry satisfies
this contract. A fragment cut from a divergent kernel needs a separate
proof. The default is `"conservative"`. Straight-line scheduling is unchanged.

```python
from assembler import import_sass

body = import_sass("""
    LDG.E R8,[{R2,R3}];
    @P0 BRA #label(join);
    NOP;
    #def_label(join) LDG.E R9,[{R2,R3}+128];
    IADD R10,PT,R8,R9;
""")
trial = body.schedule(cfg_scoreboards="bounded", scoreboard_pool=(5,))
trial.verify_schedule()
trial.randomize_schedule(seed=7).verify_schedule()
```

Here the two loads share SB5 and the add waits on it. The scheduler keeps
the same physical assignment, removes candidate waits at unguarded claims,
then checks each reaching definition, late read and completion independently.
A real dependence can restore a wait on a claim or require one later.
Within a block, a full unconditional wait can also subsume a later ordinary
wait on the same counter if no new claim intervenes. An execution-group
boundary ends that proof. A second path check restores any required
first-access waits, including individual words of an LDC result.
Verification repeats the checks on the encoded controls. Retiming retains
the policy. Control words alone carry no entry guarantee. After importing
scheduled SASS, use `verify_schedule(cfg_scoreboards="bounded")` only with
the same entry contract.

The [counter analysis](assembler/cfg_scoreboards.py) bounds the number
`K` of distinct histories in one warp. A possible split adds the counts
of its successors, even when they subsequently meet. A group-wide
`BRA.U.ANY` or `BRA.U.ALL` reducing Pg with default participation takes
their maximum. The UPq variant keeps the ordinary split bound.
Loops iterate to a fixed point with a cap of 32 lanes. Each path gets
`floor(63 / K)` outstanding claims per ordinary SB. At joins the forward
analysis takes the largest incoming count for each SB. It never relies on
a wait in a sibling group. Only an effective, unconditional wait can clear
the whole count. The allocator adds a wait before overflow and the verifier
rejects a schedule that exceeds the bound.

Guarded claims retain their waits. Dedicated streams and named threshold
counters are excluded from sharing. Calls, indirect transfers, partially
participating BSSY/BSYNC, explicit completion graphs and manual or external
protocols keep the conservative policy. The [experiment log](notes/sm120/schedule_fuzz_cfg_zh.md)
covers limits, remaining assumptions and paired GPU runs.

#### Randomizing timing

Use `randomize_schedule()` on a complete scheduled snapshot to exercise
different timings of the same program. The pass checks its input and output
using the same encoding and scheduling rules. It returns a new snapshot.

```python
from assembler import import_sass

base = import_sass("IADD R8,PT,R10,R11; NOP; NOP; FADD R9,R8,R12;").schedule()
for seed in range(8):
    trial = base.randomize_schedule(seed=seed)
    print([i.controls["stall"] for i in trial.instructions[:3]])  # sum is 6
    trial.verify_schedule()
```

Pass `stalls=False` to change only END_GROUP or `end_groups=False` to change
only stalls. The integer seed drives a local random generator. Supply the
same `latency_profile` and `indirect_policy` as for the original schedule.
The pass preserves physical operands, instruction order, scoreboard claims
and waits, reuse bits, fixed controls and code outside the caller CFG.

Each basic block keeps its total encoded stall count. Moving an internal
issue time by one cycle transfers one stall cycle between its two neighboring
intervals. For a path from instruction `a` to `b`, all intermediate changes
cancel, so only the difference between the two endpoint shifts consumes
slack. The pass samples bounded shifts in both directions and rechecks
paths through joins and loops. It samples legal END_GROUP settings subject
to the resulting stalls and reuse restrictions. This is a local search.
Some seeds may give identical results, especially on tight dependency chains.

#### Reuse planning

`MachineFunction.plan_reuse()` (or `assembler.plan_reuse(function)`) returns a
`ReusePlan` with the rewritten `<plan>.function`, `added`, `preserved` and
`required` / `rejected` decisions. The planner carries native nonzero masks
into the scheduled snapshot. A preserved mark has `consumer=None` when the
planner cannot establish a matching read.

For sm120's three-bit opex field, a reverse scan of each basic block tracks
the next fixed-collector read by source slot (`Ra/Rb/Rc`) and register parity.
It tracks the next write to each physical GPR independently.

- The current model assigns only forms with `timing.instruction_type` equal
  to `INST_TYPE_COUPLED_MATH` to the main collector. All other forms use
  independent collectors for planning purposes.
- Only a producer needs an opex bit for the source slot. All main-collector
  reads of `Ra/Rb/Rc` participate, even on forms that cannot mark the slot
  again. The first read affecting either bank in that slot must match the
  whole source group.
- Neither the producer nor any intervening instruction may write any word
  of the group. Writes through independent paths still count, even when
  a scoreboard wait covers the result.
- Guards, control flow and unknown register footprints stop the scan.
  An instruction with an observed `END_GROUP` may consume a mark but the
  scan does not look beyond it. Scheduling can change group boundaries,
  so a selected mark does not guarantee a hardware hit.
- The producer must allow `trans1..trans11` with `yield=0`. A read-after-write
  dependency on the immediately following instruction can require a longer
  stall even when the reuse consumer comes later. In that case the planner
  rejects the mark.

```python
f = import_sass("""
    FFMA R20, R4, R5, R6;[7:7:{}:1:1]
    FFMA R21, R4, R7, R8;[7:7:{}:1:1]
    EXIT;[7:7:{}:5:0]
""", controls="observed")
plan = f.plan_reuse()
assert [(m.producer, m.consumer, m.slot) for m in plan.added] == [(0, 1, "Ra")]
scheduled = plan.function.schedule()
scheduled.verify_schedule()
```

Reuse can also be made a hard input constraint. The mapping accepts an
instruction ID or label as its key and `Ra/Rb/Rc` (or `a/b/c` and full catalog
slot names) as values:

```python
f = import_sass("""
    #def_label(producer)
    FFMA R20, R4, R5, R6;
    FFMA R21, R4, R7, R8;
    EXIT;
""", required_reuse={"producer": ["Ra"]})
plan = f.plan_reuse()
assert {(m.producer, m.slot) for m in plan.required} == {(0, "Ra")}
```

Requirements are stored in `f.required_reuse`, retained by `plan.function`, and
may also be added at planning time with
`f.plan_reuse(required_reuse=...)`. An unsupported slot, source overwrite,
guard/control-flow violation or an encoding constraint raises
`ReuseConstraintError`. With requirements, `schedule()` enforces them and
preserves existing marks. Pass `schedule(reuse=True)` to select additional
optional operands. Use `plan_reuse(add=False)` for an explicit plan limited
to required and existing marks.

The planner intentionally treats the cache as producer-side semantic state,
not as a generic scheduler hint. In particular it rejects the `source ==
destination` read-modify-write pattern that would silently forward the old
value to the next instruction.

On sm120, `OMMA.SF`, `QMMA.SF` and `MXQMMA.SF` encode `reuse_src_h`
separately at bit 51. Write `.reuse` on the Rh register immediately before
URi, as in `..., R219, R12.reuse, URZ`. The lifter and scheduler preserve
this bit. The planner does not add it. The sixth bracket field and
`reuse_mask` cover only the three opex slots A/B/C.

On sm120, `STL.64` reads its data through `Rb` but has no opex reuse slot.
Marking the preceding `MOV.64` for B reuse can carry stale data across the
store and a scoreboard-waited load to a later `MOV.64`. See the
[Triton FP64 dot reproduction](notes/sm120/triton_test_core_handoff_zh.md#fp64-dot-reuse).

Unresolved indirect transfers and unbounded indexed register accesses can be
imported. Register SSA reports a missing input at a reachable site. Supply
`indirect_targets` and `instruction_inputs` with the same indices or labels
as the assembler. Calls retain a separate continuation edge. Interprocedural
SSA needs a callee summary and lies outside this prototype. Memory accesses
and protocol event descriptions are available through `inst.description`,
with caller-supplied facts in `inst.inputs`. Register SSA alone cannot
establish TMA object identity, barrier parity or inter-warp completion.

#### Physical analysis and editing

- The compiler retains ordered instructions with typed virtual registers
  before allocation. The assembler reconstructs SSA on physical operands
  for provenance. The v2 variant remains the source
  of encoding, connectors, memory effects, events and control domains.
- Track register class, tuple width/alignment, tied operands, precoloured
  values, reserved registers and their scope. A physical rename of one
  operand and a reassignment of a value and its uses are distinct edits.
  Indexed windows retain their physical layout unless equivalence is proven.
- Keep memory effects, execution groups and async completion events explicit.
  Fixed RAW uses the defining and consuming connectors. After physical
  assignment, rebuild WAR/WAW, source release and write completion. Allocate
  physical scoreboards, then constrain the issue distance from each claim
  to the instruction that actually waits. A guarded wait can satisfy its
  own use while obligations remain live at successors. Sibling paths retain
  their obligations at joins. Phi and masked-merge nodes occupy zero cycles.
- A [compiler session](sassllvm/EDITING.md) keeps its editable baseline
  before physical assignment. After an edit it reassigns registers,
  rebuilds physical hazards and schedules the complete kernel. A standalone
  `import_sass` still provides an analysis snapshot without any LLVM dependency.

#### Control solver and editing goals

The control-code solver takes ordered SASS with physical operands as input.
It assigns legal per-instruction stalls, yield bits, scoreboard claims and
wait masks. The caller owns instruction selection, ordering and register
assignment. The following goals describe the general case. See the
[implemented interface](sassllvm/EDITING.md#requests-and-revisions) for
supported edits and limits.

For sm_120, model fixed RAW, WAR and WAW edges at operand-slot and register-word
granularity. Model variable write completion and late source release as separate
events, with waits by their first conflicting use or overwrite. Only eligible
instructions can claim a scoreboard. Optimize steady-state loop issue time
including loop-carried edges. Cache-return and contention scenarios inform the
performance objective. Legality uses the target's scheduling rules. Record the
source of each rule or estimate. [sm_120 latency tables](sm120_latencies.txt) ·
[sm_120 encoded gaps and measured yield effects](notes/sm120/cublas_fixed_raw_schedule_zh.md)

The agent interface uses the same analysis for a single edit,
a batch of alternatives, and final legalization. A preview identifies the
blocking instruction, physical operand, required separation, gap already
covered and extra delay at the insertion point. For a variable event it names
the required wait and reports residual wait cycles only under an explicit
latency scenario. Comparisons can include later uses, the next iteration and
register pressure when the caller supplies that context. Previewing alternatives
leaves the input intact. Instruction IDs remain stable across edits so the
caller can apply a chosen edit and inspect the resulting schedule diff.

#### Interactive scheduling contract

| Operation | Result |
|---|---|
| `preview` | Evaluate several placements, register assignments or short instruction sequences against one revision. For each candidate report the earliest issue time, distance from the preceding issue, additional empty issue slots, and the instruction, operand and rule responsible. Flag overwriting a still-needed value separately from a timing hazard. |
| `fill` | Given remaining instructions and their semantic dependencies, find legal moves into a gap. Report their effect on the target and, where available, on loop time. A candidate may just move the idle slots elsewhere. |
| `apply` | Apply the selected edit against its base revision using stable instruction IDs. Respect locked assignments and order, and return the affected schedule and control-code diff. |
| `check` | Validate the completed schedule across region boundaries and loop backedges, and return the limiting dependencies and estimated steady-state cycles per iteration under each supplied scenario. |

Each result identifies its scope (prefix, known suffix, or full loop). A
variable-latency result names the required event and other claims sharing its
wait. Show elapsed issue distance even when the remaining wait is unknown.

#### LLVM integration

[Build the standalone LLVM 23 target](llvm-sass/README.md) and run the
compiler from the repository root.

```sh
python3 -m sassllvm llvm-sass/examples/inline.ll --emit sass
python3 -m sassllvm llvm-sass/examples/vadd.ll --interactive --emit patch -o build/edits.json
```

The second command accepts one JSON request per line. Begin with
`{"op":"inspect"}` and use the returned revision for later edits. The
[agent walkthrough](sassllvm/EDITING.md#first-edit) demonstrates preview,
apply and binary replay. Inline templates use typed constraints, including
tied inputs, fixed bases and declared scratch. They expand before final
control synthesis, so waits may cross their boundaries. Distinct contracts
cover [kernel reservations, fixed operands and value bindings](llvm-sass/README.md#inline-sass-and-binding-scope).
The allocator tracks [aligned groups and their component words](sassllvm/ALLOCATION.md).
Use `--phi-split` to compare loop PHI save locations after register
assignment and scheduling. An agent can [preview a save, fix its position
and replay the checked edit](sassllvm/EDITING.md#placing-phi-saves).

#### Further work on arbitrary physical rewrites

The current session replays supported edits from virtual instructions.
General edits to an arbitrary post-allocation program would require additional
equivalence checks. One possible workflow follows.

LLVM would first produce the whole kernel, subject to source-level reservations
and physical bindings. Take an immutable baseline after instruction selection,
register allocation, scheduling, spill insertion and expansion of operations
that occupy issue slots. Edit this target-specific machine IR before final
control-code synthesis and encoding. Keep the CFG, memory effects and alias
information, arithmetic flags, binding scopes, and the logical value reaching
each physical operand. Preserve old lane values on predicated writes and
incoming values on loop backedges. These facts give edits a reference even
when a register holds several unrelated values in one block.

An edit can move instructions, change the location of one definition and its
uses, or replace a region while keeping its input/output contract. Preview a
group of edits atomically. Compare observable live-outs and effects against the
baseline, separately check the new physical hazards and control codes, and show
the timing change under the selected scenario. Report proof assumptions,
counterexamples, device test coverage and unknowns explicitly. Save the patch
against a baseline revision so regeneration can detect stale edits.

---

## 6. Running kernels (`assembler.runner`)

```python
from assembler import assemble, CudaModule
mod = CudaModule(assemble(src))
d = mod.devmem_alloc(2048 * 4)               # device buffer
mod.device_write(d, struct.pack("<2048I", *data))
mod.launch("k", grid=(1,), block=(32,), args=[d, sel])
mod.synchronize()
out = mod.device_read(d, 128)
```

- `CudaModule(cubin, device=0)` — loads the cubin (CTypes driver API, no
  nvcc needed at runtime).  Per-parameter byte sizes are extracted from the
  cubin's `EIATTR_KPARAM_INFO` records (size code `(size<<2)|1`), so a launch
  packs each argument at the right width.
- `launch(func_name, grid=(1,1,1), block=(256,1,1), args=[...],
  shared_mem=0, stream=0)` — kernel args are pointers to each argument value:
  an `int`/pointer becomes an 8-byte slot; a `bytes`/`bytearray` argument
  (e.g. a 128-byte tensor-map descriptor) is passed at its full size.
  `func_name` accepts the plain kernel name (auto mangles).
- `devmem_alloc(size)` / `devmem_free(ptr)` / `device_read(ptr,size)` /
  `device_write(ptr,data)` / `devmem_set(ptr,val,count)`.
- The CUDA context is process-global and shared; `reset_context()` tears it
  down.  Do not destroy it inside `CudaModule.__del__` (see source).

---

## 7. Features currently exercised

- **Tensor-core MMA**: `HMMA.16816.F32.BF16/.F16` (m16n8k16),
  `IMMA.16816.U8.U8`, and `QMMA.16832.F32.E4M3.E4M3` (m16n8k32 fp8), plus block-scaled
  `QMMA.SF.16832.F32.<f>.<f>.E8 ... Re, Rh, URi` (MXFP8) and `MXQMMA`
  (`S2_6`).  A bit-accurate FDA model lives in `tools/hmma_model.py`.
- **Memory**: `LDG`/`STG` with `.E`/`.U8`/`.U16`/`.32`/`.64`/`.128`, `desc[]`
  descriptor addressing, `LDS`/`STS` (shared, incl. static window
  `#spec_const`), `LDCU` (uniform const load, the sm_120 name of `ULDC`),
  `LDGSTS` (cp.async), `LDSM` (ldmatrix), `ATOMS`, `RED`.
- **Control flow**: `BRA`, `BSSY`/`BSYNC`/`BREAK`, `BSSY`-style labels,
  `EXIT`, `NOP`, barriers `BAR`.
- **Integer/FP**: `IADD3(.X)`, `IMAD(.WIDE/.HI/.X)`, `SHF`, `LOP3`, `LEA`,
  `FADD`/`FMUL`/`FFMA`, `F2FP`, conversions, `MOV32I`/`MOV`, `S2R`, `P2R`,
  uniform ops (`UIADD3`, `ULOP3`, `USEL`, `UMOV`, …).
- **Decoder scripts** (`tools/decode_*.py`) validate encodings against real
  cuobjdump vectors and double as printers for the scalar form.

---

## 8. Known limits & sharp edges

1. **Result wait for MMA (HMMA/IMMA/QMMA)**: these are
   `INST_TYPE_COUPLED_EMULATABLE` and emit **no write scoreboard**.  Reading
   `Rd` too early faults with `CUDA_ERROR_ILLEGAL_INSTRUCTION` (0x715).
   Use **≥16 NOP after the MMA** before consuming the result (8 NOP is not
   enough with register-immediate operands; an LDG-fed operand that the MMA
   `req`'s delays it enough that 8 NOP can suffice, but 16 is the safe rule).
2. **QMMA srcFmt enum is not the spec's order**: probed values are
   `E4M3=0, E3M4=1, E2M3=2, E5M2=4, E3M2=5, E2M1=6` (grouped by mantissa
   width).  `decode_qmma.py` uses this table.
3. **QMMA fp8 specials**: fp8 inputs carry no NaN/inf specials — the
   all-ones exponent is an *ordinary* exponent (`0x7C` = 384); only the fully
   all-ones byte `0x7F/0xFF` is NaN.  Only the FP32 accumulator propagates
   NaN/inf.  (`HMMA` bf16/f16 *do* have NaN/inf semantics.)
4. **LDCU is the sm_120 name of ULDC** (`ULDC` as written for sm_90 won't
   match).
5. **Scoreboards are SB0–SB5 only**: `wr`/`rd` = 6 is rejected; 7 means
   "none".  A missing `req` is flagged by the dependency checker — read its
   `line:N` diagnostics.
6. **`#param` offsets are computed, not free-form**: `param_base = 0x380`,
   aligned layout.  Two parameters do not land at consecutive 0x358-style
   offsets you might guess; read `AssembleResult.params`.
7. **Fragments for MMA are probed, not from PTX tables**: the m16n8k16/m16n8k32
   slot→matrix layout (4× repetition of each a/b pair) is an *observed*
   equivalence that the FDA model relies on.  It is verified bit-exact but
   not re-derived from the ISA tables.
8. **Parallel test runs drift timing/descriptor tests**: tests that read
   per-stream driver state (`test_cache_desc` uses
   `cuStreamSetAttribute` access-policy windows) or measure cycles are moved
   to the serial set in `tools/run_tests.py`.  When adding a new GPU test,
   prefer independent buffers/streams.
9. **`0f<8 hex>` is the raw FP32 bit literal** (e.g. `0f3F800000` = 1.0).
   Decimal and `0x` integers are accepted for integer immediates.
10. **Errors**: `MatchError` = no variant matched (operand/modifier list
    included in the message); `EncodeError` = matched but the encoding
    failed a `CONDITIONS`/`TABLES_*` legality check.  Both carry enough
    context to act on.
11. **ncu profiling needs `STO_ENTRY` on the kernel symbol**: `st_other` bit 4
    (`0x10`, printed by `cuobjdump -symbols` as `STO_ENTRY`) marks the symbol
    as a kernel entry point.  ptxas sets it; the assembler does too now.
    Without it the cubin loads and runs normally, but ncu's counter-enabled
    replay fails with `LaunchFailed` for kernels that touch memory.  It is a
    flag bit, not a section/symbol index (verified on sm_120: any value with
    `0x10` set passes; regcount and `st_size` are not involved).

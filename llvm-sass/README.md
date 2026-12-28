# LLVM IR to sm_120 SASS

This out-of-tree target compiles one LLVM kernel to register-allocated SASS
and a loadable cubin. It uses LLVM 23 GlobalISel and this repository's
[sm_120 assembler](../ASSEMBLER_MANUAL.md). The Python entry point
runs the local selection driver and encodes the selected instructions
directly. Compilation requires neither PTX nor a GPU.

See the [sm_120 validation record](VALIDATION.md) for a Chinese quick start,
checked patch replay, RTX 5090 measurements and known limitations.

## Build and run

Run these commands at the repository root with CMake 3.20+, Ninja, Python
3.10+, a C++17 compiler, and LLVM 23 development libraries including the
static components and matching `llvm-tblgen`. The tested LLVM installation
reports `23.0.0git`. The target uses internal LLVM APIs, so an installation
from another major release is rejected at configure time.

```sh
cmake -S llvm-sass -B build/llvm-sass -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config --cmakedir)"
cmake --build build/llvm-sass -j6
python3 -m sassllvm llvm-sass/examples/vadd.ll
python3 -m sassllvm llvm-sass/examples/vadd.ll --emit cubin -o build/vadd.cubin
ctest --test-dir build/llvm-sass --output-on-failure
```

A source checkout can supply the LLVM libraries without an existing LLVM
installation. Set `LLVM_SRC` to its `llvm/` directory and `LLVM_BUILD` to
an out-of-tree build directory. For a development build with LLVM assertions
the following subset is sufficient.

```sh
cmake -S "$LLVM_SRC" -B "$LLVM_BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DLLVM_ENABLE_ASSERTIONS=ON \
  -DLLVM_TARGETS_TO_BUILD="" -DLLVM_INCLUDE_TESTS=OFF
cmake --build "$LLVM_BUILD" -j8 --target llvm-tblgen llvm-config \
  LLVMGlobalISel LLVMIRReader LLVMCodeGen LLVMSelectionDAG LLVMScalarOpts \
  LLVMInstCombine LLVMTransformUtils
cmake -S llvm-sass -B build/sass-checked -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DLLVM_DIR="$LLVM_BUILD/lib/cmake/llvm"
cmake --build build/sass-checked -j6
ctest --test-dir build/sass-checked --output-on-failure
```

The compiler searches `$SASS_LLC`, `build/llvm-sass/sass-llc` and then
`PATH`, in that order. Set `SASS_LLC` to the executable for a separate build
directory. CTest sets it automatically. The repository includes the sm_120
ISA and variant catalogs used at run time.

```sh
# Additional correctness checks on an sm_120 GPU
SASSLLVM_GPU=1 ctest --test-dir build/llvm-sass --output-on-failure
# Individual test names and deterministic edit/allocation stress cases
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 -m unittest discover -s tests/sassllvm -v
# Include the register-bank and editor timing probes on an otherwise idle 5090
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 SASSLLVM_TIMING=1 ctest --test-dir build/llvm-sass -V
```

### Input and output

Use textual IR, LLVM bitcode or `-` for stdin. For a module with several
definitions, add `--kernel NAME`. The entry is a non-variadic void function.
The launch ABI maps arguments in declaration order to `arg0`, `arg1`, …
in the cubin parameter block. The examples include
[a guarded grid](examples/vadd.ll), [loop PHIs](examples/loop.ll),
[a four-warp shared exchange](examples/shared.ll), [a constant table](examples/table.ll),
[a thread-private array](examples/private.ll), [a CTA vote](examples/cta_vote.ll),
[a warp reduction](examples/warp_sum.ll),
[a guarded CTA reduction](examples/reduce_tail.ll), [fixed operands](examples/fixed.ll)
and a tensor-core multiply expressed as either
[inline SASS](examples/tensor.ll) or [an LLVM intrinsic](examples/mma.ll).
[Staged BF16 GEMM](examples/staged_mma.ll) takes contiguous row-major
matrices. Each 32-thread CTA copies two tiles to shared memory, loads the
fragments with LDSM and computes a 16 × 8 matrix of FP32 results.
[BF16 HGEMM](examples/bf16_hgemm.ll) loops over K in steps of 16 with
four scalar FP32 accumulator PHIs and rounds to BF16 once on output.
Pass `(C, A, B, N, K)` for contiguous row-major matrices and launch
`grid=(N//8, M//16)`, `block=(32,)`. Use positive multiples of 16, 8 and
16 for M, N and K respectively, 16-byte aligned buffers, and matrix
element counts below 2³². Each CTA uses 768 bytes of static shared memory.
The example waits for both copies on every iteration.

The [four-warp BF16 generator](examples/bf16_gemm_4warp.py) emits a complete
LLVM kernel with a 128 × 128 × 32 CTA tile and four 64 × 64 FP32 warp tiles.
It explicitly pipelines LDGSTS into shared memory and LDSM into registers.
The eight copies per thread share one XOR-swizzled destination base. Four
A rows and two B rows use six address pairs. The right half of each B row
uses a 128-byte LDGSTS displacement.
The epilogue rounds once to BF16 and writes contiguous 16-byte vectors.
Use the same `(C, A, B, N, K)` row-major signature with 16-byte aligned
buffers, `grid=(N//128, M//128)` and `block=(128,)`. The generator's `grid`
helper checks the full-tile and indexing limits. Run from the repository root.

```sh
mkdir -p build/bf16-4warp
python3 llvm-sass/examples/bf16_gemm_4warp.py --stages 3 -o build/bf16-4warp/stage3.ll
python3 -m sassllvm build/bf16-4warp/stage3.ll --schedule tuned -o build/bf16-4warp/stage3.tuned.sass
python3 -m sassllvm build/bf16-4warp/stage3.ll --schedule tuned --zero-pairs -o build/bf16-4warp/stage3.cs2r.sass
python3 -m sassllvm build/bf16-4warp/stage3.ll --schedule tuned --zero-pairs --phi-split -o build/bf16-4warp/stage3.split.sass
python3 -m experiments.sm120_schedule.bf16_4warp --schedule both
```

The last command builds the single-stage control, double and triple buffers,
and replayable agent edits that pin the loop-carried register tiles.
Add `--compare-original` to include the original images after checking their
cubin hashes. Both the generator and experiment accept `--late-ldsm` to
issue each next-tile LDSM after its four-HMMA column. This helps some short
K cases. See the [address layout, RTX 5090 measurements and GPU checks](../experiments/sm120_schedule/bf16-address-results.md).

The optional [PHI save search](../sassllvm/ALLOCATION.md#loop-phi-saves)
reduces the three-stage loop from two scalar MOVs to one. The existing
pipeline and selected instruction order stay intact. The
[paired measurements](../experiments/sm120_schedule/bf16-phi-split-results.md)
include the emitted SASS and replayable placement edits.

[Softmax](examples/softmax128.ll) uses four FP32 words per lane, two
butterfly reductions and approximate math. Each warp processes one row
of 128 finite inputs. Use 16-byte aligned arrays and a whole number of
CTAs. For 256 rows a grid of 64 CTAs with 128 threads each suffices.

| Command or flag | Result |
| --- | --- |
| `build/llvm-sass/sass-llc kernel.ll` | Selected LLVM machine instructions as structured JSON with virtual registers, block edges and memory facts |
| `python3 -m sassllvm kernel.ll` | SASS dialect with physical groups, full controls, labels and kernel attributes |
| `--prepare` | Inline reachable helper bodies, promote local storage, combine IR and simplify the CFG |
| `--dump-mir` | Diagnostic LLVM MIR after each stage on stderr |
| `--emit cubin -o kernel.cubin` | Checked ELF image containing one sm_120 kernel |
| `--emit mir` | Assembler Machine IR with physical operands and scheduled controls |
| `--emit inspect` / `--emit check` | JSON describing editable sites or verified physical issue slots |
| `--interactive` | Read one JSON request per line from stdin for a file input |
| `--emit patch -o edits.json` / `--patch edits.json` | Save or replay a revision-checked transaction |
| `--order default`, `pressure`, `reuse`, `source` | Select an initial ordering strategy |
| `--pressure-retry` | Try distinct orders before spilling or rematerializing when the initial budget fails |
| `--no-order` | Preserve the order after selection and PHI expansion |
| `--schedule tuned` | Use measured operand gaps, grouped scoreboards and balanced reuse |
| `--scoreboards conservative`, `bounded`, `grouped` | Override just the [scoreboard policy](../sassllvm/EDITING.md#scoreboard-allocation) of the chosen schedule |
| `--pin v0=8 --reserve R0,R1,UR0` | Fix a virtual register base and exclude words from the whole entry |
| `--uniform` | Promote eligible entry parameters to LDCU and uniform arithmetic sources |
| `--zero-pairs` | Materialize all-zero 64- and 128-bit GPR tuples with one or two `CS2R` reads of `SRZ` |
| `--phi-split` | Compare loop PHI save positions after coloring and scheduling |
| `--max-regs 32` | Limit assigned GPR names to R0 through R31 |
| `--no-bank-aware` / `--no-reuse` | Disable RF read-bank balancing or optional operand reuse |
| `--writeback-aware` | Try to avoid overlapping dense same-bank writes with a hot scalar LDG completion |
| `--no-spill-predicates` | Disable the default fallback that saves excess predicates as 0 or 1 in GPRs |
| `--rematerialize` / `--spill` | Allow pressure-driven rebuilding or local-memory spills when coloring fails |

### Clang as an optional IR frontend

[The SAXPY example](examples/saxpy.cu) has a plain kernel and a second one
with inline SASS. Clang stops after writing LLVM IR. NVVM intrinsics such as
`llvm.nvvm.read.ptx.sreg.tid.x` name operations in that IR and map directly
to the target's instruction set and launch ABI.

```sh
clang++ -x cuda --cuda-device-only --cuda-gpu-arch=sm_120 \
  -nocudainc -nocudalib -O3 -ffp-contract=fast -S -emit-llvm \
  llvm-sass/examples/saxpy.cu -o build/saxpy.ll
python3 -m sassllvm build/saxpy.ll --kernel saxpy_inline --schedule tuned \
  --emit cubin -o build/saxpy.cubin
```

[The unoptimized example](examples/affine_map.cu) uses a device helper, a
local array and inline `IMAD`. Clang can also hand off LLVM bitcode.

```sh
clang++ -x cuda --cuda-device-only --cuda-gpu-arch=sm_120 \
  -nocudainc -nocudalib -O0 -emit-llvm -c \
  llvm-sass/examples/affine_map.cu -o build/affine.bc
python3 -m sassllvm build/affine.bc --prepare --emit cubin -o build/affine.cubin
```

`--prepare` (Python `prepare=True`) chooses the single marked CUDA kernel
if it is unambiguous. Use `--kernel` for other multi-definition modules.
The pass removes `optnone` and `noinline` on reachable definitions, inlines
direct calls in postorder, combines their reserved registers, and uses LLVM
SROA, mem2reg, InstCombine and SimplifyCFG. Source bindings follow surviving
values through those rewrites. `--dump-mir` also prints the prepared IR.
The default leaves IR optimization to the caller.

### Python

```python
from pathlib import Path
from assembler import CudaModule
from sassllvm import compile_ir

image = compile_ir(Path("llvm-sass/examples/inline.ll").read_bytes())
print(image.sass)
print(image.allocation.bindings)
gpu = CudaModule(image.cubin)
out = gpu.devmem_alloc(4)
try:
    gpu.launch("inline_mad", grid=(1,), block=(1,), args=[out, 13, 7])
    gpu.synchronize()
    assert int.from_bytes(gpu.device_read(out, 4), "little") == 160
finally:
    gpu.devmem_free(out)
```

### Uniform parameters

To explore the uniform register file, use `compile_ir(source, uniform=True)`
or pass `--uniform` to the CLI. For a custom editor pipeline use
`sassllvm.uniform.select_uniforms(select_ir(source))` before opening the
session, passing any pins, reserved words and required reuse marks.
The pass promotes a 32- or 64-bit parameter only when every use is an
encodable instruction in the entry prefix. It can share a stride GPR for
`IMAD.WIDE` instructions whose base now uses a uniform pair. This trades
one additional materialization for fewer GPR pairs. The resulting sites
and register files are part of the initial editor state, so use the same
flag when replaying a patch.

## Inline SASS and binding scope

The [inline example](examples/inline.ll) keeps the original value of
`%a` live across a destructive instruction. LLVM operand 0 is tied to
operand 1. The named value still has its old meaning after the call.

```llvm
%r = call i32 asm sideeffect
    "IADD $0, PT, $1, $2; IMAD $0, $0, $3, $2;",
    "=&r,0,r,n,~{memory}"(i32 %a, i32 %b, i32 7)
```

| Constraint | Operand |
| --- | --- |
| `h` | Low 16 bits of one GPR, upper bits unspecified |
| `r`, `f` | One 32-bit GPR word |
| `l` | Two consecutive GPR words, even base |
| `q` | Four consecutive GPR words, base divisible by four |
| `u` | A warp-uniform 32-bit word or even-aligned 64-bit pair |
| `b` | One predicate |
| `n`, `i` | Integer constant, up to 64 bits |
| `{R8}`, `{P2}`, `{UR4}` | Fixed physical base at the assembly boundary, width from LLVM type |
| `=r`, `=&r`, `0` | Output, early-clobber output, input tied to output 0 |
| `~{R7}`, `~{P0}`, `~{UR2}` | Scratch word private to this assembly fragment |
| `~{memory}` | Memory clobber. All inline regions are ordering boundaries |

Use `$0` for the whole group and `${0:1}` for its second word. The driver
checks constraints and the Python expander validates the SASS using distinct
test registers, with ties preserved. All output words need a definition or
tied input. A literal scratch register needs a declared clobber and a
definite write before any read. Multi-instruction regions protect inputs
from early overwrites. Use straight-line instructions without labels,
directives or scheduling brackets. The final scheduler sees dependencies
through the entire region, including boundary copies.

Use a uniform input only when its value is identical across participating
lanes. A dynamic GPR input goes through `R2UR`, which captures the first
active lane. A single-use argument or literal can instead be materialized
directly in the requested group. A returned UR is broadcast back to GPRs.
The assembly region owns synchronization when it uses warp-shared state.
For example, a kernel argument `%stride` is uniform.

```llvm
%next = call i32 asm "UIADD3 $0, $1, 0x1, URZ;", "=u,u"(i32 %stride)
```

If a physical issue path cannot encode its required delay, the assembler
returns a structured `StallCapacityError`. The compiler places the necessary
`NOP` slots immediately before that consumer and reruns control synthesis.
`image.padding` maps each extra ID to its reason. For instance, the
[HMMA example](examples/tensor.ll) uses one additional issue slot between
the tensor operation and the store. A useful independent instruction in
the same gap can make the padding unnecessary. Operand numbering and reuse
requests still refer to the original template.

[bind.ll](examples/bind.ll) shows longer-lived constraints. Use the
`"sass.bind"="R8"` parameter attribute or `!sass.bind !{!"P3"}` instruction
metadata to pin a value throughout its live range. Reserve a list of words
for the whole kernel with `"sass.reserve"="R0,R1,UR0"`. The source constraints
also apply when the agent recompiles an edit. Incompatible hard constraints
produce an error.

## Editing and verification

See the [agent API](../sassllvm/EDITING.md) for a runnable edit and replay,
the JSON-lines protocol, candidate timing and the scope of rewrite checks.
See [register assignment](../sassllvm/ALLOCATION.md) for allocation,
pressure diagnostics, RF measurements and local-memory frames.

1. The C++ driver parses and verifies LLVM IR, infers pointer address spaces,
   then runs IRTranslator, private, constant and shared memory layout, staging, tensor fragment
   grouping, packed and vector lowering, tuple PHI recovery, arithmetic
   expansion, Legalizer, address formation and target combines.
   [TuplePHI](TuplePHI.cpp) matches single-use scalar PHIs by predecessor
   and word index. A complete ordered pair or quad on each backedge can
   keep its tuple through the loop, with a scalar seed packed on entry.
   [SharedAddress](SharedAddress.cpp) preserves the original placement of
   a scale outside a cycle when lowering a shared address used inside it.
   RegBankSelect and InstructionSelect
   produce target instructions. Dominator-based common subexpression
   elimination reuses pure computations while preserving bindings. A
   separate pass sinks single-block constants to their uses, treating
   PHI operands as edge uses and avoiding new work inside loops. The
   convergence pass and LLVM machine verifier check the selected program.
2. The exporter visits typed MachineOperands directly. The Python passes in
   [sassllvm](../sassllvm/) lower selected pseudos, resolve PHI edges, fold
   immediates and form blocks with stable IDs. A local list scheduler can
   reorder independent instructions.
3. Allocation assigns aligned groups with CFG liveness, tied operands and
   physical reservations. Read-bank balancing and reuse are enabled by
   default. Excess predicates can use GPRs. Rematerialization, local
   spills and writeback tuning are opt-in. The latter
   assumes a hot scalar LDG followed by dense writes. See the
   [timing evidence](../notes/sm120/rf_writeback_conflict.md) before enabling it.
4. The assembler imports physical SASS, solves controls, verifies the schedule,
   reassembles with strict dependency checks and compares encodings. A bad
   candidate cannot replace the committed session image.

`default` keeps conservative scheduling. `tuned` adds measured rules for
specific operand forms. The composed profiles in
[`assembler/latencies`](../assembler/latencies) cover raw gaps, scalar
pairs, kernel pairs and math pairs. The last group shortens selected
adjacent, unpredicated dependencies to five cycles. The
[large-grid checks](../experiments/sm120_schedule/check_pairs.py) compare
those forms with a relaxed schedule across instruction alignments.
The [RTX 5090 measurements](../experiments/sm120_schedule/snapshot-results.md)
separate identical physical instruction streams from complete compiler
comparisons. A [separate FP64 run](../experiments/sm120_schedule/fp64-residual-results.md)
measures the revised division and square root lowering.
Variable latency, cache state and contention affect elapsed
time. A verified schedule alone makes no numerical equivalence guarantee.

## Coverage and limits

- Scalar i1, i8, i16, i32, i64, half, bfloat, float and double for selected
  operations.
  The launch ABI accepts i8, i16, i32, i64, half, bfloat, float, double and
  64-bit pointers. `Kernel.pointer_params` records their zero-based argument
  indices for launch tools. For older inputs without metadata it is `None`.
  Each i8 or i16 argument occupies its natural byte width in the parameter
  block and one GPR when loaded. No byval arguments.
- Byte and halfword loads, stores and integer arithmetic preserve the low
  bits in a full register. Sign-sensitive operations and comparisons extend
  the appropriate inputs. A single-use extension to i32 can select a signed
  or unsigned load directly in global or shared memory.
- Integer arithmetic, bitwise operations, shifts, comparisons, select, casts
  and common address calculations. Integer intrinsics on 8/16/32/64-bit
  values include `ctpop`, `ctlz`, `cttz`, `bitreverse`, `bswap` (16 bits or
  wider), `abs`, signed and unsigned minimum and maximum, and `fshl`/`fshr`.
  Funnel shifts reduce their shift amount modulo the element width.
  A constant i64 shift reads the crossing word first so an aligned result
  can reuse the source pair. Arithmetic and logic can encode each 32-bit
  half of an integer literal directly. FP64 arithmetic can encode a literal
  whose low word is zero.
  Signed and unsigned `*.with.overflow` add/subtract/multiply return both
  the wrapped result and the i1 flag. Saturating add, subtract and left
  shift cover the same integer widths. The 64-bit multiply-high expansion
  uses word products and carries to retain all significant bits.
- Scalar signed and unsigned division and remainder on 8/16/32/64-bit
  integers. Constants use shifts or LLVM's multiply-high recipes. With
  a variable divisor the compiler emits an exact restoring loop with
  one iteration per bit. This fallback is slow. Same-block division and
  remainder on the same inputs share the quotient. LLVM's undefined
  division cases have no guaranteed result.
  The selector folds single-use sums into `IMAD` or `IADD3` and boolean
  trees with up to three inputs into `LOP3.LUT` or `PLOP3.LUT`. The editor
  exposes an input swap with a corresponding truth table for reuse tuning.
  A `sass.bind` on an intermediate prevents folding it into a user.
- Floating add/subtract/multiply, sign,
  absolute value, comparisons and FMA. Contraction requires permission on
  both source operations. Scalar FP32/FP64 arithmetic and comparisons can
  consume negation and absolute value through operand modifiers. Standalone
  sign operations preserve NaN payloads exactly. As allowed by LLVM, the
  sign of an arithmetic NaN can differ from a separate sign change followed
  by arithmetic. Scalar half, bfloat, float and double support
  `copysign`, `minnum`/`maxnum`, `minimum`/`maximum`, `minimumnum`/`maximumnum`,
  `trunc`, `ceil`, `floor`, `round`, `roundeven`, `rint` and `nearbyint`.
  Default nearest-even rounding applies to the last two. `is.fpclass`
  tests the input bits, including subnormals under FTZ.
  FP32 supports IEEE and preserve-sign FTZ modes
  (`denormal_fpenv(float: preservesign)`). Other formats use IEEE mode.
- Scalar NVVM `add`, `mul` and `fma` intrinsics with explicit `rn`, `rm`,
  `rp` or `rz` rounding lower to a single FP32 or FP64 instruction.
  The FP32 forms take their FTZ behavior from the intrinsic. Add and FMA
  also support saturation, as in `llvm.nvvm.fma.rp.ftz.sat.f`. Explicitly
  rounded products retain their own rounding step before a later sum.
- FP32 `llvm.sqrt`, `exp`, `exp2`, `exp10`, `log`, `log2`, `log10` and
  `tanh` with the `afn` flag may use approximate single-precision MUFU
  instructions. Exponential base conversion rounds before exponentiation.
  For generic logarithms a short series around 1 reduces relative error. Explicit NVVM approximate
  sqrt, rsqrt, ex2 and lg2 accept either denormal mode. Rcp and div support
  the explicit approximate FTZ forms. A non-FTZ operation scales subnormal
  inputs (or very small exp2 results) around MUFU. The NVVM suffix selects
  the mode even when the function requests the opposite one.
- FP32 square root uses a native seed and an FP32 fused residual.
  Comparing the residual with the spacing to the neighboring float
  determines the nearest result. Scaling small inputs keeps the residual
  normal. Run `python3 experiments/sm120_math/check_fp32.py --all-sqrt`
  to sweep every FP32 input bit pattern.
- FP32 division checks the input exponents. In its fast range, a
  reciprocal estimate and two fused residuals locate the nearest pair of
  possible quotients. Comparing twice the residual with the divisor times
  the gap between those values selects the correctly rounded one.
  Extreme magnitudes, zeros and nonfinite inputs follow a slower path.
- The FP32 division fallback and FP16/BF16 division and square root use
  a high-word reciprocal or reciprocal square root estimate, FP64 residual
  corrections and a final format conversion. A separate path preserves signed zeros,
  infinities and NaNs. Compare with host `float` via
  [check_fp32.py](../experiments/sm120_math/check_fp32.py). It tests
  50,331,648 inputs per operation including random data and complete
  significand sweeps. It accepts any quiet NaN when the reference is NaN.
- Scalar FP64 division and square root normalize the input significands,
  refine high-word seeds and use a fresh DFMA residual to decide final
  rounding, including on the coarser subnormal output grid. See the
  [derivation and seed checks](../experiments/sm120_math/binary64.md).
  Negative square roots
  return quiet NaN except for negative zero, whose sign is preserved.
  Dynamic rounding modes and floating-point exceptions are unsupported.
  [check_fp64.py](../experiments/sm120_math/check_fp64.py) uses 16,777,216
  host comparisons per operation. The cases include every combination
  of the two 11-bit exponent fields and significands near rounding ties.
- Scalar FP16/BF16 to and from FP32/FP64, FP32 to and from FP64, and direct casts to and from signed and
  unsigned 8/16/32/64-bit integers. The integer-to-float result rounds once,
  including for i64 inputs. Floating-to-integer conversion truncates toward
  zero for the range defined by LLVM. Integer-to-FP32 selection for an i32
  source exposes both `I2FP` and `I2F` to the editor.
- Two- and four-element vectors of 32-bit words support constant or
  dynamic extraction and insertion, shuffles, scalar-predicate selects
  and lane-wise integer and FP32 arithmetic. Dynamic extraction uses a
  balanced select tree. Nonvolatile loads and stores aligned to a word
  can split into naturally aligned 32- or 64-bit accesses. An unused
  component can disappear before allocation.
  Vector reductions cover integer sum, product, bitwise operations and
  extrema, plus FP32 sum, product and extrema. Floating sums and products
  follow the LLVM initializer and lane order unless `reassoc` permits a tree.
- The LLVM Scalarizer handles extra fixed vector shapes and per-element
  predicates before GlobalISel. This includes vector comparisons feeding
  selects, boolean mask reductions and longer integer and floating
  reductions. Consecutive word accesses can recombine into aligned tuples.
  Non-power-of-two shapes use LLVM's allocation stride but only access
  their actual data words. Scalable vectors are unsupported.
- Masked vector loads and stores, gather/scatter and
  expandload/compressstore lower through LLVM's masked-memory pass.
  Explicit conditional control flow guards dynamic accesses. Disabled
  elements do not dereference their addresses. Preserve natural element
  alignment on the pointer argument. For contiguous masked memory over
  four words, [these tests](../tests/sassllvm/test_masked.py) demonstrate
  the LLVM 23 signatures and passthrough semantics.
- A scalar half uses the low result of `HADD2`, `HMUL2` or `HFMA2`.
  A pair (`<2 x half>`) uses both lanes of one word. Constant halfword
  insert/extract and shuffles use copies or `PRMT`. Converting two floats
  to two halves selects `F2FP.F16.F32.PACK_AB` with LLVM element zero in
  the low half of the result.
- Scalar and paired bfloat support arithmetic, FMA, permutations and FP32
  casts. Scalar comparisons use the low result of `HSETP2`. LLVM 23
  GlobalISel in the tested SDK rejects bfloat instructions. The target
  preserves their raw bits in half-sized storage and lowers each
  format-sensitive operation to a typed pseudo before legalization.
  Unsupported BF16 operations are diagnosed. The paired NVVM pack
  intrinsic takes the high element first.
- Dense NVVM row/column MMA with 32-bit accumulation supports BF16 and
  FP16 (m16n8k16), all four E4M3/E5M2 pairs and signed/unsigned 8-bit
  integer pairs (m16n8k32). Use full warps. The fragment pass recovers
  contiguous tuples from the intrinsic's scalar input and output ABI.
- The `llvm.nvvm.cp.async` family uses `LDGSTS` for 4, 8 or 16 bytes
  with CA, or 16 bytes with CG. Source pointers use address space 1 and
  destinations use address space 3. The `.s` form supports zero, the full
  size, or a select between them for per-lane zero-fill. Partial byte counts
  are diagnosed. Supply the required natural alignment at launch.
  The address passes fold signed 20-bit shared and 12-bit global
  displacements into `LDGSTS` and signed 24-bit offsets into `LDSM` and `STSM`.
  Commit and wait operations share one scoreboard stream. Wait counts are
  0 through 7. Wait-all commits the pending group and drains the stream.
  The kernel author must put waits and inter-thread barriers before reuse.
  An earlier shared-memory access can finish out of order with an async
  overwrite on sm_120. If any incoming path has such an access, the
  first copy includes three predicated-off LDS requests. The
  [contention experiments](../experiments/ldgsts_dummy_lds/CORRECTNESS.md)
  explain this sequence. Recheck generated code with
  `PYTHONPATH=.:tests/sassllvm SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 -m unittest test_async_order`.
  Inline SASS authors must protect copies inside their own templates.
- The `ldmatrix` and `stmatrix` NVVM intrinsics support m8n8 b16 with
  one, two or four fragments and optional transpose. Use complete
  converged warps, shared pointers in address space 3 and 16-byte aligned
  rows. These operations and async copies anchor the instruction order.
- Global address calculations with a signed or unsigned 32-bit index
  can share a full-width `IMAD.WIDE` base in the same block. The selected
  LDG/STG uses a signed 24-bit byte displacement when it fits. For a
  dynamic byte pitch, `base + zext64(row) * zext64(pitch)` uses one
  register-form `IMAD.WIDE.U32` when both inputs are i32. Extending
  an i32 product instead preserves its 32-bit wraparound. Explicit
  bindings on the extensions or the product keep those values materialized.
- `llvm.memcpy`, `llvm.memmove` and `llvm.memset`, including the inline
  copy and fill forms. Short, constant transfers of up to eight times
  the access width snapshot the input before storing. Loop expansion
  handles larger sizes, dynamic unsigned lengths and either direction of
  overlap. Accesses use 1, 2, 4, 8 or 16 bytes according to alignment,
  with smaller transfers for the tail and byte accesses for volatile
  intrinsics. For a long or dynamic move between shared and global memory,
  use explicit address spaces 3 and 1. A generic pointer may alias a
  shared object and cannot be compared directly with a shared pointer.
  Moves between distinct fixed allocas or between an alloca and an entry
  pointer can use a forward loop once both base objects are known. A move
  within one private array still handles overlapping byte ranges.
- Entry-block `alloca` with a fixed byte count in address space 0 or 5
  gives each thread distinct storage. The private layout pass traces
  GEPs, casts, selects and PHIs. It retains the pointer width for
  comparisons and uses a 32-bit byte index at `LDL` and `STL`. Objects
  may require up to 16-byte alignment. Naturally aligned 1, 2, 4, 8 and
  16-byte operations include volatile reads and writes. Space 5 accepts
  32- and 64-bit pointers with matching index widths. The frame grows
  down from the ABI stack top. [Spill slots](../sassllvm/ALLOCATION.md)
  go below the fixed objects, with a combined limit of 512 KiB per
  thread. Actual launch resources depend on the grid and device.
  Use `--prepare` to promote eligible objects before allocating the frame.
  Dynamic sizes, escaping pointers, atomics and mixing private and
  nonlocal pointers in the same PHI or select are rejected.
- Initialized `addrspace(4) constant` objects live in the cubin's
  `.nv.constant3` section. [The example](examples/table.ll) reads a scale
  and an indexed array of signed halfwords. Fixed-size scalar, vector,
  array and structure initializers use the module's little-endian
  layout and alignment. The referenced objects, including padding, must
  fit in 64 KiB. Indexed loads use the low word of a 32- or 64-bit
  byte offset. Non-atomic reads of 1, 2, 4 or 8 bytes select `LDC`.
  A nonvolatile aligned four-word vector splits into two pairs.
  Copy and move intrinsics can read the bank. Only immutable data
  embedded at compile time is supported. There are no host-updatable
  symbols, pointer relocations or generic addresses for these offsets.
- Naturally aligned global accesses in address spaces 0 and 1. Shared
  memory in address space 3 uses 32-bit or 64-bit pointers. Uninitialized
  static objects occupy up to 48 KiB, with a 0x400 byte driver window.
  An external zero-length array begins after the aligned static objects.
  Supply its byte count as `shared_mem` at launch. For LDS and STS, the
  shared address pass factors the low 32 bits of a scaled index once in
  each block, then folds object offsets and constant terms into the access.
  Integer conversions of the original pointer still observe its full width.
- Adjacent 32-bit accesses to the same object can become a 64- or 128-bit
  `LDG`, `LDS`, `STG` or `STS`. Alignment can follow from the access, from known zero
  address bits in LLVM IR, or for shared memory from the byte stride
  and displacement. Global addresses retain their full 64-bit differences
  even when the low words appear consecutive. Bound scalars remain separate.
  Loads can span other reads. The pass delays consecutive writes of distinct
  scalars to the last store, without crossing another memory operation.
  Volatile and atomic accesses, inline assembly and convergence barriers
  end a run.
- Naturally aligned 32/64-bit global atomic loads, stores, compare/exchange
  and read-modify-write operations. Supported integer operations are add,
  subtract, exchange, AND, OR, XOR, signed and unsigned min/max, and 32-bit
  wrapping increment/decrement. Global floating add supports FP32 and FP64.
  Shared memory supports the 32-bit integer set, 64-bit add/subtract and
  exchange, and compare/exchange at both widths.
- Atomic sites anchor scheduling. Global accesses use `.STRONG` at SM, GPU
  or SYS scope. The default LLVM system scope maps to SYS. Cluster scope
  rounds up to GPU. Acquire adds a following fence, release a preceding
  fence, and sequential consistency uses `MEMBAR.SC` on both sides. CAS uses
  the merged order on both paths. See [publish.ll](examples/publish.ll)
  for a bounded two-warp message-passing example. Hardware tests cover
  device memory on one GPU. They do not establish host or peer visibility.
- Direct branches, loops, PHIs and integer `switch` use ordinary labels.
  Dense switches also lower to direct branches. `--prepare` balances
  residual switches with LLVM LowerSwitch before IR translation.
- Thread/block/grid dimensions and lane ID.
  The NVVM special-register reads include `lanemask.eq/le/lt/ge/gt`,
  `warpsize`, `smid`, `warpid`, `nwarpid`, `clock`, `clock64`,
  `globaltimer` and `globaltimer.lo`. `warpid` is a resident slot on the
  SM. Compute the logical warp within a CTA from the linear thread index.
  Time and execution location reads anchor ordering and cannot be
  rematerialized. `llvm.readcyclecounter` selects the same `CS2R` as
  `clock64`. Reads alone do not wait for outstanding memory operations.
- Blocking CTA reductions `llvm.nvvm.barrier.cta.red.{popc,or,and}`
  support the `.all` and `.aligned.all` forms with a constant slot 0–15.
  Each reduction selects a single editing site containing `BAR.RED` and
  the immediately following `B2R.RESULT`. The integer count or predicate
  is equal across the CTA and can guard another collective. Counted
  subgroups and split-phase arrivals are unsupported.
- CTA barriers and full-mask warp exchange, vote, match and integer reduction
  support uniform loops as well as joins after divergent branches.
  Machine uniformity analysis treats thread and lane IDs, memory loads,
  inline SASS results and warp operations as potentially divergent across
  a CTA. A branch that may split the CTA marks its successor paths through
  the block before its immediate postdominator. A collective on a partial
  path or with a divergent trip count is rejected. Reconvergence uses
  `WARPSYNC.ALL` before the first collective at a join. Launch complete
  warps and ensure all paths terminate. Inline SASS must supply its own
  synchronization.
- The current target is a standalone executable linked against LLVM, so
  installing it leaves the system `llc` unchanged. Only sm_120 is supported.
  Device calls must be inlined before selection. `--prepare` handles
  direct, non-recursive helpers and promotable locals.
  Unsupported intrinsics, arithmetic or memory forms are rejected.
  Use `--dump-mir` to locate an unsupported stage.

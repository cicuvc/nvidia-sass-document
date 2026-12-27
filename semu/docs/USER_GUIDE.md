# Running semu

semu executes SASS from SM90, SM100 and SM120 cubins on a CPU. The loader reads the
target from the image. Each launch has its own configuration, so a process can run
kernels for several targets without changing global decoder state.

Run the examples from the repository root. See the [quick start](../README.md),
[C++ examples](API_EXAMPLES.md) and [Triton replay guide](TRITON.md).

## Build

Use CMake 3.20 or later with a C++20 compiler. The tables in
[generated/](../generated/) are checked in. Building the core library and CLI
does not require Python, nvcc, a CUDA driver or a GPU.

```bash
cmake -S semu -B semu/build-rel -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build semu/build-rel -j4
ctest --test-dir semu/build-rel --output-on-failure
SEMU=semu/build-rel/cli/semu
"$SEMU" --version
```

| CMake variable | Default | Effect |
|---|---|---|
| `SEMU_BUILD_CLI`, `SEMU_BUILD_TESTS` | ON | Build the CLI and the CTest targets |
| `SEMU_WERROR` | ON | Treat compiler warnings as errors |
| `BUILD_SHARED_LIBS` | OFF | Link the tools and tests to a shared semu_core |
| `SEMU_ENABLE_SANITIZERS` | OFF | Enable AddressSanitizer and UndefinedBehaviorSanitizer |
| `SEMU_ENABLE_TSAN` | OFF | Check host concurrency with ThreadSanitizer in a separate build tree |
| `SEMU_ENABLE_LLVM` | OFF | Compile the ORC JIT using an LLVM development installation |
| `SEMU_ENABLE_TRITON_TESTS` | OFF | Register offline compiler and replay tests with `SEMU_TRITON_PYTHON` |
| `SEMU_ENABLE_CUDA_TOOL_TESTS` | OFF | Register CPU replays that compile with nvcc or ptxas |
| `L1TEX_ARCH_DIR` | Sibling `../arch/l1tex` if present | Compare the estimator against the external Python reference |

Use `-DLLVM_DIR="$(llvm-config --cmakedir)"` if CMake cannot locate LLVM. The
[fast backend guide](FAST_BACKEND.md) lists build examples and throughput
measurements. Check the CPU test prerequisites in the [README](../README.md)
before comparing test counts across machines.

## Decode or inspect a cubin

```bash
"$SEMU" capability --arch=sm90 --json
"$SEMU" capability --arch=sm100 --full
"$SEMU" disasm --arch=sm90 0x794d 0x000fea0003800000
"$SEMU" inspect tests/m2_smoke.cubin
"$SEMU" list-kernels tests/m2_smoke.cubin
"$SEMU" load tests/m2_smoke.cubin
"$SEMU" disasm tests/m2_smoke.cubin k
```

`inspect` exposes ELF sections, symbols and kernel metadata. `load` performs
executable validation. An instruction word consists of a low and high 64-bit
integer. Use `--arch` for raw words, including pairs read from stdin. Its
default is SM120. The same bits can select different instructions on different
targets. Omit `--arch` when disassembling a cubin. The image selects its target.

The manifest counts encoding variants, including alternate spellings. Look up
the class and its notes before depending on a modifier. The functional tier
covers implemented families within the documented operand restrictions.
Decode-only also includes experimental paths with changing semantics.

| Family | Evidence and limits |
|---|---|
| FP, integer and packed arithmetic | See [packed operations](PACKED.md) and [FP vectors](FP_VECTOR.md) for rounding, conversion and special-value cases |
| MUFU | [Fixed-point evaluator and evidence](../third_party/sfu_sim/README.md) for all 26 forms. Full software comparison for 14 forms and sample coverage on H100 and RTX 5090 |
| HMMA, GMMA, UMMA and TMEM | The [matrix guide](MATRIX.md) identifies shape, layout, accumulation and hardware checks per target |
| OMMA | `gpu_waiver` remains in force |
| QMMA E3M2 and E2M3 | `user_skip` remains in force for GPU comparison. CPU model checks are separate |
| MXQMMA and UTMALDG / UTMASTG / UTMAREDG | Experimental execution for supported forms. The capability contract remains decode-only |
| Cache models | Trace estimates carry confidence levels. Bypassed LDGSTS wavefront and conflict estimates remain unsupported |

Graphics-only instructions and operations with unresolved semantics may
decode without executing. Unsupported forms can fault at the executing PC.
A successful decode alone provides no numerical or timing guarantee.

## Prepare a launch

See [cubin ABI coverage](CUBIN_ABI.md) for kernel visibility, argument metadata,
large parameter blocks and auditing the ABI of precompiled libraries.

Use `run [options] image.cubin kernel gx bx [gy by [gz bz]]`. Arguments after
the kernel alternate between grid and block dimensions. Use physical CTA
counts for the grid. Example for one block with 32 threads in x follows.

```bash
args=(--global=0000803f000000400000000000000000
      --param-hex=0000000000000000080000000000000002000000
      tests/m2_smoke.cubin k 1 32)
"$SEMU" run --precise --summary "${args[@]}"
"$SEMU" run --fast --workers=4 --summary "${args[@]}"
"$SEMU" run --mechanism --hazards=trap --issue-trace --summary "${args[@]}"
```

The example passes two 64-bit byte offsets and a 32-bit element count.
The kernel computes `2*x + 1` on two FP32 inputs. The returned `global` field
ends with `000040400000a040`. Even with four workers requested, one CTA needs
only one host worker.

- `--param-hex` takes the packed, little-endian KPARAM payload including padding.
  The simulator inserts it into constant bank zero at 0x210 for SM90 or 0x380 for
  SM100 and SM120. Omit that prefix from the argument.
- `--global=HEX` and `--global-file=PATH` are mutually exclusive. In a flat
  image, pointer arguments are byte offsets into this buffer. Raw addresses
  copied from a GPU process need relocation, including pointers inside tensor
  maps. `--global-out=PATH` writes the full image on successful completion and
  suppresses the hex copy in JSON.
- `--shared-size=N` sets the total addressable shared window per CTA, including
  static storage. `--local-size=N` sets the per-warp local window. Both use
  bytes. Account for the driver-reserved shared area when replaying low-level
  addresses. See [address windows](ASYNC.md).
- `--cluster=X,Y,Z` groups CTAs. Required cubin dimensions take precedence.
  The grid must tile exactly. SM90 and SM100 permit explicit nonportable
  clusters of up to 16 CTAs. SM120 uses a limit of eight.
- Use `--cooperative` for kernels that depend on the grid synchronization
  contract. This keeps the entire grid available to the scheduler.
- `--sm-count=N` controls the simulated SM count. `--workers=N` controls host
  parallelism. They are independent.

### Launch and time registers

Each standalone execution starts a new simulated device with `%gridid = 1`.
A `Context` assigns a 64-bit launch generation across the kernels it executes.
The slot is `c[0][0x30]` on SM90 and `c[0][0x140]` on Blackwell. A complete
user-supplied constant bank retains its own value.

In mechanism mode `%clock64` samples the issue cycle. The
[PTX global timer](https://docs.nvidia.com/cuda/parallel-thread-execution/#special-registers-globaltimer-globaltimer-lo-globaltimer-hi)
samples nanoseconds since the simulated epoch, rounded down according to
`--clock-khz` (default 1,000,000). Precise and fast runs use the local
interpreter's instruction count for both readings. No mode reads the host
wall clock. Performance counters and their snapshots read zero on this
unconfigured device. `PMTRIG` records the warp event separately.

The [offline register test](../tests/ptx_special_registers.py) compiles the
reads with ptxas. Single-thread H100 and GB202 probes with 777 bytes of
dynamic shared memory both reported 777 dynamic bytes, 896 total bytes and
288 as the reserved region's end. On both devices the reservation capacity
was 1024 bytes. The first reserved slot was 0 on H100 and 64 on GB202.
SM100 uses the Blackwell ABI and assumes the same rounding. The size
readout rounds up to 128 bytes. The explicit memory window still limits
accesses to the requested extent.

### CUDA arrays

Bind each texture or surface handle to a view of the same global byte image.
For example, `--array=7,4096,unorm8x4,32,16,1,pitch=128,normalized,linear,clamp`
describes a 32 by 16 RGBA image starting at byte 4096. The kernel must use
handle 7. Repeat the option for distinct handles.

The syntax is `HANDLE,BASE,FORMAT,W,H,D[,options...]`. Numeric fields are
decimal. Formats use `f`, `u`, `s`, `unorm` or `snorm`, the channel width in
bits and an optional channel count such as `x4`. Use `layers=N`, `pitch=N`
and `slice=N` to specify layout. Each `mip=BASE` begins a smaller level,
and following pitch values apply to that level. Sampling options include
`normalized`, `linear`, `mip-linear`, `wrap`, `mirror`, `border` and `clamp`.
See [validation](../include/semu/memory/array.hpp) and the
[nvcc probes](../tests/nvcc_arrays.py) for the supported combinations.

Integer-coordinate [`tex.level`](https://docs.nvidia.com/cuda/parallel-thread-execution/#texture-instructions-tex)
uses a signed integer mip level and texel coordinates. CUDA 13.1 and 13.4
emit `TLD.LL.CL` for this case. Semu clamps the level to the bound mip
range. Floating coordinates use `TEX` and follow the view's normalization
and filtering settings. For [`tld4`](https://docs.nvidia.com/cuda/parallel-thread-execution/#texture-instructions-tld4),
the four taps start at the lower left and progress counterclockwise.
For the PTX offset range −8 through +7, the observed `TLD4.AOFFI` code
packs x and y in separate bytes, using six signed bits each. `TEX` and
`TLD` use consecutive nibbles. `TXD` puts the nibbles above the layer
number in the word immediately following the coordinates.

The [texture cases](../tests/texture_cases.py) check base and explicit
levels, cube faces, array layers and gather channels against NumPy.
The [surface cases](../tests/surface_cases.py) verify load and store
addresses independently and compare byte and pixel reductions with
integer arithmetic. Formatted [`sust.p`](https://docs.nvidia.com/cuda/parallel-thread-execution/#surface-instructions-sust)
takes 32-bit components in RGBA order and ignores extra components.
A component omitted by the source has unspecified hardware contents.
Semu writes zero for it. The probes check all 12 channel formats with
one, two and four source components, using only samples whose channels
are fully specified. Both suites run offline on SM90, SM100 and SM120.
The compiler layouts and CPU checks do not establish device rounding,
out-of-range LOD behavior or cache timing.

For [PTX `txq`](https://docs.nvidia.com/cuda/parallel-thread-execution/#texture-instructions-txq)
and [`suq`](https://docs.nvidia.com/cuda/parallel-thread-execution/#surface-instructions-suq),
`channel-type=N` and `channel-order=N` specify the integer codes used by the
kernel's source language. A read of an omitted channel code faults. The
`linear-memory` option makes a surface report a linear layout. The separate
`linear` option selects texture filtering. Set `layers=1` to distinguish a
one-layer array from an ordinary image, which reports an array size of zero.
A view with a single level reports zero mip levels. Multisampling is absent.

For example, `--array=8,4096,u8,4,4,1,layers=3,channel-type=17,channel-order=33,linear-memory`
exposes the two supplied codes, the layer count 3 and a layout code of 1.
The emulator installs read-only metadata per launch. Texture descriptors
have a synthetic stride of 64 bytes. Surface and independent sampler
descriptors use 32 bytes. Use distinct handles below 2²⁶ to avoid aliases
in 32-bit descriptor offsets. Colliding records are left unmapped.

The [independent sampler cases](../tests/independent_textures.ptx) use
`.target sm_90, texmode_independent` and explicit `.u64` operands. CUDA
13.1 and 13.4 ptxas accept this combination on all three targets. Treat
it as an observed toolchain extension. The low 32 bits of each operand
select one binding. For example, pass image 7 and sampler 9 with
`--array=7,4096,f32x4,4,4,1,normalized --array=9,0,f32,1,1,1,force-unnormalized,linear,clamp`.
Image 7 supplies texels, geometry, sparse residency and the default
coordinate mode. Sampler 9 selects addressing, filtering and border
color. Its `force-unnormalized` flag overrides normalized coordinates.
The sampler needs a valid view for binding, but its texels are unused.

For opaque `.texref`, `.samplerref` and `.surfref` symbols, run
`semu inspect kernel.cubin` and look up the decimal index in the
symbols section. Use it as the handle in `--array`. Recheck the index
after recompiling. Semu uses this index for the 32-bit header slots
relocated in constant bank 0. This is a simulator convention. For an
entry parameter, pack only the ordinary arguments at their original
byte offsets. In [entry_refs](../tests/array_refs.ptx), the argument
buffer contains just the 8-byte destination pointer. The three opaque
parameters have no argument bytes. Use a packed launch buffer when
this leaves gaps in the ordinary argument ordinals.

The [opaque_addresses](../tests/array_refs.ptx) probe also checks
`mov.u64` and [`istypep`](https://docs.nvidia.com/cuda/parallel-thread-execution/#texture-instructions-istypep).
For the tested compiler versions the generated instructions set or test
bit 61 for textures, bit 62 for samplers and bit 63 for surfaces. Preserve
that tag on manually supplied pointers when a kernel tests their type.
The low word still names the binding.

For [independent](../tests/array_refs.ptx) samplers, the loader honors
`EIATTR_SAMPLER_INIT` and `EIATTR_SAMPLER_FORCE_UNNORMALIZED`.
A static initializer takes precedence over an external sampler with
the same handle. Unspecified fields in a partial initializer use the
view defaults of clamp, nearest filtering and no coordinate override.
Bind a completely uninitialized sampler with `--array`. The graphics
mode `clamp_ogl` is unsupported. In [unified mode](../tests/array_refs_unified.ptx)
the texture view supplies its own sampler state.

The loader recognizes the module marker `EIATTR_TEXMODE_INDEPENDENT`.
For texture and sampler queries, ptxas reads descriptor table pointers
from constant bank 0 at 0xf0 and 0xf8 on SM90 or 0x150 and 0x158 on
SM100 and SM120. For samples, the compiler packs the two indices in
adjacent uniform registers. SM120 `TLD` specifies a 32-bit source in
the ISA tables, so it uses only the image index. The offline tests
cover in-bounds integer mip fetches for this case.

[Gradient texture fetches](https://docs.nvidia.com/cuda/parallel-thread-execution/#texture-instructions-tex)
use the same view, mip levels and address modes. For cube maps, use six
layers per cube in +X, −X, +Y, −Y, +Z, −Z order. The sampler estimates
LOD from the longer gradient in base-level texels. It differentiates the
face projection for cube maps. This is an isotropic approximation. Neither
bit-exact filtering nor device runtime timing has been measured.

CUDA 13.1 and 13.4 compile `tex3DGrad`, `texCubemapGrad` and
`texCubemapLayeredGrad` to external `__cuda_syscall_tex_grad_*` calls.
The emulator recognizes unified and independent forms with floating
coordinates, including residency predicates for volumes and cube maps
and coordinate offsets for volumes. Independent calls carry the image
in R4–R5 and sampler in R6–R7. The [offline kernels](../tests/cuda_gradients.cu) and
[generated PTX cases](../tests/texture_cases.py) exercise both
position-independent code using constant bank 4 and direct calls using
`R_CUDA_ABS55_16_34`. The latter also use `R_CUDA_ABS32_LO_32` and
`R_CUDA_ABS32_HI_32` on MOV or UMOV. Text return addresses use offsets
from the start of the kernel. Device data references use the same module
addresses as constant bank 4.

The 3D gradient runtime also has aliases ending in `_s32` or
`_s32_offset`. These consume the same FP32 **bit patterns** as the
`_f32` and `_f32_offset` entries. This observation is specific to
the gradient calls. It does not apply to `tex.level` with integer
coordinates. An offline comparison used the SM90, SM100 and SM120
CUDA ELF images in local Linux drivers 590.48.01 and 615.71.10.
For each image, compare the nonempty `.text` sections of
`__cuda_syscall_tex_grad_[pred_]3d_v4_<result>_<coord>[_offset]` with
only the coordinate suffix changed. Each of the four result types
(`f16`, `f32`, `s32`, `u32`) has four predicate and offset combinations.
All 96 pairs matched byte for byte. No driver was loaded for this check.

The register convention comes from the generated SASS on SM90, SM100
and SM120. R4 holds the low 32 bits of the handle. R8–R11 hold coordinates,
including a leading layer index for layered cube maps. R12–R15 hold dPdx.
The caller stores dPdy at `[R1]` in local memory and optional offsets at
`[R1+16]`. Results start at R5, with residency in R4 for predicate calls.
The implementation returns to the next instruction synchronously. It
records the global samples for race detection and memory traces. Unknown
external symbols retain the unsupported-call diagnostic.

## Choose an execution policy

**Precise** uses the target arithmetic and matrix models. Use it for numerical
comparison. Differences can still arise from unverified forms, reduction order,
undefined inputs or races. A matching CPU oracle and an independent device
measurement are different kinds of evidence.

**Fast** uses masked 32-lane operations with `--fast-backend=simd` by default.
Use `scalar` for a baseline or `llvm` to compile eligible blocks in an LLVM
build. The CLI rejects an unavailable JIT. Remaining instructions execute
through shared handlers. `--fast-fallback=none` is the CLI default. Choose
`exceptional` for additional checks on exceptional values and FP modifiers,
or `modifiers` to request modifier-sensitive handling. The C++ default is
`FastFpFallback::kExceptional`. The `approximate` field records the permission
to use fast arithmetic. Consult `fast_stats` for actual activity.

`--workers=0` selects host concurrency in fast mode and one worker otherwise.
The maximum request is 256. A cluster stays on one worker. Cooperative grids,
the mechanism timeline and order-sensitive observations can require serial
execution. The JSON field `workers` gives the number used. `--summary` omits
final CTA state and allows independent CTAs to reuse memory when tracing is
off. Inspect throughput with realistic grid sizes and include JIT cold-start
costs for short launches.

**Mechanism** uses the precise arithmetic and a deterministic issue and
completion timeline. The CLI enables race reports. The
[mechanism guide](MECHANISM.md) explains which latencies have measured
evidence, how active groups issue and how asynchronous operations retire.

| Option | Effect |
|---|---|
| `--hazards=report` | Record unsafe accesses and retain architectural values |
| `--hazards=trap` | Stop at a modeled hazard |
| `--hazards=stale` | Expose delayed writeback and stale values for modeled paths |
| `--ldg-delay=CTA,WARP,CYCLES` | Add return latency to each LDG of one CTA-local warp. Use zero-based decimal indices and repeat for different warps |
| `--issue-trace` | Record issue and completion details in the mechanism report |
| `--group-schedule=target` | Select the target scheduling policy. Alternatives are `round-robin` and `run-to-yield` |
| `--clock-khz=N` | Set the clock used for time conversion, including NANOSLEEP |

All modes retain a divergent path within a warp so sibling paths can reuse
uniform registers. A split favors fallthrough. A blocking rendezvous, exit,
`YIELD` or `NANOSLEEP` lets another group run. Mechanism mode also offers
`--group-schedule=round-robin` to study interleavings that can overwrite
those shared registers.

The default instruction budget is one million warp instructions. Increase
`--instruction-limit=N` for finite large kernels. If a poll repeats indefinitely,
check barrier initialization, transaction counts and parity before raising the
limit. A hazard trap and a data-race report are independent diagnostics.

## Observe execution

```bash
"$SEMU" run --summary --profile --l2 --race "${args[@]}"
printf 'b mnem STG\nc\ninfo last\ns\nmem g 8 8\nq\n' |
  "$SEMU" debug "${args[@]}"
```

- `--profile` collects and aggregates memory events. Add `--l1tex` for the raw
  event list and `--l2` for L2 transactions. The [schema](../../tools/profiler_schema_v1.0.json)
  distinguishes measured, analytical and unsupported metrics.
- `--race` reports conflicting byte ranges without a modeled happens-before
  edge. The reports depend on the observed schedule and the implemented
  synchronization rules. Passing a run cannot prove that a program is race-free.
- In the debugger, `help` lists breakpoints, watchpoints, register access and
  memory scopes. The example stops before the store, steps it and reads the
  resulting eight bytes. Shared memory requires a CTA selector. Local memory
  also requires a warp selector.
- CLI exit codes are 0 on success, 1 for runtime failures and 2 for invalid
  usage. Check both stderr and the JSON `fault` field when automating replays.

## Integration boundaries

The [API markers](../include/semu/core/api.hpp) identify the backend,
decoded IR, runtime services, event stream and fault contracts. Check
`semu --version` against your headers when integrating. New asynchronous
callbacks belong in extensions to the runtime services contract. Timing
experiments can override `IMechanismTiming` without changing instruction handlers.

The default memory service is local. [IMemoryFabric](../include/semu/memory/fabric.hpp)
allows an embedding application to route global loads, stores, atomics and
fences to other endpoints. A transport, remote coherence and multi-node
scheduling are outside the current implementation.

# Triton PTX/SASS ABI and rescheduling notes

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** high
**Last verified:** 2026-12-13
**Probe:** [`tests/asm_construct/probe_triton_abi.py`](../../tests/asm_construct/probe_triton_abi.py)
**Open items:** see below
**Audit:** `tools/notes_audit.py` · basis: Triton-generated cubins, ELF metadata, SASS inspection and native/replacement execution

## Conclusion

Triton is a strong source for automated SASS port validation. Its ordinary
kernel ABI is generated directly from the Python signature and remains visible
in PTX, ELF KPARAM records and SASS constant-bank loads. It does not use a
cuBLAS/CUTLASS-style monolithic struct-by-value parameter.

Actual sm_120 validation used the `blkw` conda environment:

```text
torch  2.13.0+cu130
triton 3.7.1
target sm_120
```

The default base environment has Triton 3.2 and cannot lower reduction,
matmul or TMA kernels for sm_120. Triton 3.7.1 lowered the ABI probes below.
The [upstream test campaign](triton_test_core_handoff_zh.md) also identified
36 batched MXFP cases that failed before the target cubin was produced.

## Ordinary kernel ABI

For:

```python
@triton.jit
def add_kernel(x, y, out, n, BLOCK: tl.constexpr):
    ...
```

the PTX signature is:

```ptx
.visible .entry add_kernel(
    .param .u64 .ptr .global .align 1 add_kernel_param_0,
    .param .u64 .ptr .global .align 1 add_kernel_param_1,
    .param .u64 .ptr .global .align 1 add_kernel_param_2,
    .param .u32 add_kernel_param_3,
    .param .u64 .ptr .global .align 1 add_kernel_param_4,
    .param .u64 .ptr .global .align 1 add_kernel_param_5
)
.reqntid 128
```

`BLOCK` is constexpr and omitted. Parameters 4 and 5 are Triton's appended
global-scratch and profile-scratch pointers.

ELF KPARAM:

| ordinal | offset | size | meaning |
|---|---:|---:|---|
| 0 | `0x00` | 8 | x pointer |
| 1 | `0x08` | 8 | y pointer |
| 2 | `0x10` | 8 | out pointer |
| 3 | `0x18` | 4 | n, u32 |
| 4 | `0x20` | 8 | global scratch pointer |
| 5 | `0x28` | 8 | profile scratch pointer |

`EIATTR_CBANK_PARAM_SIZE = 0x30`.

The SASS loads the visible pointers and scalar from:

```sass
LDC.64 R2, c[0x0][0x380]
LDC.64 R4, c[0x0][0x388]
LDC.64 R6, c[0x0][0x390]
LDCU   UR6, c[0x0][0x398]
```

The scratch arguments exist in KPARAM even when both scratch sizes are zero,
but unused scratch parameters are not loaded by SASS.

## Scalar ABI

The scalar probe:

```python
def scale_kernel(x, out, n, scale, BLOCK: tl.constexpr)
```

produces:

```text
x pointer      offset 0x00 size 8
out pointer    offset 0x08 size 8
n u32          offset 0x10 size 4
scale f32      offset 0x14 size 4
global scratch offset 0x18 size 8
profile scratch offset 0x20 size 8
param size 0x28
```

SASS loads scalar values into uniform registers:

```sass
LDCU UR4, c[0x0][0x390]
LDCU UR6, c[0x0][0x394]
FMUL R5, R0, UR6
```

## Launch ABI

Triton metadata controls launch:

```text
num_warps
num_ctas
shared
cluster_dims
global_scratch_{size,align}
profile_scratch_{size,align}
tensordesc_meta
launch_pdl
launch_cooperative_grid
```

The ordinary CUDA launch maps:

```text
blockDimX       = 32 * num_warps
blockDimY/Z     = 1
sharedMemBytes  = metadata.shared
```

`num_stages` affects compilation only. It is not a kernel parameter.

Grid identity comes from SASS special registers:

```sass
S2R ..., SR_CTAID.X/Y/Z
S2R ..., SR_TID.X
```

The ids probe uses one visible pointer plus the two scratch pointers, while
changing only launch grid/block. Native/rescheduled output covers all 128
CTA/lane IDs correctly.

## Shared memory

`metadata.shared` is passed as dynamic shared-memory size. The PTX/kernel
declares:

```ptx
.extern .shared .align 16 .b8 global_smem[];
```

No shared-memory pointer is present in KPARAM.

Tested:

- reduction: `shared=16`;
- 32x32x32-block matmul: `shared=8192`;
- TMA descriptor copy: `shared=1032`.

## Fixed SASS ABI region

Before user KPARAM, SASS typically contains:

```sass
LDC R1, c[0x0][0x37c]      // local/stack base
LDCU.64 UR4, c[0x0][0x358] // ptxas-injected default global descriptor
```

Users begin at `c[0x0][0x380]`. Neither field is a Triton argument.

## TMA descriptor ABI

Actual Triton 3.7.1 descriptor-copy specialization:

```text
descriptor_copy_kernel(
    TensorDescriptor<float, rank=2, block=[16,16]>,
    out_pointer
)
```

PTX signature:

```text
param 0: align 64, [128 x i8] tensor descriptor
param 1: u32 shape[0]
param 2: u32 shape[1]
param 3: u64 stride[0]
param 4: u64 stride[1]
param 5: out pointer
param 6: global scratch pointer
param 7: profile scratch pointer
```

ELF KPARAM:

```text
0: offset 0x00 size 0x80
1: offset 0x80 size 0x04
2: offset 0x84 size 0x04
3: offset 0x88 size 0x08
4: offset 0x90 size 0x08
5: offset 0x98 size 0x08
6: offset 0xa0 size 0x08
7: offset 0xa8 size 0x08
CBANK_PARAM_SIZE = 0xb0
```

The 128-byte descriptor is passed by value with `grid_constant`, alignment 64.
Its shape and stride are passed separately because the descriptor is opaque to
the device-side address lowering.

The generated SASS uses the mbarrier/TMA protocol:

```text
SYNCS.EXCH.64
SYNCS.ARRIVE.TRANS64
UTMALDG.2D
SYNCS.PHASECHK.TRANS64.TRYWAIT
SYNCS.CCTL.IV
LDS.64
```

This cubin is accepted by the existing lifter and scheduled by the native
completion protocol: 64 instructions, 38 controls changed. Runtime descriptor
replacement is still open.

## Descriptor decomposition mode

For backends without native `CUtensorMap`, current Triton can decompose a
descriptor into:

```text
base pointer
rank x i64 shape
rank x i64 strides
padding i1
round-f32-to-tf32 i1
```

The CUDA launcher then adds descriptor shape/stride fields according to
`tensordesc_meta`. Automatic ABI reconstruction must use Triton's
`get_kernel_argument_layout`, not the visible Python parameter count.

## Argument specialization

Omitted from KPARAM:

- all `tl.constexpr` values;
- integer arguments specialized as equal to 1;
- `None` when it becomes no runtime pointer.

Divisibility-by-16 annotations remain in KPARAM and affect lowering but do not
remove the argument.

## GSan / profiling

GSan additionally appends:

```text
_gsan_globals_ptr
_gsan_launch_table_ptr
_gsan_launch_index
```

These are instrumentation ABI. An automatic port runner should reject or
explicitly declare them.

## Rescheduling result

| kernel | SASS instr | controls changed | metadata shared |
|---|---:|---:|---:|
| add | 32 | 28 | 0 |
| scale | 32 | 28 | 0 |
| ids | 32 | 23 | 0 |
| reduction | 64 | 48 | 16 |
| 32x32x32-block matmul, K loop | 208 | 151 | 8192 |
| TMA descriptor copy | 64 | 38 | 1032 |

All non-control words are bit-exact.

Runtime:

- reduction native/replacement output is bit-identical and matches FP32
  reference within `3.8e-7`;
- matmul native/replacement output is bit-identical;
- matmul maximum error versus FP32 reference is `0.0067` at the tested values,
  consistent with TF32 input lowering;
- add/scale/ids native/replacement outputs match.

Matmul initially exposed `SGXT` as missing from automatic scheduling. `SGXT`
is already silicon-tested as an integer-pipe instruction and is now included in
the scheduling profile.

## Automation implications

A Triton case can be converted into a launch recipe mechanically from:

```text
compiled.src.signature
compiled.metadata
PTX entry parameters
ELF KPARAM records
```

Required steps:

1. flatten tensors/tuples with `get_kernel_argument_layout`;
2. remove constexpr/equal-to-one values;
3. append global/profile scratch pointers;
4. honor 128-byte/64-byte-aligned TMA descriptor parameters;
5. add descriptor shape/stride fields in the selected ABI mode;
6. use `num_warps*32`, `metadata.shared`, cluster and PDL metadata;
7. reject GSan or unknown instrumentation layouts;
8. stop on unsupported forms before scheduling.

### Replaying upstream pytest cases

The [pytest runner](../../portval/triton_tests.py) lets Triton pack and
launch the original arguments in both phases. The [driver hooks](../../portval/pytest_triton.py)
capture the input cubin at module load and substitute a rescheduled image
in the second process. This preserves the upstream fixtures, descriptor
construction, allocator and reference assertions. A standalone replay
still needs the launch recipe above.

For each passing node, compare the launch counts by kernel name and
original cubin hash. Separately check the loaded bytes against the result of
[`sm120_sass_image`](../../portval/schedule.py) applied to the replacement.
CUDA 13.1 images can contain a Mercury capsule alongside the SASS text.
The load-time flag change selects the patched text. Hashing only the file
on disk misses this distinction. See the [FP64 replay checks](triton_test_core_handoff_zh.md#fp64-dot-reuse).

The CLI supports both standalone inspection and upstream pytest runs.

```bash
python3 tools/port_validate.py inspect add.cubin
python3 tools/port_validate.py preflight matmul.cubin --json
python3 tools/port_validate.py schedule matmul.cubin matmul.rescheduled.cubin
python3 tools/port_validate.py pytest --output /tmp/portval --jobs 8 -- \
  -q "$TRITON_SRC/python/test/unit/language/test_standard.py"
```

`inspect` combines PTX declarations, Triton metadata and ELF KPARAM into a
launch recipe. `preflight` reports all unsupported forms before mutation.
`schedule` runs lift, preflight, protocol reconstruction, reuse planning,
scoreboard allocation and non-control equivalence checks.

## SASS/PTX/IR line-info binding

`ptxas -lineinfo` emits two different mappings:

- `.debug_line`: SASS address -> source file/line;
- `.nv_debug_line_sass`: SASS address -> line in the embedded PTX text.

`nvdisasm -g` consumes the first mapping. It reports the Python file and line,
but no column: Triton emits line-tables-only debug info and the resulting
ptxas DWARF is v2. `nvdisasm -gi` is identical because there is no inline
debug information.

`nvdisasm -gp` consumes `.nv_debug_line_sass` and reports the physical PTX
line in `.nv_debug_ptx_txt`. The embedded PTX preserves physical line numbers
but strips `.loc`, `.file` and the debug sections. Keep Triton's original PTX
sidecar when column-accurate association is required.

The usable chain is:

```text
SASS PC
  -> PTX line              (nvdisasm -gp; .nv_debug_line_sass)
  -> source line:column    (PTX .loc in the original sidecar)
  -> LLVM !DILocation      (same line/column)
  -> TTGIR loc(...)        (same line/column)
```

Representative mappings from the 32x32x32 TF32 matmul:

| SASS | PTX | source loc |
|---|---|---|
| `LDGSTS` at `0x2b0` | line 73, `cp.async...` | `57:20` |
| `LDGDEPBAR` at `0x320` | line 79, `cp.async.commit_group` | `57:20` |
| `DEPBAR.LE` at `0x3f0` | line 129, `cp.async.wait_group 0` | `57:20` |
| `BAR.SYNC` at `0x400` | line 130, `bar.sync 0` | `57:20` |

For the TMA descriptor copy, every `ELECT`, `SYNCS.EXCH`, `SYNCS.ARRIVE`,
`UTMALDG`, `SYNCS.PHASECHK`, `SYNCS.CCTL.IV` and `BAR.SYNC` maps to a distinct
PTX line between 39 and 73, but all of those PTX lines carry the same
`68:22` source location. LLVM attaches `!dbg !14` and TTGIR attaches
`#loc12` to all of the corresponding protocol operations.

Therefore lineinfo provides a useful source-region and PTX-instruction
association, but it is not an exact SASS-to-IR provenance map:

- one source location covers many LLVM instructions and TTGIR ops;
- one PTX line can expand to several SASS instructions;
- ptxas-inserted `BAR.SYNC`, `VOTE`, `ELECT`, loop control and wait-loop
  instructions need not have a one-to-one TTGIR op;
- ptxas can inherit or move a line attribution during optimization and
  scheduling, so even the SASS -> PTX-line assignment is not a semantic proof;
- `ptxas -g` is not a solution: on the same matmul it changed the image from
  208 to 656 SASS instructions, so it cannot provide debug info for the
  optimized `-lineinfo` image.

For fixed-order replay, the scheduler lifts waits from the native cubin before
replacing its control words. The separate async-copy probe uses TTGIR tokens
and LLVM/SASS control flow to check the copy counter. On RTX 5090 the 64-word
TMA descriptor-copy kernel changed 38 control words; native and replacement
both produced the expected tile for eight inputs.

## Open items

- Add decomposed descriptor and im2col descriptor cases.
- Add warp-specialized Blackwell matmul/TMEM kernels.
- Add clusters, PDL and GSan ABI cases.
- Verify current Triton PTX declaration for zero-size scratch parameters across
  versions.

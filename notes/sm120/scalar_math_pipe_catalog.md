# GB202 scalar-math leaf-pipe catalog

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-09-15  
**Probe:** RTX 5090 (GB202, sm_120), 2026-09-15. Probe:  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: explicit `Silicon:` header line

## Conclusion

Silicon: RTX 5090 (GB202, sm_120), 2026-09-15.  Probe:
[`probe_scalar_pipe_catalog.py`](../../tests/asm_construct/probe_scalar_pipe_catalog.py).

## Scope and method

This is an exhaustive **mnemonic-level** scan of every sm_120-encodable
fixed-latency scalar-math instruction in the spec pipe families
`int_pipe`, `fmalighter_pipe`, `fp16_pipe`, and `fma64lite_pipe`.  It covers
65 mnemonics: 36 + 15 + 9 + 5 respectively.

Each kernel contains only six MOV32I initializers, 128 independent instances
of one target operation, and EXIT.  Four launches were profiled with:

```text
smsp__inst_executed_pipe_aluheavy.sum
smsp__inst_executed_pipe_fmaheavy_subpipe_alulite.sum
smsp__inst_executed_pipe_fmaheavy_subpipe_fmaheavy.sum
smsp__inst_executed_pipe_fmalite.sum
smsp__inst_executed_pipe_fma_type_fp16.sum
smsp__inst_executed_pipe_fp64.sum
```

All four launches of every mnemonic produced the same counters.  The six
initial MOV32I instructions always contribute six ALU-Lite operations.  Every
target stream contributes exactly 128 operations to the pipe(s) shown below
with the catalog schedule (stall 1, yield 1). FSEL's leaf counts change when
the independent stream runs at one instruction per clock, as measured below.

The scope deliberately excludes tensor instructions (`HMMA`, `IMMA`,
`DMMA`, `MXQMMA`, `OMMA`, `QMMA`, `MOVM`) and non-arithmetic fixed-pipe
helpers (`CS2R`, `IDE`, `LEPC`, `RPCMOV`, `VOTE`).  MIO, CBU, UDP and TTU
instructions are separate topology domains, not scalar-math pipe candidates.
Names present only in the inherited pipe sets but having zero sm_120 variants
are also excluded; they are not executable GB202 instructions.

## Measured catalog

### ALU Heavy

| Spec family | Mnemonics |
|---|---|
| `int_pipe` | `BMSK`, `F2FP`, `F2IP`, `I2FP`, `I2I`, `I2IP`, `IABS`, `IADD3`, `ISCADD`, `ISCADD32I`, `LEA`, `LOP`, `LOP3`, `LOP32I`, `P2R`, `PLOP3`, `PRMT`, `PSETP`, `R2P`, `SGXT`, `SHF`, `SHL`, `SHR` |
| `fp16_pipe` in the static spec | `HMNMX2`, `HSET2`, `HSETP2` |

The packed conversion instructions (`F2FP/F2IP/I2FP/I2I/I2IP`) are therefore
ALU-Heavy operations, not FMA or MIO conversions.  The packed-half
compare/minmax instructions are another important exception to a literal
reading of the static `fp16_pipe` family: they execute on ALU Heavy and do not
increment the FP16/FMA counters.

### ALU Lite (the ALU subpipe of physical Shared FMA Heavy)

| Spec family | Mnemonics |
|---|---|
| `int_pipe` | `FMNMX`, `FSEL`, `FSET`, `FSETP`, `IADD`, `IADD32I`, `IMNMX`, `ISETP`, `MOV`, `MOV32I`, `MOV64IUR`, `SEL`, `VIMNMX` |
| `fmalighter_pipe` in the static spec | `VIADD` |

This group is broader than move/select: it includes legacy two-input integer
add, integer/float minmax, scalar compare/set, and the video-add instruction.
Conversely, modern three-input `IADD3`, packed conversions, shifts, LOP/LOP3,
and predicate-file transfers remain ALU Heavy.

### Independent ALU throughput on RTX 5090

The 26 ALU-Heavy and 14 ALU-Lite mnemonics above were each timed in one
representative form on one full warp. Each instruction uses at most one GPR
source per bank. Where the catalog form has a third GPR source, RZ takes
its place. GPR destinations rotate. The schedule is stall 1, yield 0, with
no reuse. A CS2R window measures the last of 16 iterations of a 64- or
128-instruction block. The slope is the difference of the two median
windows divided by 64, with 12 recorded launches per length.
[Probe](../../tests/asm_construct/probe_scalar_alu_throughput.py) ·
[Warp timing histograms](data/scalar_alu_throughput_5090.json.gz)

| Independent stream | Clocks per warp instruction |
|---|---:|
| Every tested ALU-Heavy form, including HMNMX2, HSET2 and HSETP2 | 2.00 |
| Every tested ALU-Lite form, including register IADD, MOV and SEL | 1.00 |
| Single-GPR-source IADD3 control | 2.00 |
| IADD3 alternating with LOP3 | 2.00 |
| IADD3 alternating with MOV, IADD, ISETP or NOP | 1.00 |
| SHF alternating with MOV, or LOP3 alternating with IADD32I | 1.00 |

For example, 64/128 copies of IADD3 took 132/260 clocks. MOV and the
alternating IADD3/MOV stream both took 69/133. Thus a Lite instruction
can issue in the intervening Heavy slot. Register IADD/MOV/SEL also
sustain the same homogeneous rate as the other Lite forms despite their
different [two-producer admission curves](fixed_admission_depth.md).
These independent-stream slopes and the [dependent GPR recurrence
thresholds](scalar_gpr_raw_recheck_zh.md) measure different quantities.

### FSEL register form on RTX 5090

On 2026-12-01, one full warp on GB202 (driver 615.71.10) ran a chain of
11 consecutive register selects under a settled P0. Each destination was
initialized to a distinct poison. The seed had to traverse all 11 selects.
Both selected source slots, plain and negated operands, two register/PC
layouts, and both yield settings gave the same boundary. At stalls 1–3
all 576 retained launches failed. At stalls 4–8 all 960 passed, with every
lane checked. The dependent clock slope at stall 4 was 4.000 clocks/FSEL.
The independent stream rotated eight destinations and used opposite-bank
sources at stall 1, yield 0. Increasing the loop body from 64 to 128
instructions over 32 iterations increased its median clock count from
3,047 to 5,101, or 1.003 clocks/FSEL, identical to the NOP control.

For each NCU setting the native shell ran twice. The zero-FSEL shell
contributed eight ALU Lite and one FMA Heavy instruction. After subtracting
that baseline the leaf counts were:

| FSEL stream | ALU Lite | ALU Heavy | FMA Heavy | FMA Lite |
|---|---:|---:|---:|---:|
| 128 independent, stall 1, yield 0 | 64 | 64 | 0 | 0 |
| 256 independent, stall 1, yield 0 | 128 | 128 | 0 | 0 |
| 128 independent, stall 1, yield 1 | 128 | 0 | 0 | 0 |
| 128 independent, stall 2, either yield | 128 | 0 | 0 | 0 |
| 128 dependent, stall 4 or 5, yield 0 | 128 | 0 | 0 | 0 |

P0 and PT gave identical counts for the 128-instruction independent streams.
The ALU Lite counter is named `fmaheavy_subpipe_alulite`; the separate
`fmaheavy_subpipe_fmaheavy` counter stayed at baseline throughout.
Aggregate counters determine counts per leaf, without identifying which
individual instructions ran on each leaf.

In a separate 256-pair recurrence, the consumer increments the selected
word and the reverse edge carries stall 8. FSEL → IADD, IMAD.LO and FFMA
all needed producer stall 4. FSEL → IADD3 needed 4 when FSEL selected Ra
and 5 when it selected Rb. The consumer always read Ra. All independent
controls passed.
[Probe](../../tests/asm_construct/probe_fsel_raw_rate.py) ·
[Timing and result histograms](data/fsel_raw_rate_5090.json.gz) ·
[NCU leaf counts](data/fsel_leaf_5090.csv)

### FSEL, SEL and LOP3.LUT on RTX 5090

On 2026-12-01, a single full warp on GB202 (driver 615.71.10) sustained
one independent FSEL or SEL per clock and one LOP3.LUT per two clocks.
Timing used the difference between 64- and 128-instruction hot windows
after 15 loop warm-ups. The select predicate was settled. At stall 1,
yield 0, with at most one GPR read from each RF bank, the measured
clocks per instruction were:

| Repeating group | Clocks per instruction |
|---|---:|
| FSEL + SEL | 1.00 |
| FSEL + LOP3 or SEL + LOP3 | 1.00 |
| Three selects followed by one LOP3 | 1.00 |
| Three LOP3 followed by one select | 1.50 |

Each alternating pair had the same rate with the order reversed. A LOP3
with three distinct GPRs (R24, R27, R28) changed the 1:1 select mix to
1.50 clocks/instruction without reuse, for XOR LUT 0x96 and bitwise-select
LUT 0xCA. Reusing the three constant sources restored 1.00 for the tested
XOR form. Independent three-GPR LOP3 alone took 2.00 with and without reuse.

After subtracting the NOP control, 128 independent FSEL or SEL each gave
64 ALU Heavy and 64 ALU Lite counts. Pure LOP3 gave 128 Heavy and zero Lite.
With a select first, the alternating select/LOP3 streams gave 64 Heavy and
64 Lite; with LOP3 first they gave 65 Heavy and 63 Lite. Both FMA leaf
counts stayed at baseline. These are aggregate counts over each finite stream.
[NCU counters](data/select_lop3_leaf_5090.csv)

A second probe assigned one instruction family to each of two warps.
Warp 0 and warp 4 on the same SMSP ran at stall 1, yield 1, opposite-bank
sources, and RZ in the third LOP3 slot. Wall time was the interval from the
earliest start to the latest end. With 32 loops, dividing the 64-to-128
body-length difference by the 4,096 extra instructions across both warps
gave 1.002 clocks/instruction for every pairing containing a select,
including two select warps, and 1.962 for two LOP3 warps. Moving the second
LOP3 warp to warp 1 on a different SMSP gave 0.968. In every sample the
measured intervals overlapped for at least 99% of the shorter window.
[Two-warp probe](../../tests/asm_construct/probe_select_lop3_warps.py) ·
[Per-warp timing](data/select_lop3_warps_5090.json.gz)

For the directed RAW test, five straight-line producer/consumer pairs used
distinct pre-poisoned destinations. Only the forward gap varied. The return
edge stayed at stall 8. The table gives the first producer stall that passed
for all tested larger settings. The select source carried the data under a
settled predicate. LOP3 used three-input XOR, with either RZ or a third
nonzero GPR. Two register/PC layouts and both yield settings agreed.

| Producer ↓ / consumer → | FSEL | SEL | LOP3.LUT |
|---|---:|---:|---:|
| FSEL (plain) | 4 | 4 | 4 for matching source slots, otherwise 5 |
| SEL | 4 | 4 | 4 for matching source slots, otherwise 5 |
| LOP3.LUT | 5 | 5 | 4 |

The short select → LOP3 cases are select Ra → LOP3 Ra and select Rb →
LOP3 Rb. Each consumer reads the producer's **destination** in the listed
slot. Reading it in LOP3 Rc needs 5 in both cases. Negating the selected
FSEL input raised both matching cases to 5: at stall 4 all 4,096 lane
readbacks differed from the expected word by the sign bit alone. This is
consistent with early visibility of the unmodified selected source. It
leaves the physical location of the forwarding mux unresolved.
[Probe](../../tests/asm_construct/probe_select_lop3.py) ·
[RAW and single-warp timing histograms](data/select_lop3_5090.json.gz)

#### Stability of the four-cycle FSEL → LOP3 case

On GB202 a four-cycle producer stall can fail even when FSEL copies its
selected source unchanged and LOP3 consumes the destination in the matching
slot. Warp 0 ran five adjacent pairs with a fixed return stall of 8. Each
lane stored all five consumer results. A launch passes only if all 160
words agree with the reference. The table pools A→A and B→B, two PC/register
layouts, both victim yield settings, and the tested background streams.

| Background placement | Plain FSEL at stall 4, passing launches | Negated FSEL at stall 4, passing launches |
|---|---:|---:|
| Solo | 96/96 | 0/96 |
| Warp 1, other SMSP | 480/480 | 0/480 |
| Warp 4, same SMSP | 478/480 | 292/480 |
| Warps 4, 8, 12, same SMSP | 479/480 | 356/480 |

All three plain-FSEL failures had a register-writing LOP3 background. The
backgrounds also included FSEL and a NOP control. Each background warp
recorded start/end clocks and internal checkpoints every 16 instructions
through instruction 128. Both failures with a single same-SMSP background
had the entire victim window inside the background window, with two
consecutive background checkpoints inside the victim window. Even in this
overlap-filtered subset, the single-warp yield-1 LOP3 background gave only
75/77 correct launches for the plain matched-slot case. The clocks do not
resolve the issue times of the individual FSEL and LOP3. At stall 5 all
4,608 launches passed across all placements, including negation and the
A→B mismatch control.

In a separate single-warp test, the producer and one independent filler
each carried stall 2, yield 0, for a nominal forward gap of 4. With NOP as
the filler the plain matched-slot case passed 48/48 launches. With FSEL as
the filler it passed 24/48, despite the same 68-clock median five-pair
window. Thus the identity select's favorable outcome depends on instruction
traffic as well as the encoded gap. The affected hardware stage remains open.
[Probe](../../tests/asm_construct/probe_fsel_lop3_background.py) ·
[Background timing and correctness masks](data/fsel_lop3_background_5090.json.gz) ·
[Same-warp filler controls](data/fsel_lop3_interposed_5090.json.gz)

### FMA Heavy subpipe of physical Shared FMA Heavy

| Mnemonics | Target-counter result |
|---|---:|
| `FSWZADD`, `IDP.2A`, `IDP.4A`, `IMAD`, `IMUL`, `IMUL32I` | +128 FMA Heavy |

Previously tested `IMAD.LO`, `IMAD.HI`, and `IMAD.WIDE` all select this same
leaf.  HI/WIDE have twice the internal issue occupancy of LO, but do not select
a different execution pipe.

### FMA Lite

| Mnemonics | Target-counter result |
|---|---:|
| `FADD`, `FADD32I`, `FFMA`, `FFMA32I`, `FHADD`, `FHFMA`, `FMUL`, `FMUL32I` | +128 FMA Lite |

`FHADD/FHFMA` are scalar FP16/BF16-result operations on FMA Lite; they are not
the packed-two-lane FP16 pipe described next.

### Coupled packed-FP16 execution on both FMA leaves

| Mnemonics | FMA Heavy | FMA Lite | FP16 type |
|---|---:|---:|---:|
| `HADD2`, `HADD2_32I`, `HFMA2`, `HFMA2_32I`, `HMUL2`, `HMUL2_32I` | +128 | +128 | +128 |

One packed instruction is counted once on **each** FMA leaf, plus once by the
FP16 type classifier.  The best behavioral interpretation is that its two
packed lanes engage the Heavy and Lite arithmetic subpipes together, rather
than the three counters naming three serial stages.

Two modifier controls matter:

| Mode | FMA Heavy | FMA Lite | FP16 type | Interpretation |
|---|---:|---:|---:|---|
| `HADD2.F32` | +128 | 0 | +128 | single-half widening/add path uses only the Heavy leaf |
| `HFMA2.MMA` | +128 | +128 | +128 | on sm_120, same coupled leaves as plain packed HFMA2 |

Thus the inherited sm_90 distinction that assigns `HFMA2.MMA` to
`fma64lite_pipe` does not describe GB202 execution.  The sm_120 alternate
class shares the ordinary packed-FP16 execution counters.  `HADD2.F32`, on
the other hand, is a genuine same-mnemonic mode that changes leaf occupancy.

### FP64 pipe

| Mnemonics | Target-counter result |
|---|---:|
| `CLMAD`, `DADD`, `DFMA`, `DMUL`, `DSETP` | +128 FP64 |

`CLMAD` therefore shares the exposed FP64 execution domain despite performing
carry-less integer multiplication.  No sm_120 variant exists for the inherited
`fma64heavy_pipe` names `DMNMX` or `DSET`.

## Maximum scalar source widths by measured leaf

The columns are the maxima of the per-encoding `ISRC_A_SIZE`,
`ISRC_B_SIZE` and `ISRC_C_SIZE` predicates in sm120.json, in bits per
thread. Use the scalar families in this catalog, include alternate
classes and packed FP16 on the measured FMA leaves, and count the wide
integer register forms below on both ALU leaves. The dash means no
encoding in that group declares that predicate. Each maximum is taken
independently across the instructions belonging to a leaf.

| Leaf | A | B | C | Register forms attaining the maxima |
|---|---:|---:|---:|---|
| ALU Heavy | 64 | 64 | 32 | IADD.64 or SEL.64 for A/B, IADD3 or LOP3.LUT for C |
| ALU Lite | 64 | 64 | — | IADD.64 or SEL.64 for A/B |
| FMA Heavy | 32 | 32 | 64 | IMAD.HI and IMAD.WIDE use two 32-bit multiplicands and a 64-bit addend |
| FMA Lite | 32 | 32 | 32 | Register FFMA reaches all three in the same encoding |

Repeating the scan using only `ILABEL_Ra_SIZE`, `ILABEL_Rb_SIZE` and
`ILABEL_Rc_SIZE` gives the same four rows for ordinary vector GPR sources.
ALU Lite has no declared Rc source in this catalog. Counting 32-bit GPR
words per lane across A/B/C in a *single* encoding gives maxima of 4 for
ALU Heavy, 4 for ALU Lite, 4 for FMA Heavy and 3 for FMA Lite. The wide
ALU forms use two register pairs with no Rc; the 32-bit ALU Heavy forms
that use Rc do not also read two register pairs.

The 5090 register-pair check used one full warp, four MOV32I initializers
(R20–R23), an ISETP setting P0, and 128 copies of one instruction. Data
destinations rotated over eight even-aligned pairs from R32. The NOP
control gave 0 ALU Heavy and 5 ALU Lite. The register-pair forms of
IADD.64, IMNMX.U64, ISETP.LT.U64, SEL.64, and MOV.64 each added **128
ALU Heavy and 128 ALU Lite**, with zero counts on either FMA leaf. This
held for all three tested schedules (stall 1; yield/batch_t of 0/0, 0/3,
or 1/0). The same shell with 32-bit SEL at 0/0 added 63 Heavy and 65
Lite. MOV.64 supplies only B. The counter attribution does not resolve
how the high and low words are routed between the two ALU leaves, or
how many cycles their input buses use. [Raw per-launch leaf sums](data/scalar_wide_alu_leaf_5090.csv)

### H100 and B200 comparison

Both parts expose one observable scalar ALU service. The H100 metric catalog
has a single ALU counter; on B200 the two opcode groups share the same
throughput and saturating either group immediately limits the other.
[H100 pipeline map](../sm90/arch/h100_fixed_pipeline.md#cross-arch-comparison-per-smsp-clean-solo-rates)
· [B200 ALU saturation](../sm100/arch/b200_fixed_admission_depth.md#b200-has-one-unified-alu-backend)

Each cell below lists A/B/C in bits per lane. The first two value columns
maximize `ISRC_{A,B,C}_SIZE` over encodings. The other two maximize the
ordinary register labels `ILABEL_{Ra,Rb,Rc}_SIZE` to isolate vector GPR
reads. The scope matches the scalar arithmetic comparison above; FP64,
tensor and special-register/control helpers such as CS2R and RPCMOV are
outside the table.

| Execution group | sm_90 ISRC | sm_90 GPR | sm_100 ISRC | sm_100 GPR |
|---|---|---|---|---|
| Unified ALU | 32/64/64 | 32/32/32 | 32/32/32 | 32/32/32 |
| FMA Heavy, including IMAD | 32/64/64 | 32/32/64 | 32/32/64 | 32/32/64 |
| Scalar FMA Lite, including FFMA | 32/64/64 | 32/32/32 | 32/32/32 | 32/32/32 |
| Packed FP32x2 | — | — | 64/64/64 | 64/64/64 |

Hopper's SHF and FFMA have separate `RCxR` and `RRCx` forms.
The CX source maps to a 64-bit uniform-register pair and an offset in
either B or C. This accounts for the wider ISRC values even in FP32 FFMA.
IMAD.WIDE is different: its register addend itself spans two GPRs on both
parts. Ordinary packed HFMA2 reads a single 32-bit GPR per source on both.
[Hopper FFMA B-slot CX](../../sm_90_instructions.txt#L42848)
· [Hopper FFMA C-slot CX](../../sm_90_instructions.txt#L43121)

B200 FFMA2 permits F32x2 independently on all three register inputs, so
one instruction can attain 64/64/64. FADD2 uses A/C and FMUL2 uses A/B.
B200 timing establishes coupled packed service but leaves hardware event
attribution to the individual Heavy/Lite leaves open.
[B200 packed execution measurements](../sm100/arch/b200_fixed_admission_depth.md#ffma2-and-hfma2-are-one-effective-packed-state)
· [FFMA2 register encoding](../../sm100_instructions.txt#L39840)

## Static spec family versus measured leaf

The latency/spec pipe family is useful for dependency tables, but it is not
always the physical leaf selected on GB202:

| Static family anomaly | Measured leaf |
|---|---|
| `VIADD` in `fmalighter_pipe` | ALU Lite |
| `HMNMX2/HSET2/HSETP2` in `fp16_pipe` | ALU Heavy |
| packed `HADD2/HFMA2/HMUL2` (including `HFMA2.MMA`) in `fp16_pipe` | FMA Heavy + FMA Lite together |
| `HADD2.F32` widening mode | FMA Heavy only (+ FP16 type) |
| `CLMAD` in `fma64lite_pipe` | exposed FP64 pipe |

No target mnemonic in the minimal four-replay scan showed variable
Heavy/Lite routing.  An earlier apparent PRMT/BMSK split came from pairing NCU
launch IDs incorrectly in a harness that performs one warm-up plus one measured
launch and contains hundreds of framework ALU operations.  The minimal named
kernels resolve PRMT and BMSK unambiguously as ALU Heavy.

This catalog is exhaustive by mnemonic, not by every modifier/operand-form
variant.  The tested modes cover each distinct opcode family plus already
known mode-sensitive cases (IMAD low/high/wide, IDP 2A/4A, HADD2.F32, and
HFMA2.MMA).  A future
variant-level scan would be relevant only where modifiers plausibly change
the arithmetic width or result format; ordinary register/immediate/constant
operand forms are expected to retain the mnemonic's leaf.


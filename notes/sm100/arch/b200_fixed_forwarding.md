# B200 fixed-pipeline result forwarding

<!-- notes-status -->
**Status:** active  
**Evidence:** sm100-silicon  
**Tier confidence:** high  
**Last verified:** 2026-12-01 (directed scalar Ra recurrences)
**Probe:** Modal B200 (sm_100a), 2026-09-21. Cubins are assembled directly by  
**Open items:** changed-input checks for the previously reported isolated ALU and FP32x2 fast edges
**Audit:** `tools/notes_audit.py` · basis: explicit `Silicon:` header line

## Conclusion

Silicon: Modal B200 (sm_100a), 2026-09-21. Cubins are assembled directly by
the repository assembler. Primary probes are the shared
`tests/asm_construct/probe_*_latency.py` suite plus:

- `probe_sm100_fp32x2_latency.py` for FADD2/FMUL2/FFMA2;
- `probe_sm100_latency_phase.py` for raw values at phase-sensitive gaps;
- `probe_fixed_issue_to_use.py` for sustained dependent recurrences;
- `probe_fmalite_early_burst.py` for finite early-consumer capacity;
- `probe_ffma_iadd_raw.py` for the arithmetic FMA-Lite -> ALU-Lite path.

The producer destination is first poisoned, then the producer is issued and a
consumer reads it after a controlled issue gap. `fine` uses stall-1 NOPs;
`coarse` uses fewer large-stall NOPs. The permanent poison-to-fresh boundary is
reported. A `fine/coarse` pair therefore describes earliest observed and
conservative phase placement; it is not an instruction control-code stall
value by itself.

## Directed arithmetic RAW matrix on B200

Silicon: Modal NVIDIA B200, driver 620.70.06, 2026-12-01. Each cell gives
the first encoded producer stall for which every tested recurrence produced
the expected word through gap 8. The producer result feeds the consumer's
Ra. The consumer carries stall 8 on the reverse edge. Each instruction adds
one to the underlying bit pattern, so 256 dependent pairs must add 512.
The same-parity independent-source control must return the seed plus one.

| Producer ↓ / consumer → | IADD | IADD3 | FADD | FFMA | IMAD.LO | HADD2 |
|---|---:|---:|---:|---:|---:|---:|
| IADD | 4 | 4 | 5 | 5 | 5 | 5 |
| IADD3 | 4 | 4 | 5 | 5 | 5 | 5 |
| FADD | 5 | 5 | 4 | 4 | 4 | 4 |
| FFMA | 5 | 5 | 4 | 4 | 4 | 4 |
| IMAD.LO | 5 | 5 | 4 | 4 | 4 | 4 |
| HADD2 | 5 | 5 | 4 | 4 | 4 | 4 |

The two leftmost labels encode the same register-form IADD3 on B200.
Collapsing that duplicate leaves 25 distinct instruction pairs. Those 25
cells match GB202 when compared using its IADD3 row and column. All ten
differences in the full six-label comparison involve the distinct GB202
two-input IADD encoding. Moving between integer addition and the four other
tested operations costs one extra encoded gap in either direction on B200.
The experiment measures the consumer's correctness threshold. It leaves
the physical result queues and the location of the extra stage unresolved.

![Directed RAW gap comparison on B200 and RTX 5090](b200_scalar_raw_matrix.svg)

The yield=1 sweep covered gaps 1–8, four PC offsets, two seed values and
four retained launches per offset for each of the two lane masks (one
active lane and a full warp with individual lane readback). Every
below-threshold dependent launch failed and every launch at or above the
threshold passed. Switching the producer to yield=0 reproduced that split
at gaps 3–5 for the two retested offsets. All 10,944 independent controls
passed. The archive contains 5,472 configurations and 21,888 retained
launches, including per-configuration result and clock histograms. The
native cubin shell passed two changing register-signature checks and the
gap-8 IADD recurrence before the sweep. The separate changed-input isolated
and FP32x2 suite was outside this run.
[Probe](../../../tests/asm_construct/probe_b200_raw_recheck.py) ·
[B200 histograms](../data/b200_scalar_raw_matrix.json.gz) ·
[GB202 recurrence protocol and data](../../sm120/scalar_gpr_raw_recheck_zh.md)

## High-level result

The forwarding results are consistent with three established subcore-local
fixed-pipeline domains and a packed Heavy+Lite mode. Dedicated cross-subcore
probes now favor four local FP64 slices, although physical placement is not
proved:

```text
per subcore:  ALU  |  FMA Heavy  |  FMA Lite
                           \         /
                            PACKED_LOCK (HFMA2 and FP32x2)

likely:       4 x 0.5 inst/cycle FP64 slices, one per subcore
alternative: a sufficiently buffered/multiported central implementation
                               |
                  result return/bypass ingress
```

The latency probes contain only one producing warp and establish result-path
visibility, not replication of the execution array. The additional
cross-subcore probes below provide the locality evidence; the uniform FP64
boundary by itself only locates result return into the subcore-facing bypass
network.

Backend identity alone is also insufficient to predict every forwarding
boundary. B200 has opcode-specific fast and late result stages. Many results
reach FMA Heavy/Lite, FP16, or ALU Heavy in two cycles, while ALU Lite is often
one crossbar hop later. At deliberately unsafe gaps, a late-result producer
can expose its **source A**, not merely the old destination value.

## Common backend matrix

The following table describes the common representatives; exceptions are in
the next sections.

| producer -> consumer | fine | coarse |
|---|---:|---:|
| ALU -> ALU Heavy/Lite | 2 | 2 |
| fast ALU-result opcode -> FMA Heavy/Lite/FP16 | 2 | 2 |
| late ALU-result opcode -> FMA Heavy/Lite/FP16 | 3 | 4 |
| scalar FMA Lite -> FMA Heavy/Lite/FP16 | 2 | 2 |
| scalar FMA Lite -> ALU Lite identity observer | 3 | 4 |
| scalar FMA Lite -> ALU Heavy | 3 | 4 |
| FMA Heavy -> FMA Heavy/Lite/FP16 | 2 | 2 |
| FMA Heavy -> ALU Lite | 3 | 4 |
| FMA Heavy -> ALU Heavy | opcode-dependent 2 or 3/4 | |
| ordinary packed FP16 -> FMA Heavy/Lite/FP16/ALU Heavy | 2 | 2 |
| ordinary packed FP16 -> ALU Lite | 3 | 4 |

The scalar FMA-to-ALU rows use identity-preserving observers to expose result
visibility.  A real FFMA -> arithmetic IADD dependency is separately measured
below at a direct five-cycle issue gap.

Thus B200 differs sharply from H100. On H100, ordinary HFMA2 has a two-cycle
same-FP16 bypass but takes 3/4 to either FMA leaf. On B200, ordinary packed
FP16, FMA Heavy, and FMA Lite all exchange results at two cycles. This fits a
much tighter Heavy+Lite `PACKED_LOCK` arrangement.

## Opcode-specific ALU result paths

Every tested ALU producer reaches ALU Heavy and ALU Lite consumers at two
cycles. The distinction appears when the consumer is FMA Heavy/Lite or FP16.

Two-cycle fast-result group:

- nominal ALU Lite: FMNMX, FSEL, FSET, IMNMX, SEL;
- nominal ALU Heavy: IADD3, LOP, LOP3, PRMT, SHL, SGXT, HMNMX2, HSET2.

Late group, permanently fresh at fine 3/coarse 4:

- IADD/IADD32I, MOV;
- ISCADD/ISCADD32I, LEA, LOP32I, SHF, SHR, IABS, BMSK;
- F2FP, F2IP, I2FP, I2I, I2IP, P2R.

Several late arithmetic/conversion instructions expose source A at the middle
gap rather than keeping the poisoned destination. Others remain cleanly stale
until fresh. Both classes have the same permanent 3/4 boundary.

This opcode split is stronger than the static ALU-Heavy/ALU-Lite labels. It
likely reflects which internal result stage or bypass mux an opcode selects.

## FMA Heavy and Lite

Scalar FADD/FFMA/FMUL results reach FMA Heavy, FMA Lite, and FP16 at two
cycles, but both ALU consumers at fine 3/coarse 4.  Earlier identity-valued
probes could not distinguish source A from the completed arithmetic result at
ALU Heavy gap 2; non-identity FADD/FFMA/FMUL probes all refute the old
two-cycle classification.  Scalar FHADD/FHFMA variants likewise use the late
ALU-Heavy path: gap 2 exposes Ra and permanent fresh begins at 3/4.

The two-cycle number above is an **isolated identity-consumer observation
boundary**, not a general arithmetic-consumer acceptance boundary.  The
consumer used to preserve result bits is `FADD Rd, result, RZ`; its zero-add
path can observe the early bypass.  A separate long-chain probe
(`probe_fixed_issue_to_use.py`) alternates destinations and also tests the
stricter `Rd == Ra` form.  On B200 all three scalar Lite operations have the
same recurrence boundary:

| chain | gap 2 | gap 3 | gap 4 |
|---|---:|---:|---:|
| FADD | wrong | wrong | correct |
| FMUL | wrong | wrong | correct |
| FFMA | wrong | wrong | correct |

The result is unchanged by control-code `yield=0` versus `yield=1`.  With 128
operations unrolled per loop, the measured intervals are 3.301 clocks/op at
gap 3 and 4.301 clocks/op at gap 4; the common 0.301 is loop-control overhead.
Thus scalar FMA Lite has **four-cycle end-to-end RAW recurrence latency** while
retaining one-instruction-per-cycle throughput for independent operations.

The producer side was checked against a possible identity-operation artifact:
the isolated probes were changed from `1+0`, `1*1`, and `1*1+0` to operations
whose result differs from every source.  The zero-add observer still sees the
isolated result at gap 2.  This establishes an early result/bypass path, but
not queueing of an ordinary dependent FMA.

`probe_fmalite_early_burst.py` tests that distinction directly.  It emits a
finite linear chain using a fresh register for every destination, eliminating
WAW, WAR, destination reuse, and cross-burst state:

```text
R41 = f(R40)
R42 = f(R41)
...
R56 = f(R55)
```

At gap 2 or 3, a chain of only two operations is already wrong for FADD,
FMUL, and FFMA.  Chains through 16 operations do not accumulate partial
progress: every later destination contains exactly one operation applied to
its preinitialized poison value.  Thus early consumers read stale RF state
rather than waiting for their producer.  At gap 4 every tested length from 2
through 16 is bit-exact.  FADD gives the same result with `yield=0` and
`yield=1`.

The strongest current model is consequently **no architecturally visible
FMA-Lite admission/holding capacity for an early arithmetic RAW request**.
The gap-2 zero-add observation is a bypass special case, not a one-entry
queue.  This strengthens, rather than weakens, the earlier inference that the
one-instruction-per-cycle Lite backend needs almost no admission storage.

### FFMA -> IADD arithmetic path

The two-input register `IADD Rd, PT, Ra, Rb` spelling used here assembles
on sm_100a to the same 128-bit instruction as `IADD3 Rd, Ra, Rb, RZ`.
For Rd=R40, Ra=R50, Rb=R60 and stall 8/yield 1, the low/high words are
`0000003c32287210` and `000fd00007ffe0ff` for both spellings.
`cuobjdump` disassembles this as `IADD3 R40, PT, PT, R50, R60, RZ`.
Consequently the five-gap observation below also applies to that register
form of IADD3. The corresponding sm_120 spellings have distinct encodings.

The identity-preserving MOV observer in the common matrix is not the latency
of an ordinary ALU-Lite arithmetic consumer.  `probe_ffma_iadd_raw.py` uses a
non-identity producer and consumer with separate registers:

```text
FFMA Rp = 0.5 * 0.5 + 0.75  // 1.0; differs from every source
IADD Rc = Rp + 1             // expected 0x3f800001
```

Sixteen PC placements in each of three fresh contexts give the following
deterministic progression for both `yield=0` and `yield=1`:

| FFMA -> IADD issue gap | IADD input | IADD result |
|---:|---|---:|
| 1--3 | poisoned old destination `2.0` | `0x40000001` |
| 4 | FFMA source A `0.5` | `0x3f000001` |
| 5--6 | completed FFMA result `1.0` | `0x3f800001` |

Thus the ordinary **FFMA -> IADD RAW latency is five cycles**: one cycle
longer than the four-cycle FMA-Lite recurrence.  Gap 4's source-A exposure is
also direct evidence that the ALU-Lite arithmetic operand-capture path reaches
the producer token before the completed FMA result replaces it.  The extra
cycle is consistent with a cross-pipeline forwarding hop, although the probe
does not distinguish a physical crossbar register from later ALU operand
capture.

FMA-Heavy FSWZADD reaches ALU Heavy at two cycles. IDP.2A/4A, IMAD, IMUL, and
IMUL32I instead expose Ra at gap 2 and become permanently fresh at fine
3/coarse 4. All tested Heavy results reach FMA Heavy, FMA Lite, and FP16 at
two cycles, and ALU Lite at 3/4.

The Heavy/Lite reciprocal two-cycle paths support distinct execution leaves
with a close shared result network. They do not imply one admission queue:
the admission/service experiments still distinguish scalar Lite from Heavy.

## Packed FP16 and FP32x2

Ordinary HADD2/HMUL2/HFMA2, including HFMA2.MMA on B200, have:

| consumer | fine | coarse |
|---|---:|---:|
| FMA Heavy/Lite, FP16, ALU Heavy | 2 | 2 |
| ALU Lite | 3 | 4 |

HMUL2_32I and HFMA2_32I expose Ra to ALU Heavy at gap 2 and become fresh at
3/4; HADD2_32I keeps the ordinary two-cycle path. `HADD2.F32` reaches FMA
Heavy/Lite and FP16 at 2, but both ALU consumers at 3/4.

The new sm_100 FP32x2 operations were measured on both destination halves:

| producer | ALU Lite | all other tested ALU/FMA/FP16 consumers |
|---|---:|---:|
| FADD2 | 3/4 | 2 |
| FMUL2 | 2 | 2 |
| FFMA2 | 2 | 2 |

Lo and hi halves are identical. FFMA2 therefore has an unusually broad
two-cycle packed-result bypass. This agrees with the throughput/admission
evidence that FFMA2 and HFMA2 occupy one effective packed state, while also
showing that their final result stages are not bit-for-bit identical.

Unlike H100, B200 `HFMA2.MMA` does **not** show the FP64-like 4/7 boundary; it
has the same 2 or 3/4 topology as ordinary packed FP16. The `.MMA` suffix is
therefore not evidence of an FP64 backend on B200.

## IMAD.WIDE and IMAD.HI

### Ordinary 32-bit IMAD recurrence

Ordinary `IMAD` is materially different from WIDE.  The
`probe_imad_operand_raw.py` recurrence places the previous result in each of
the three input slots while preserving the same `x <- x+1` arithmetic:

```text
Ra: IMAD d, x, 1, 1
Rb: IMAD d, 1, x, 1
Rc: IMAD d, 1, 1, x
```

All three slots have the same boundary and timing.  The table gives raw
64/128-unroll means followed by the loop-overhead-eliminated interval:

| nominal gap | 64 unroll | 128 unroll | extrapolated | result |
|---:|---:|---:|---:|---|
| 1 | 2.582 | 2.313--2.314 | about 2.045 | wrong |
| 2 | 2.598 | 2.321 | about 2.044 | wrong |
| 3 | 3.598 | 3.301 | about 3.004 | wrong |
| 4 | 4.598 | 4.301 | about 4.004 | correct |
| 5 | 5.598 | 5.301 | about 5.004 | correct |

`yield=0` and `yield=1` give the same gap-3/gap-4 boundary.  Therefore the
ordinary **IMAD-to-IMAD RAW latency is four cycles for Ra, Rb, and Rc**, while
independent service/initiation is about two cycles (0.5 instruction/clock).
At unsafe gaps the stream continues at the independent/front-end rate and
silently computes the wrong recurrence; there is no visible RAW interlock or
admission wait.

This is an important contrast with the WIDE results below:

```text
ordinary IMAD: service 2, RAW 4, unsafe dependency is not interlocked
IMAD.WIDE:     service 4, RAW 7, early dependent issue is stretched
```

### Isolated WIDE/HI forwarding

| result -> consumer | boundary |
|---|---:|
| IMAD.WIDE low -> FMA Heavy/Lite/FP16 | 1 |
| IMAD.WIDE low -> ALU Heavy | 2 (Ra is visible at gap 1) |
| IMAD.WIDE low -> ALU Lite | phase-sensitive gap 1; fine-safe 2 |
| IMAD.WIDE high -> FMA Heavy/Lite/FP16 | 2 |
| IMAD.WIDE high -> ALU Heavy/Lite | fine 3 / coarse 4 |
| IMAD.HI -> FMA Heavy/Lite/FP16 | 2 |
| IMAD.HI -> ALU Heavy/Lite | fine 3 / coarse 4 |

As on H100, the wide low half has the fastest path on the chip, reaching the
FMA/FP16 result network at gap 1. B200 additionally shows explicit Ra exposure
when an ALU consumer reads that path too early.

### WIDE -> WIDE recurrence and lane batching

The early low-half path above is not the path used by another `IMAD.WIDE`.
Long low-result recurrences remain bit-exact even with nominal gap 1, but the
hardware stretches their real issue interval.  Comparing 64- and
128-instruction unrolls removes the loop overhead:

| stream | 64-unroll raw | 128-unroll raw | extrapolated steady interval |
|---|---:|---:|---:|
| independent `IMAD.WIDE` | 4.582 | 4.293 | **4.004 clocks** |
| dependent WIDE.low -> WIDE.Ra | 7.535 | 7.270 | **7.005 clocks** |

Unlike ordinary fixed scalar RAW, an unsafe nominal gap does not silently
produce a stale result here: WIDE admission/operand availability interlocks
and delays the dependent instruction.  A normal 32-bit `IMAD` control behaves
differently: its independent stream is about 2 clocks/instruction, while a
gap-1 recurrence runs at that rate but is wrong; it needs the ordinary
four-cycle scheduling gap for correctness.

`probe_imadwide_lane_masks.py` removes two alternative explanations.  First,
a finite linear chain writes a new even-aligned register pair at every step,
so no destination pair is reused.  Its exact total-clock progression is:

| operations | dependent total | independent total |
|---:|---:|---:|
| 4 | 78 | 69 |
| 8 | 106 | 85 |
| 12 | 134 | 101 |
| 16 | 162 | 117 |

Each additional four operations adds exactly 28 dependent or 16 independent
clocks, reproducing the 7/4 slopes without alternating-register WAR/WAW
effects.  Every dependent result is bit-exact.

Second, the same probe runs a 32-thread warp with full, low-16, high-16,
lane-0-only, and lane-16-only execution masks.  All five cases are identical:

```text
128-unroll dependent   7.270 clocks/op
128-unroll independent 4.293 clocks/op
```

Thus neither half warp can expose an earlier WIDE-to-WIDE feedback point, and
even one enabled lane reserves the full instruction timing.  This is
consistent with a warp-granular batch-completion/admission rule: the next WIDE
does not consume an early low- or high-half result.  It does **not** by itself
prove a physical 16-lane multiplier.  The 2-clock ordinary-IMAD service is
consistent with 16 lanes, while WIDE's 4 clocks could mean the same array
performs extra low/high work, rather than implying an 8-lane array.

The initial behavioral model for B200 is therefore:

```text
ordinary IMAD independent service        ~= 2 clocks
IMAD.WIDE independent service            ~= 4 clocks
IMAD.WIDE.low -> next IMAD.WIDE.Ra RAW   ~= 7 clocks
WIDE half-warp early feedback             not externally visible
```

## FP64 and CLMAD

Lo and hi halves are identical, and every tested ALU Heavy/Lite, FMA
Heavy/Lite, FP16, and FP64 consumer sees the same result-return boundary:

| producer | fine | coarse |
|---|---:|---:|
| DADD/DMUL/DFMA | 4 | 7 |
| CLMAD.LO | 5 | 9 |

These match H100 despite the throughput differences. This measurement alone
locates only the return/bypass path after execution.

`probe_mio_queue_depth.py` and
`probe_sm100_fp64_cross_subcore.py` provide three locality checks:

1. Short sustained streams are exactly `5+2N` clocks for one warp and
   `6+2N` for two or four different-subcore warps over `N=0..40`. The one
   clock difference already exists at `N=0`; DADD adds exactly two clocks in
   every placement, with no knee or growing cross-subcore penalty.
2. After a counted rendezvous, the local `CS2R; DADD/DFMA; CS2R` interval is
   identical to NOP and predicated-off-DADD controls. For the contiguous
   one/two/three/four-subcore placements it is exactly three clocks in every
   one of 101 repetitions. In the three-subcore case all three starting
   timestamps are equal, so this is a genuinely simultaneous admission test.
3. A synchronized unsafe RAW probe reproduces the solo DADD boundary: gaps
   1--3 read poison and gap 4 reads the completed value. Every warp in
   `diff3`, `diff4`, `(0,2)`, and `(0,3)` has the same boundary in every
   repetition; no contender pushes any completion to gap 5.
4. Three other subcores can saturate the SM-wide SHFL admission/service path:
   a 64-SHFL victim grows from 135 to 230 clocks, including with
   predicated-off SHFL backgrounds. The same backgrounds leave a 64-DADD
   victim at exactly 135 clocks, while active or predicated-off DADD
   backgrounds leave the SHFL victim at 135. FP64 therefore does not use the
   SHFL MIO queue.

This rejects the simple model of a two-warp-instruction/cycle SM-wide service
that serializes simultaneous subcore requests visibly at admission or
completion. Together with the aggregate rate of four instructions per two
clocks, the best working model is **one 0.5 instruction/clock FP64 slice per
subcore**. It is still not a physical-layout proof: a centralized service
with enough input buffering and completion bandwidth could deliberately
produce the same externally visible behavior.

## Predicate forwarding

| producer -> consumer | fine | coarse |
|---|---:|---:|
| ordinary arithmetic predicate -> selector/P2R | 2 | 2 |
| R2P-produced predicate -> selector/P2R | 3 | 4 |
| IMAD.WIDE/HI Pu -> selector/P2R | 3 | 4 |
| any tested predicate -> instruction guard | 7 | 12 |
| any tested predicate -> BRA guard | 7 | 12 |

The guard/CBU path is unchanged from H100 and agrees with the conservative
stall-13/yield-1 scheduling rule used by sassdbg.

## Source-A exposure at unsafe gaps

Twelve-repeat raw dumps are deterministic:

| dependency at unsafe gap | observed | meaning |
|---|---:|---|
| IADD -> FADD, gap 2 | `0x3f7fffff` | IADD Ra |
| ISCADD -> FADD, gap 2 | `0x00000000` | ISCADD Ra |
| IMAD -> IADD3, gap 2 | `0x00000002` | IMAD Ra |
| HFMA2_32I -> IADD3, gap 2 | `0x3f803c00` | HFMA2 Ra |
| IMAD.WIDE.low -> IADD3, gap 1 | `0x00000002` | IMAD Ra |

The following gap returns the correct final value in every case. This is not a
torn destination write and not stochastic launch residue. The best working
interpretation is that the dependency selects the producer's bypass entry
before its arithmetic result replaces the source-A/collector token. Correct
compiler scheduling never exposes this state; it is nevertheless useful
evidence for the placement of operand collection relative to result bypass.


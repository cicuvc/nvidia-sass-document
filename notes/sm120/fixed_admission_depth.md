# GB202 fixed scalar-pipeline admission windows

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-09-21  
**Probe:** RTX 5090 (GB202, sm_120), 2026-09-21. Probe:  
**Open items:** IMAD operand storage and the depth behind the observed admission limit
**Audit:** `tools/notes_audit.py` · basis: explicit `Silicon:` header line

## Conclusion

Silicon: RTX 5090 (GB202, sm_120), 2026-09-21.  Probe:
[`probe_scalar_admission_depth.py`](../../tests/asm_construct/probe_scalar_admission_depth.py).
Cubins are emitted directly by the repository assembler; ptxas is not used.

The original homogeneous IMAD curve changes slope near 12 operations per
producer. A producer-start timing control below moves that transition by
twelve operations just by changing the start skew. The curve establishes
shared Heavy service pressure; the physical IMAD queue depth remains open.
[Start-skew and operand-width control](#imad-burst-timing-with-real-operands-and-measured-producer-starts)

## Corrected construction

The old one-warp `CS2R; burst; CS2R` experiment could not measure these
depths.  One warp supplies the tested operation at least as slowly as the
relevant service/retirement path, so it does not build a backlog.  Its
apparent one-credit result was a cadence measurement, not an admission-depth
measurement.

The corrected experiment uses producer warps 0 and 4 on one subcore and an
observer warp 1 on another.  After a common start barrier, each producer
issues N independent operations and reaches a counted `BAR.SYNC` on MIO/CBU;
only the clean-subcore observer reads the ending clock.  Two producers can
initially feed the target domain faster than it drains, exposing the point at
which the producer can no longer advance past its final admitted operation.

Targets write `RZ`, use `yield=0`, and use `RZ` sources in the barrier form.
Architecturally-false and active targets give the same curves.  Different-
subcore producer controls retain only the linear service slope and have no
5/12-credit knee.  The measured resources are therefore predicate-
insensitive and subcore-local.  “Credit” remains an effective outstanding
operation; it does not require a literal FIFO cell.

## Homogeneous depths

Four families reproduce the B200 homogeneous results, but GB202 ALU Lite
splits by opcode/form despite every member incrementing the same NCU leaf:

| leaf / subclass | representatives | effective outstanding capacity/subcore |
|---|---|---:|
| ALU Heavy | IADD3, LOP3, SHF | about **12** |
| ALU Lite, register transport/add/select | IADD, MOV, SEL | about **3** alone |
| ALU Lite, other tested forms | IADD32I, MOV32I, MOV64IUR, FMNMX, FSEL, FSET, FSETP, IMNMX, ISETP, VIMNMX, VIADD | **5** |
| FMA Heavy | IMAD.LO, IMUL, FSWZADD | original knee near **12**; IMAD knee depends on producer start skew |
| FMA Lite | FFMA, FADD, FMUL | **5** |
| coupled packed FP16 | HFMA2, HADD2, HMUL2 | about **12** |

ALU Heavy, FMA Heavy, and packed FP16 share the curve
`47,48,50,52,56,...,72,76,80,...`: N=12 is the last filling-region
point, and every additional N from N=13 costs four clocks for the two added
operations.  FMA Lite and the second ALU-Lite subclass give the exact shallow curve
`47,48,49,50,51,52,54,56,...`, with the transition after N=5.
IADD/MOV/SEL instead give `47,49,51,54,58,62,...`: they settle at +4
clocks/N from N=4, corresponding to only about three effective outstanding
operations in a homogeneous stream.

This form split is repeatable under active and false predication.  It is not
a destination-file split: the five-credit group contains both GPR-producing
and predicate-producing operations, while the approximately-three group is
specifically register IADD, register MOV, and SEL.  Notably, immediate IADD32I
and MOV32I are in the five-credit group.

## Mixed-leaf matrix

Both producers were then changed to alternate the two named leaves, using
register `IADD` as the initial ALU-Lite representative.  N is
still the number of operations per producer; an even N therefore contributes
N total operations from each leaf across the two warps.

Seven of ten pairs reproduce B200 almost cycle for cycle:

| alternating pair | GB202 result | B200 result |
|---|---:|---:|
| ALU Heavy + ALU Lite | ~12 | ~12 |
| ALU Heavy + FMA Heavy | 5 | 5 |
| ALU Heavy + FMA Lite | 5 | 5 |
| ALU Heavy + FP16 | 5 | 5 |
| FMA Heavy + FMA Lite | 5 | 5 |
| FMA Heavy + FP16 | ~12 | ~12 |
| FMA Lite + FP16 | ~12, phase-irregular | ~12, phase-irregular |

The three pairs containing ALU Lite and a non-ALU leaf are the generational
difference:

| alternating pair | GB202 | B200 |
|---|---|---|
| ALU Lite + FMA Heavy | deep ~12 boundary; then alternating +6/+2 clocks/N | exact 5-credit curve |
| ALU Lite + FP16 | identical to ALU Lite + FMA Heavy | exact 5-credit curve |
| ALU Lite + FMA Lite | mixed-service transition near N=5; then alternating +4/+2 clocks/N | exact 5-credit curve |

The first two deep curves agree with GB202's physical hierarchy: the
ALU-Lite leaf is inside the **Shared FMA Heavy** macro-pipe beside the
FMA-Heavy leaf, while packed FP16 occupies FMA Heavy and FMA Lite together.
On B200 the supplied counter hierarchy treats ALU Lite as the peer of ALU
Heavy for this admission experiment instead.  Register IADD + FMA Lite has
no shared execution leaf on GB202; its +4/+2 alternation is a cross-leaf
steering/service effect, so this experiment does not assign it a clean
standalone 5- or 12-credit FIFO depth.

The result is not uniform across the ALU-Lite leaf.  Replacing IADD by ISETP
changes every tested mixed pair to a shallow approximately-five-credit/service
curve: ALU Heavy + ISETP and ISETP + FMA Lite reproduce the exact five-credit
curve, while ISETP + FMA Heavy/FP16 reach their steady +2 clocks/N by about
N=5.  IADD32I + FMA Heavy behaves like ISETP, whereas MOV + FMA Heavy and SEL
+ FMA Heavy reproduce register IADD's deep curve.  Thus the two homogeneous
ALU-Lite subclasses also remain distinct under substitution.

The effective GB202 relationship is consequently not one flat queue:

```text
ALU admission relation:            ALU Heavy -- register IADD/MOV/SEL (~12 mixed)
Shared-FMA-Heavy relation:          register IADD/MOV/SEL -- FMA Heavy (~12 mixed)
packed-FP coupled domains:         FMA Heavy -- FP16 -- FMA Lite (~12)

cross-domain Heavy pairs expose a common ~5-credit admission window
fast ALU-Lite forms and FMA Lite have 5-credit homogeneous curves
register IADD/MOV/SEL have only ~3 effective credits alone
```

The register-transport ALU-Lite subclass participates in both a logical-ALU
admission relationship and the physical Shared-FMA-Heavy relationship.
Packed FP16 similarly occupies both FMA leaves.  Queue ownership is therefore
not a partition of mnemonics into five independent leaf FIFOs; even one NCU
leaf contains at least two observably different admission classes.

## NCU cross-check

NCU 2026.3.0 was run as root with 170 CTAs to amplify the short-burst events.
The probe's `--grid 170` option exists for this purpose.  Exact target-count
increments reconfirm the leaf classification:

| instruction | leaf counters incremented |
|---|---|
| IADD3 | `aluheavy` |
| IADD | `fmaheavy_subpipe_alulite` |
| IMAD | `fmaheavy_subpipe_fmaheavy` |
| FFMA | `fmalite` |
| HFMA2 | FMA Heavy + FMA Lite + FP16 type |

At N=12, the aggregate `math_pipe_throttle` samples divided by 170 CTAs are:

| alternating pair | samples/CTA (approximately) |
|---|---:|
| ALU Heavy + ALU Lite | 11.0 |
| ALU Heavy + FMA Heavy | 0.35 |
| ALU Lite + FMA Heavy | 22.9 |
| ALU Lite + FMA Lite | 0.70 |
| ALU Lite + FP16 | 22.6 |
| FMA Heavy + FMA Lite | 0.34 |
| FMA Heavy + FP16 | 23.0 |
| FMA Lite + FP16 | 25.1 |

The ALU-Lite form split also appears directly in the throttle counter:

| stream at N=12 | math-pipe-throttle samples/CTA |
|---|---:|
| homogeneous register IADD | 21.3 |
| homogeneous ISETP | 0 |
| register IADD + FMA Heavy | 22.7 |
| IADD32I + FMA Heavy | 3.6 |
| ISETP + FMA Heavy | 3.7 |

IADD, IADD32I, and ISETP all increment
`fmaheavy_subpipe_alulite`; the admission/throttle split exists below that
counter label rather than being a misclassified execution leaf.

This separates execution/physical-leaf pressure from the cross-domain
five-credit timing boundary, while also showing that merely sharing the
ALU-Lite counter is insufficient to predict throttle.  Independent leaf
pairs have only the near-zero sampling residue, even when the naked timing
curve has the five-credit knee.  `dispatch_stall` is exactly zero for all
profiled pairs.  A sweep of every scheduler stall reason found no precise
counter for the five-credit event; the profiler mostly reports the waiting
warp as `no_instruction`, mixed with barrier and inactive-scheduler time.

Thus the five-credit boundary is best described as an upstream effective
admission/backpressure window, not as saturation of either named execution
leaf.  Conversely, register-IADD's deep mixed relationships and the packed-FP
relationships are corroborated by strong `math_pipe_throttle`.
NCU replay perturbs the in-kernel `CS2R` spans, so all credit depths above are
from unprofiled runs; NCU is used only for counter classification.

## IMAD source visibility under Heavy pressure

On the local RTX 5090 (driver 615.71.10), two active producer warps each
issued 0–24 independent RZ-source IMAD.LO or IMAD.HI operations, then a
real `IMAD R40, R24, R26, R28`. The three distinct even-bank inputs held
3, 5 and 7. The two placements were warps 0/4 on one SMSP and warps 0/1
on different SMSPs; a third warp on a clean SMSP timed producer progress
through a counted barrier. Counts below are warp observations, two per CTA
launch, with agreement checked across all 32 lanes.
[Probe](../../tests/asm_construct/probe_imad_admission_war.py) ·
[Joint values and observer timings](data/imad_admission_war_5090.json.gz)

**Gap-1 overwrite.** Immediately after the target IMAD, MOV32I or an
independent FADD overwrote one selected source with `0x3f800001`. The
settled result was 22 in all 24,960 alias warp observations, including
12,480 with the producers on the same SMSP. The source and the writer
destination were checked after a drain. Distinct-destination controls
retained 22; preloading the replacement before IMAD gave the appropriate
changed answer for each slot (24,960 observations per control). For the
aliased FADD series with post-writer read gap 4 and 24 prefix operations
per producer, observer medians were 133 vs 85 clocks (same vs different
SMSP) for LO and 229 vs 133 for HI. This verifies a throughput effect
over the burst. The clock does not measure the target's FIFO residence.
The two intentionally close scalar snapshots in these kernels are retained
in the data; the WAR test uses the settled IMAD result.

**Asynchronous source change.** A SHFL returning the replacement was
issued either after the prefix or with six prefix operations still to
issue. Its write scoreboard was waited only after the measured region.
The measured sequence was a one-source IADD3 copy, a three-source IMAD,
then another one-source IADD3 copy of the same selected register. Sweeping
SHFL spacing caught 3,557 warp observations in which the first copy saw
old and the second saw new. Across all 51,840 IMAD observations there
were no cases where IMAD used new and the second copy still saw old, or
where the first copy saw new and IMAD still used old. Substituting a
three-source IADD3 for the IMAD also gave only monotone observations.
These are deliberately unprotected RAW samples of effective input
visibility; forwarding, issue delays and backpressure all affect them.

The low WAR gap and the two probes favor early binding of the source
values, or ordered relative progress of collection and younger writes.
Credit allocation may precede that binding. The original RZ burst curve
does not establish what an entry contains, or even whether the last
active IMAD spent time waiting in a physical FIFO. An instruction could
acquire a credit, fill operands in parallel with older work and keep the
credit until later service. Late collection with younger work held back
also fits. A direct timing observation of target admission and dequeue
would be needed to put the physical GPR read on a particular side of
either event.

To repeat the three sweeps:

```bash
p=tests/asm_construct/probe_imad_admission_war.py
python3 "$p" --reps 40 --output /tmp/imad-war.gz
python3 "$p" --return-scan --counts 0 12 24 --reps 40 --output /tmp/imad-return.gz
python3 "$p" --return-scan --counts 12 24 --trailing-prefix 6 --reps 40 --output /tmp/imad-return-six.gz
```

## IMAD burst timing with real operands and measured producer starts

The RTX 5090 follow-up rotates source registers and gives each source
a lane-dependent value. Each IMAD writes a distinct GPR. After timing, the
host checks every result in every lane of both producers. An all-RZ source
and destination series retains the original zero-payload control. N is the
number of instructions **per producer**. Each clock histogram has 60
launches after a warm-up. The cubin uses a native ptxas template, so the
comparisons below use timings from the same harness.
[Probe](../../tests/asm_construct/probe_imad_admission_operands.py) ·
[Clock and producer-skew histograms](data/imad_admission_operands_5090.json.gz)

With producer and observer roles resolved before a common counted start
barrier, start clocks immediately ahead of the IMAD bursts differ by
about 6–7 clocks in the zero-delay variant. Across N=0..20, same-SMSP
median spans are identical for zero sources, one source, an even/odd pair,
two even sources, and two even plus one odd source. At N=12 and 20 they
are 107 and 139 clocks. With three independently addressed even sources
they rise to 130 and 178. The added cost per increment of N is 6 clocks
for three even sources versus 4 for the other layouts in steady state;
different-SMSP producers show 3 versus 2. The result locates a bank
bandwidth limit in overall producer progress, without locating a physical
queue relative to the RF read.

Delaying just the second producer shifts the apparent depth even for the
same two-source IMAD. In the original routing with start markers added,
warp 4 started around 20 clocks after warp 0 at N=10..20. In the common
start control, inserting three or six stall-8 NOPs on warp 4 gives:

| Measured warp 4 minus warp 0 start (median over launches per N) | First N at which the median increment is +4 and stays +4 through the end of the sweep |
|---|---:|
| +2 clocks (one NOP) | 6 (through N=20) |
| +18..19 clocks (three NOPs) | 10 (through N=20) |
| +42..43 clocks (six NOPs) | 22 (through N=24) |

The +24-clock change between the last two rows moves the transition by
12 IMADs per producer, consistent with a lone producer serving one IMAD
per two clocks before both streams overlap. This limits the earlier
depth inference even with zero GPR payload. It does not rule out internal
buffering. Low WAR spacings are compatible with a local dispatch grant
that secures read opportunities before admitting the following fixed
instruction, and with shallow buffering of operands in transit. Neither
the data capacity of that buffering nor the enqueue payload was measured.

To reproduce, run the probe without `--delay` for inherited routing,
add `--mark-starts` to timestamp those producers, or pass `--delay 0`,
`1`, `3` or `6` for the common-start variants. Use `--output FILE.gz` and
`--reps 60`; the six-NOP run also covers counts 21..24.

## Testing register-name matches at the Heavy queue

If a scheduler inhibits a younger writer while an older matching register
is still listed in a queue, an alias can delay an otherwise ready writer.
The earlier two-producer IMAD experiment had 312 matched alias/distinct
configurations with equal median observer spans. That observer timed a
counted barrier after the pair and two additional register samples.

A second GB202 probe timed each producer from immediately before its
burst to the first CS2R after the overwrite. Each warp issued zero or
sixteen RZ-source IMAD.HI instructions, then six independent IMAD.LO with
distinct source and destination registers. The MOV32I or FADD following the
last IMAD wrote a source or destination of IMAD number 1, 5 or 6, or an
unused register of matching parity. The alias and control cubins differed
in exactly one byte (the younger Rd). The single-source form probed Ra and
Rd; the three-source form probed Ra, Rb, Rc and Rd. Every measured launch
checked all six settled results, the target register and the control
register across all lanes of both producer warps.
[Probe](../../tests/asm_construct/probe_imad_queue_names.py) ·
[Joint per-producer timings and values](data/imad_queue_names_5090.json.gz)

With 80 launches per configuration, all 144 alias/control pairs had
identical median spans on **both** producers. They again matched in all
144 pairs with the post-writer stall increased from 1 to 2. With
different-SMSP producers the added stall raised both control medians by
one clock in all 72 pairs, confirming one-clock sensitivity there. A
same-SMSP producer can change the timing of its sibling, so a warp clock
span also includes scheduling effects. No destination-name-specific stall
was resolved. The presence of a matching entry at the instant the writer
was eligible was not observable.

There is a further constraint on the queue-match model. A fixed scheduling
gap ages from the older instruction's issue. If the older instruction waits
in a queue longer than that gap, the writer can already be eligible when
the entry is removed. Correct WAR then requires either enough time before
the new value can reach the remaining source reads, or protection for the
residual collection interval. Comparing queue names up to dequeue alone
does not generally add the programmed gap *after* dequeue. Matching an
older Rd is a separate WAW question governed by the output timing table.

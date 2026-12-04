# GB202 register-file writeback conflict probes

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-09-14  
**Probe:** Status:** first negative/diagnostic round, RTX 5090 / sm_120  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: Status: line naming hardware

## Conclusion

**Status:** first negative/diagnostic round, RTX 5090 / sm_120, 2026-09-14.
Probe: `tests/asm_construct/probe_rf_writeback_conflict.py`.

## Motivation

The RF model suggested by the controlled H800 experiment is two banks selected
by register-number parity.  Later GB202 tests expose about one independently
addressed full-warp operand/bank/clock at the ALU collector, plus one observed
architectural write/commit service per bank.  A single subcore issues at
most one instruction per cycle, so a steady stream cannot exceed one 32-bit
destination write per cycle.  The write limit can nevertheless matter when
instructions issued in different cycles and with different pipeline depths
complete in the same cycle and target the same bank.

This is distinct from the already-proven 3R same-bank source conflict.  In
fact, correcting the compute-conflict harness from accidental E/E/E sources to
E/O/E reduced the GB202 IADD3/FFMA/HFMA2 solo slope from about 3 to about 2
clock units/instruction.  Source parity must therefore remain fixed in every
writeback experiment.

## Double-completion construction

The initial candidate was:

```text
issue t+0: HADD2 RdA, ...   nominal fp16 writeback near t+5
issue t+1: FFMA  RdB, ...   nominal fmal writeback near t+5
```

Only destination parity changes: EE/OO should request two writes from one bank,
while EO/OE should request one write from each bank.  Sources are fixed at
bank-balanced E/O or E/O/E layouts; 20 rotating destinations give a 40-issued-
instruction reuse distance.

### Sustained issue/backpressure result

Lengths 16/32 initially and longer validation runs give the same fitted slope
for all four layouts:

```text
EE = EO = OE = OO = 2.0000 clock units / issued instruction
same-bank - opposite-bank = 0.0000
```

This does **not** refute 1W/bank.  The collision produces two writes in one
cycle followed by an empty write cycle, so a one-entry completion buffer can
smooth it while maintaining an average of one write/cycle.

## RAW visibility boundary

After one HADD2/FFMA pair, an FADD consumer was swept over global issue gaps
2..8.  Each producer was first read separately:

```text
                 gap 2 3 4 5 6 7 8
HADD2 result         F F F F F F F
FFMA result          S S S F F F F
```

The patterns are identical for EE/EO/OE/OO.  Thus neither individual result
shows a same-bank writeback delay through the normal forwarding/RAW path.

A consumer reading **both** results exposes a parity effect:

```text
EE/OO combined: FS FS FF FF FF FF FF
EO/OE combined: FS FS FS FF FF FF FF
```

Same-bank operands make the FFMA value visible one issue slot earlier.  This
effect persists when the producer issue gap is changed from 1 to 2 or 3, where
the nominal producer writebacks no longer coincide.  It is therefore a
consumer operand-collection/forwarding phase effect, not evidence that the
HADD2/FFMA writebacks collided.  It also illustrates why a consumer of two
same-bank results is not a clean write-port probe.

## Triple-completion construction

To exceed a one-entry smoothing case, three pipeline depths were aligned:

```text
issue t+0: IADD3  (nominal w ~6)
issue t+1: HADD2  (nominal w ~5)
issue t+2: FFMA   (nominal w ~4)
```

All eight destination layouts EEE..OOO were tested, with each result consumed
separately over global gaps 3..10.  Ten repeats were deterministic and every
layout produced the same boundaries:

```text
IADD3: FFFFFFFF
HADD2: FFFFFFFF
FFMA : SSSFFFFF
```

No loser or extra one/two-cycle delay is visible.  A deliberately unsafe WAW
probe then overwrote each result with an FFMA at issue gaps 3..7.  In all eight
layouts and all ten repetitions the younger overwrite won; no delayed older
write overtook it.

## Current conclusion

The tested fixed math pipelines do not expose a destination-parity-dependent
writeback delay through sustained issue, ordinary RAW observation, a three-way
completion burst, or an unsafe WAW race.  This is compatible with several
architectures:

1. per-pipe completion/bypass queues absorb collisions before a 1W bank port;
2. fixed-pipe results use separate staging paths and only serialize at a later
   RF commit point that consumers bypass;
3. the write side on GB202 differs from the simple parity-bank 1W model;
4. nominal dependency latency is not the actual RF commit phase, so the chosen
   completions were never simultaneous.

The experiments do establish what **not** to infer: matching table latencies
does not prove matching RF commit cycles, and a parity-dependent early RAW
result can come from operand collection rather than writeback arbitration.

## Round 2: scoreboard-visible MIO completion under an ALU write storm

The fixed-pipe experiments above are hidden by forwarding, so
`tests/asm_construct/probe_mio_rf_writeback.py` uses completion rather than a
table latency:

1. warm one global-memory line;
2. issue a hot `LDG.32 Rd` claiming SB4;
3. before the first `req={4}` consumer, issue N independent FFMAs whose
   destinations are all one parity;
4. time from LDG issue through the req-waiting consumer.

The LDG destination parity and FFMA destination parity are independently E/O.
FFMA sources are fixed E/O/E.  With reuse mask 7, consecutive FFMAs reuse all
three sources and approach the NOP issue cadence, leaving an almost pure
one-32-bit-write-per-issued-instruction stream.

### Decisive same-bank result

Twenty-repeat best/median measurements are parity symmetric:

| N | E-load/E-writes | E-load/O-writes | delta | O-load/O-writes | O-load/E-writes | delta |
|---:|---:|---:|---:|---:|---:|---:|
| 24 | 46 | 46 | 0 | 46 | 46 | 0 |
| 28 | 48 | 46 | +2 | 48 | 46 | +2 |
| 32 | 52 | 46 | **+6** | 52 | 46 | **+6** |
| 36 | 56 | 48 | **+8** | 56 | 48 | **+8** |
| 40 | 60 | 52 | **+8** | 60 | 52 | **+8** |
| 48 | 64 best / 66 common | 60 | +4 / +6 | same | same | +4 / +6 |
| 64 | 80 | 76 | +4 | 80 | 76 | +4 |

For N≤24 the hot load commits before the write stream reaches its return
window.  At N≈28 the windows overlap; the penalty grows to eight clock units.
Longer streams retain a four-to-six-unit delay after the instruction body
itself becomes the timing floor.

Controls are decisive:

- E/E and O/O give the same penalty; E/O and O/E do not.
- Predicated-off FFMAs exactly match NOP and show no parity effect.
- Plain, non-reuse E/O/E FFMAs take about two clock units/instruction and show
  no same-bank penalty (`N=40`: 92 vs 92).  Their write cadence leaves enough
  bank-port holes for the load to commit.
- Reuse-mask scan at N=40:

| reuse mask (A/B/C = 1/2/4) | same bank | opposite bank | best delta | behavior |
|---:|---:|---:|---:|---|
| 0 | 92 | 92 | 0 | full source reads, slow issue |
| 2 | 92 | 92 | 0 | removes odd source only; two even sources remain |
| 1 / 4 | 55 | 53 | +2 (median +8) | removing either even source reaches fast cadence |
| 3 / 6 | 55 | 53 | +2 (median +8) | fast cadence, bimodal phase |
| 5 / 7 | 60 | 52 | **+8** | both even sources reused; strongest stable conflict |

This is the first direct GB202 evidence for one bank-local architectural write
service:
an effective FFMA write every issue slot can delay a scoreboarded MIO result
only when both target the same register-number parity bank.  The result is not
explained by source reads, opcode dispatch, instruction count or the LDG
latency table.

The exact +4/+6/+8 values should not yet be interpreted as a raw queue depth.
They include discrete usched/operand-collector phases, and the 20-register
destination rotation may expose a periodic completion phase.

### Nsight Compute limitation and supporting counters

Profiling the selected launch perturbs this short hot-load experiment badly:
the profiled same and opposite cases both expand to ~132 clock units instead of
the naked ~60/~52.  Therefore profiler-run clocks are discarded.  Both cases
report `smsp__mio2rf_writeback_active.sum = 5`: the amount of MIO writeback work
is unchanged, consistent with delayed arbitration rather than extra writes.
The long-scoreboard aggregate is higher for same-bank (92000 vs 74700), but its
`.pct` aggregation exceeds 100 for this sparse one-warp kernel and is only
supporting evidence, not a calibrated latency measure.

## Round 3: wide MIO results and independent read/write ports

`probe_mio_rf_writeback.py --width-scan N` applies the same scoreboard-visible
measurement to `LDG.32`, `LDG.64 {R40,R41}` and
`LDG.128 {R40,R41,R42,R43}`.  The first consumer reads only R40 but waits SB4;
therefore it cannot pass until the complete destination group has retired.

Before the FFMA stream becomes the timing floor, the stable hot-load endpoints
are 46, 50 and 58 clock units respectively.  At N=40:

| width | even-destination FFMA stream | odd-destination FFMA stream | pred/NOP |
|---:|---:|---:|---:|
| 32 (R40, even only) | 60 | 52 | 52 |
| 64 (one word/bank) | 62 | 60 | 52 |
| 128 (two words/bank) | 66 | 64 | 58 |

Both E-only and O-only streams delay the wide loads, unlike LDG.32, which is
delayed only by an E stream.  This directly shows that a wide MIO result
consumes write capacity in both parity banks.  The extra work also delays SB4
release: relative to LDG.32, the unobscured `.64` and `.128` endpoints add 4
and 12 units.

The E stream is normally two units worse than the O stream for `.64/.128` in
the overlap window.  Since both wide destinations start at R40, this is
consistent with a fixed per-word/per-bank submission order, but does not by
itself identify whether the order is in MIO2RF, a per-bank FIFO, or scoreboard
retirement.  At long N the instruction body becomes the timing floor and the
two-unit difference disappears.

### Sustained reads can overlap the 1W completion

`--read-scan N` replaces the FFMA stream with repeated ISETP instructions.
Each ISETP reads two GPRs from one selected parity bank and writes only a
predicate, so it drives sustained same-bank collection without producing GPR
writeback.
At the load-return boundary:

| N | load dst | read-E | read-O | same minus opposite |
|---:|:---:|---:|---:|---:|
| 18 | E | 49 | 48 | +1 |
| 18 | O | 49 | 48 | -1 |

The one-unit E/O difference follows the read instruction encoding/phase, not
the load bank: changing the LDG destination parity reverses the calculated
same-minus-opposite sign.  For N<=16 every combination remains at the 46-unit
load floor; for larger N the same parity-independent pattern continues while
the ISETP body becomes the floor.  Thus sustained reads from the selected bank
do not selectively block its LDG write.  This supports distinct
read-collection and architectural-write service domains rather than one
shared operation slot; it does not count physical read ports.

## Round 4: two independently scoreboarded LDG.32 results

`tests/asm_construct/probe_mio_writeback_burst.py` issues two warmed LDG.32s
to different cache lines, claims SB4 and SB5, and uses one consumer with
`req={4,5}`.  It compares EE/EO/OE/OO destinations while scanning the issue
gap.

Without an ALU storm all four layouts are identical: 50 units for gaps 0--2,
then exactly the instruction-gap timing floor (51, 52, 54, 56, 60, 64 for
gaps 3, 4, 6, 8, 12, 16).  Adjacent hot loads therefore emerge from this MIO
path already ordered far enough apart that destination parity alone does not
make them collide.

An E-only FFMA storm at N=32 and gap 0 gives EE=56, EO=56, OE=54, OO=50; the
O-only mirror gives EE=50, EO=54, OE=56, OO=56.  The earlier load experiences
the larger overlap.  EE never exceeds the slowest mixed layout: the joint
wait observes the maximum of the two scoreboard completion times, with no
additional same-bank burst penalty.  This is a useful negative constraint,
not evidence for a second write port: these two MIO returns were not
simultaneous to begin with.

## Round 5: cross-warp localization to the subcore RF bank

`tests/asm_construct/probe_subcore_rf_writeback.py` is the decisive
localization experiment.  Warp 0 issues a hot `LDG.32 R40` and times its real
SB4 release.  While warp 0 is scoreboard-stalled, a contender issues a dense
reuse-fed FFMA stream:

- warp 4 is on the same subcore as warp 0; warp 1 is the different-subcore
  control (mapping independently established by `test_subcore_yield.py`);
- FFMA destinations are either all even or all odd;
- `@P6 FFMA` retains identical fetch/issue/dispatch and scheduling fields but
  suppresses execution and GPR writeback;
- all active E/O cases use the same E/O/E source registers and reuse mask 7,
  so only destination parity changes.

For each destination parity the score is:

```text
(same_active - same_pred) - (different_active - different_pred)
```

At phase 0, 100 repetitions give these median endpoints:

| FFMA count | same E active/pred | same O active/pred | different E active/pred | different O active/pred | E score | O score |
|---:|---:|---:|---:|---:|---:|---:|
| 16 | 46 / 46 | 46 / 46 | 46 / 46 | 46 / 46 | 0 | 0 |
| 24 | 54 / 47 | 47 / 47 | 46 / 46 | 46 / 46 | **+7** | 0 |
| 32 | 63 / 55 | 55 / 55 | 46 / 46 | 46 / 46 | **+8** | 0 |
| 40 | 67 / 63 | 63 / 63 | 46 / 46 | 46 / 46 | **+4** | 0 |
| 48 | 75 / 71 | 71 / 71 | 46 / 46 | 46 / 46 | **+4** | 0 |
| 64 | 91 / 87 | 87 / 87 | 46 / 46 | 46 / 46 | **+4** | 0 |

The main distribution, not merely the best sample, shifts.  For example at
N=32, same/E/active is 63 in 97/100 runs; its primary control modes are 55 or
57.  All four different-subcore cases are exactly 46 in 100/100 runs.

This localizes the conflict sharply:

1. it crosses warp boundaries, so it is not an intra-warp dependency or
   forwarding artifact;
2. it occurs only for warps mapped to the same subcore;
3. it occurs only when FFMA and LDG target the same destination parity bank;
4. predicated-off and opposite-bank streams reproduce all parity-independent
   scheduler/dispatch delay but not the extra 4--8 units.

The simplest model consistent with all results is two subcore-local GPR banks,
each with one shared architectural write/commit opportunity per service slot.
Fixed-pipeline consumers can receive forwarded values before that commit, which
explains why the original RAW tests did not reveal the collision.  A
scoreboarded MIO producer exposes it because SB4 release tracks actual result
retirement closely enough for an occupied same-bank port to delay it.

### Important scheduler control

`probe_subcore_mio_writeback.py` attempted to align one LDG from each warp by
padding their issue phases.  At phases 23--40, same-subcore victim time rises
linearly with contender padding (47--64) while different-subcore time remains
46.  Replacing the contender LDG plus consumer with two NOPs reproduces every
median and nearly every histogram exactly; E and O destinations are also
identical.  Thus that apparent same-subcore "return conflict" is only shared
scheduler issue occupancy.  Active-minus-control, rather than same-minus-diff
alone, is required for this class of probe.

## Round 6: fixed RAW during MIO return

Local GeForce RTX 5090, driver 615.71.10, 2026-12-01. A same-bank
write by a single identified FFMA adds one clock to a hot LDG wait in
the tested overlap window. Its dependent FADD retains the gap-4
fresh-value boundary. The absolute FFMA RF commit cycle remains unknown.
[Probe](../../tests/asm_construct/probe_fixed_raw_mio_return.py) ·
[Joint timing and value histograms](data/fixed_raw_mio_return_5090.json.gz)

### Endpoints and encoding

FFMA and IADD3 have fixed `dst_wr_sb=7` and `src_rel_sb=7` on the
tested scalar forms. In the older `test_mufu_latency.py` ALU calibration,
changing FFMA from `[1:7:{1}:5:1]` to `[7:7:{1}:5:1]` yields identical
128-bit words. The consumer wait mask encodes normally. The preceding
FFMA never claims that scoreboard. The measured 5.4–5.8 clocks/op includes
an explicit stall of 5 and loop/timing overhead; the result supplies no
timestamp for RF deposition. The MUFU and LDG paths have real scoreboard
claims. [Original calibration](../../tests/asm_construct/test_mufu_latency.py)

The single-warp experiment warms a line, then executes the following
sequence. The three timestamps use the same SM clock.

```text
T0
LDG.E Rd_load, [warm line]       // wr=SB4
N independent reuse-fed FFMAs    // all destinations of one parity
FFMA Rd, 0.5, 2.0, 0.5          // GPR inputs, Rd initially 4.0
FADD R35, Rd, 1.0               // fresh 2.5, stale 5.0
Tfixed                          // CS2R, no wait
Twait                           // CS2R, req={4}
```

`Tfixed−T0` measures elapsed time through issue of the arithmetic
observer. The stored FADD bits measure RAW correctness. `Twait−T0`
includes any remaining LDG wait and has an instruction-issue floor.
All 32 lanes are recorded separately and checked for agreement. Each
sample is one launch. The probe checks the returned load word as well.

### Isolating the last fixed write

At N=32 and gap 4, medians in SM clocks from the same start are:

| LDG destination | Prefix writes | Last FFMA | Tfixed−T0 | Twait−T0 | FADD fresh |
|---|---|---|---:|---:|---:|
| even | even | even | 44 | 48 | 300/300 |
| even | even | odd  | 44 | 47 | 300/300 |
| even | odd  | odd  | 44 | 45 | 300/300 |
| odd  | odd  | odd  | 44 | 48 | 300/300 |
| odd  | odd  | even | 44 | 47 | 300/300 |
| odd  | even | even | 44 | 45 | 300/300 |

With prefix and load parity held constant, switching the final FFMA
into the load bank adds exactly one clock to the median wait in both
parity directions, at every tested N=26, 28, 30, 32, 34, 36 and gaps 3
and 4. At gap 4 all sampled dependent reads are fresh. At gap 3 stale
reads dominate. A second control keeps the FADD source fixed at R24
while changing only the last FFMA destination in the timed sequence.
The one-clock delta survives at N=28, 32 and 36 for both parities. This
localizes the effect to the write side and rules out a parity change
in FADD source collection as the cause of that delta.

In the broader single-warp sweep (15 prefix lengths, both parities,
active E/O and predicated-off LDG), the fresh counts for gaps 2, 3, 4
and 5 were respectively 0, 6, 10,800 and 10,800 out of 10,800 each.
All medians include the timing tails; the file retains joint histograms.

### Cross-warp SHFL control and interpretation

Warp 0 executes the same poisoned FFMA→FADD edge while warp 4 (same
SMSP) or warp 1 (different SMSP) issues 12 independently addressed SHFL
writes to one parity, with a common SB2 wait after the burst. The sweep
covers 13 phase paddings, both victim parities, active E/O and
predicated-off streams. Gap 4 was fresh in 18,720/18,720 launches,
as was gap 5. At unsafe gap 3 the same-SMSP fresh counts were 561/3120
(same bank), 565/3120 (opposite bank), and 554/3120 (off). The
different-SMSP cases were stale in 9360/9360. Scheduling can stretch
the nominal issue gap. In many same-SMSP samples the two clock windows
overlap only partly or do not overlap; this experiment by itself cannot
demonstrate simultaneous write requests. The single-warp LDG differential
above supplies the positive bank-contention control.

These measurements locate a cost on the variable completion side with
an unchanged fixed RAW boundary. Strict fixed-over-MIO priority,
preallocated service slots and buffering with later bank arbitration
remain compatible with these observations. No measurement here timestamps
the physical fixed write, determines buffer depth, or locates the exact
arbiter stage.

### Reproduction

The probe uses ptxas 13.4.59 to generate a native sm_120 container with
96 allocated registers and one CTA barrier. It places the assembled probe
instructions in its text section and preserves the native EXIT PC. The
older hand-built ELF did not load on this driver. Each case discards one
warm-up launch. The archive contains the per-case counts, both medians and
joint histograms, including infrequent long samples.

```bash
p=tests/asm_construct/probe_fixed_raw_mio_return.py
python3 "$p" --phases 0 4 8 12 16 20 24 28 32 36 40 44 48 --gaps 2 3 4 5 --reps 120
python3 "$p" --ordered --prefix 0 8 12 16 18 20 22 24 26 28 30 32 34 36 40 --gaps 2 3 4 5 --reps 120
# Run each of these last two both as shown and with --flip-final.
python3 "$p" --ordered --prefix 26 28 30 32 34 36 --gaps 3 4 --reps 300
python3 "$p" --ordered --independent --prefix 28 32 36 --gaps 4 --reps 300
```

## Round 7: write-after-write ordering across fixed and MIO writers

Local GeForce RTX 5090, driver 615.71.10. Both instructions write the same
GPR without reading one another's result. The older writes 8.0 and the
younger writes 16.0. An immediate sample after the younger scoreboard wait
is collected for MIO pairs. A second sample follows all outstanding
scoreboards and 24 stall-8 NOPs. Distinct-register controls move the
younger destination four registers higher, retaining parity and avoiding
the older HMMA group. Every such control retained both values; all 32
lanes are checked per launch. An unprimed LDG uses a different 4 KiB
region each launch. Its residency is unspecified. Its longer return time
is verified against the explicitly warmed younger load in the same warp.
[Probe](../../tests/asm_construct/probe_gpr_waw_order.py) ·
[Joint values and timing histograms](data/gpr_waw_order_5090.json.gz)

### Older MIO writer: put the wait on the overwriting instruction

At nominal gap 4, the older unprimed LDG and younger hot LDG both write
R40 or both write R41. The table pools 100 launches per parity. The clock
endpoints are medians from a common start. The first includes a MOV that
samples the younger destination after its declared scoreboard wait.

| Older writer | Younger writer | Early sample | Settled value | First / full-wait clocks |
|---|---|---|---|---:|
| wr=4 | wr=5, no req | 16, 200/200 | **8, 200/200** | 50 / 359 |
| wr=4 | wr=5, req={4} | 16, 200/200 | **16, 200/200** | 399 / 400 |
| wr=4 | wr=4, no req | 8, 200/200 | **8, 200/200** | 363 / 364 |

In the first row the actual younger value is visible, then the older
return overwrites it. Sharing a counter tracks both completions and
preserves this wrong final value. Explicitly waiting for SB4 on the
younger writer and reclaiming SB4 on that same instruction also worked
at gaps 2 and 4. Padding the two loads to gaps 24 or 64 without a wait
still left 8 in every unprimed case. Priming the older line changed the
unwaited LDG→LDG pair to 16 in 200/200 launches at gap 4. A hot→hot
success therefore gives no general same-LSU WAW guarantee. Across
returns from different engines, SHFL→MUFU also left 8 in 200/200
unwaited alias cases at gap 4.

An adjacent claim/wait has a separate timing requirement. With the older
LDG at `[4:7:{}:1:0]`, a younger LDG, MUFU or SHFL carrying `req={4}`
still left the older value in **900/900** alias launches (150 per edge
and parity, younger wr=5). Changing only the older stall to 2 gave the
younger value in **900/900**; changing only the older yield field to 1 at
stall 1 also gave **900/900**. At stall 1 / yield 0 the timing showed a
short younger wait followed by a much longer full wait. This constrains
when an adjacent wait becomes effective; the exact claim visibility or
issue-group implementation is open. These are tested control-bracket
placements, not a global rule for arbitrary opcodes and scheduling fields.

### Older fixed writer: the WAW distance depends on the writer class

In the sm120 `TABLE_OUTPUT(GPR)` take the older writer's row and the
younger writer's column. In the `MIO_OPS` column the FFMA/FMAI and
IADD3/FXU entries are **1**, IMMA is **22**, and HMMA/QMMA is **24**.
There is no older-MIO row supplying a fixed latency for a cache miss.
[sm120 output table](../../sm120_latencies.txt#L142)

- **FFMA and IADD3 → MUFU, SHFL or hot LDG.** The younger write won in
  **16,560/16,560** alias launches. Cases included nominal gap 1, both
  destination parities, 32 same- or opposite-bank FFMA writes before and
  after the pair with another outstanding LDG, and a separate 12-SHFL
  same- or opposite-bank burst before the pair. The gap is the encoded
  post-issue spacing, not a calibrated wall-clock interval. The pressure
  variants do not measure how long the fixed result waited at the bank.
- **HMMA.16816.F32.BF16 → MUFU.RCP.** The MUFU overwrites the even or
  odd word of the HMMA destination group. Without background traffic the
  older HMMA won in **360/360** alias launches at gap 4; the younger MUFU
  won in **360/360** at gap 5. The crossover changes with traffic. The
  class-table placement of gap 24 gave the younger result in all **2,520**
  alias launches across the two tensor sweeps (LDG, SHFL and MUFU in the
  broad sweep; MUFU in the focused sweep). The isolated 5 is not a
  scheduling bound for the class.

WAW correctness only requires preserving the final order of *effective
writes to the same word*. An older fixed result can still be pending when
the younger MIO instruction issues. If the fixed write could be delayed
arbitrarily while a younger write could pass it independently, no finite
static gap would suffice. The observed class gaps and bank effects are
compatible with bounded fixed service after admission, reservation of
write opportunities, or preserving order at a later merge. They do not
identify the internal ordering point or guarantee fixed-over-MIO priority.
The underscheduled HMMA and the reordered LDGs also rule out an
unconditional last-issued-writer-wins rule for these instructions.

To reproduce representative cases:

```bash
p=tests/asm_construct/probe_gpr_waw_order.py
python3 "$p" --old ldg --young ldg --modes free ordered shared reclaim --gaps 1 2 4 --reps 150
python3 "$p" --old ffma iadd3 --pressure none same opposite shfl_same shfl_opposite --gaps 1 4
python3 "$p" --old hmma --young mufu --pressure none shfl_same shfl_opposite --gaps 1 4 5 24 --reps 180
```

## Round 8 — Older MIO, younger scalar fixed writer (GB202)

One warp writes 8.0 with LDG, SHFL or MUFU and overwrites the same word
with an independent FFMA or IADD3 producing 16.0. The older instruction
claims SB4. The fixed writer uses `wr=rd=7` and either `req={}` or
`req={4}`. After its stall 8, a MOV copies the destination to R18.
A clock read follows that copy, and a second clock read waits on SB4.
After 24 stall-8 NOPs another MOV reads the same destination. A direct
STG independently records the settled word. The late MOV agreed with
the direct store in all 34,400 measured launches. Moving the fixed
destination four registers higher preserved parity and gave early 16,
settled MIO 8 and settled fixed 16 in all 17,200 distinct-register
controls. All 32 lanes were checked per launch.
[Probe](../../tests/asm_construct/probe_gpr_waw_order.py) ·
[Joint value and clock histograms](data/mio_to_fixed_waw_5090.json.gz)

Each row below pools 100 same-register launches per fixed writer and
destination parity (R40/R41). Clocks are median endpoints from the
common pre-MIO clock. Gap is programmed spacing. An unprimed LDG
rotates through 4 KiB regions without explicitly warming the line.

| Older writer | Gap | Req on fixed | Early MOV → settled word | Clocks, early / full wait |
|---|---:|---|---|---:|
| Unprimed LDG | 4 | empty | 16 → 8, 400/400 | 22 / 357.5 |
| Unprimed LDG | 4 | SB4 | 16 → 16, 400/400 | 370 / 371 |
| Unprimed LDG | 64 | empty | 16 → 8, 400/400 | 82 / 361 |
| Primed LDG | 64 | empty | 16 → 16, 400/400 | 82 / 83 |
| SHFL.IDX | 4 | empty | 16 → 8, 400/400 | 22 / 34 |
| MUFU.RCP | 4 | empty | 16 → 8 in 381, 8 → 8 in 19 | 22 / 23 |

Omitting the wait lets a fixed consumer use the younger result and a
later consumer see the older result within one launch. Waiting only
after the overwrite lets the older write finish with the same wrong
final value. Priming the older load changes that outcome at gap 64.
The short execution paths can race too: at gap 4 the old SHFL and MUFU
both won every unwaited case, and adding the wait on the fixed writer
gave 16 throughout for each. The measurements establish effective GPR
write order. They cannot locate the early observation in a bypass or at
the RF write port, or identify a winner when both writers are ready on
the same clock.

The adjacent claim/wait placement effect from Round 7 extends to fixed
overwriters. With unprimed LDG at `[4:7:{}:1:0]`, even a fixed writer
carrying `req={4}` gave 16 → 8 in 400/400 alias launches. Changing only
the LDG bracket to `[4:7:{}:2:0]` or `[4:7:{}:1:1]` gave 16 → 16 in
400/400 for each. The main ordered control uses gap 4.

```bash
p=tests/asm_construct/probe_gpr_waw_order.py
python3 "$p" --old ldg --young ffma iadd3 --modes free ordered --gaps 1 2 4 24 64
python3 "$p" --old ldg --young ffma iadd3 --modes ordered --gaps 1 --old-yield 1
python3 "$p" --old ldg --warm-old --young ffma iadd3 --modes free ordered --gaps 4 16 24 32 40 64
python3 "$p" --old shfl mufu --young ffma iadd3 --modes free ordered --gaps 4 8 12 16 24
```

## Round 9 — GPR WAR with an older fixed reader

On GB202, an HMMA can consume a GPR value written by a **later** scalar
instruction. The last two C words still exhibited this WAR at programmed
gap 7. Gap 8 removed it for every tested word, matching the HMMA row of
the [sm120 anti-dependency table](../../sm120_latencies.txt#L167).
The row denotes the older reader, the column the younger writer. For
FXU/FMAI readers the entries are 1 to FXU/FMAI and 2 to MIO or HMMA.
For HMMA/QMMA readers they are 8 to FXU/FMAI or MIO and 1 to HMMA/QMMA.

The older instruction writes a disjoint result at R40 (R40..43 for
HMMA). The younger instruction overwrites one of its sources, or an
aligned four-word group for a younger HMMA. The old reader claims no
scoreboard; a younger MIO writer claims SB5, waited only **after** the
pair. After a drain the probe reads all four result words in all 32 lanes,
the selected source word, and the younger destination word. Each outcome
is classified against two measured references: the original input and the
replacement already present before the reader. They differ for every
tested operand. A matched same-parity distinct-destination control
preserved the original result in all 49,920 launches. The 49,920 alias
launches all matched one of the two complete reference fragments; the
younger overwrite completed in every case. These counts exclude the
reference launches. Driver 615.71.10, ptxas 13.4.59.
[Probe](../../tests/asm_construct/probe_fixed_reader_war.py) ·
[Per-configuration counts and lane-wise reference fragments](data/fixed_reader_war_5090.json.gz)

| Older reader | Younger writer | Programmed gaps tested | Older result in alias launches |
|---|---|---|---|
| FFMA / IADD3 | FFMA / IADD3 / MOV32I | 1, 2 | original 4,320/4,320 |
| FFMA / IADD3 | MUFU.RCP / SHFL.IDX / primed LDG / S2R SR_TID.Y | 1, 2 | original 5,760/5,760 |
| FFMA / IADD3 | HMMA | 1, 2 | original 1,440/1,440 |
| HMMA | FFMA / IADD3 / MOV32I | 1..8 | original 10,263; replacement 4,137 |
| HMMA | same four MIO writers | 1..8 | original 19,200/19,200 |
| HMMA | HMMA | 1..8 | original 4,800/4,800 |

**Per-word exposure.** The older `HMMA.16816.F32.BF16` uses A=R16..19,
B=R20..21, C=R24..27. Each scalar writer replaces just one of these ten
words. With no prefix, all three scalar writers gave the same result in
all 30 launches per cell:

| Programmed gap after HMMA | Source words for which HMMA computed the replacement reference |
|---|---|
| 1..4 | A[1], A[3], C[2], C[3] |
| 5 | A[3], C[2], C[3] |
| 6..7 | C[2], C[3] |
| 8 | none |

With six independent RZ-input HMMAs before the reader, three individual
launches at gaps 4 or 5 instead matched the original input at the edge.
Across both prefixes, gap 7 on C[2]/C[3] gave the replacement in
360/360 launches; at gap 8 all ten words gave the original in 1,800/1,800.
The distinct result destination excludes WAW as the cause. This constrains
when a later writer can still affect each operand. The sweep does not time
a physical RF read or distinguish collection from forwarding. A younger
MIO return can arrive after that window even at programmed gap 1, so its
passing samples do not reduce the class-table MIO gap.

To reproduce on the 5090:

```bash
p=tests/asm_construct/probe_fixed_reader_war.py
python3 "$p" --readers ffma iadd3 --gaps 1 2 --prefixes 0 6 --reps 30 --output /tmp/war_scalar.json.gz
python3 "$p" --readers hmma --gaps 1 2 3 4 5 6 7 8 --prefixes 0 6 --reps 30 --output /tmp/war_tensor.json.gz
```

### Cross-warp RF read pressure at the C-tail WAR boundary

On the same RTX 5090, warp 0 issued the Round 9 HMMA and overwrote C[2]
or C[3] with MOV32I. Another warp issued 48 FADDs writing RZ, using two
distinct GPR sources in the selected bank, two in the opposite bank, or two
RZ sources. The contender read the clock every six FADDs. The clocks
immediately before HMMA and after MOV32I bracket the pair, and the three
start paddings sample different alignments. Each row pools both source
words and all paddings (60 launches per combination and gap).

| Contender | Gap 7, HMMA retained old input | Gap 8, retained old input | Median pair span, gap 7 / 8 |
|---|---:|---:|---:|
| Warp 4, same SMSP, same bank | 341/360 | 360/360 | 21 / 23 |
| Warp 4, same SMSP, opposite bank | 335/360 | 360/360 | 21 / 23 |
| Warp 4, same SMSP, RZ sources | 0/360 | 360/360 | 17 / 18 |
| Warp 1, different SMSP, same bank | 0/360 | 360/360 | 17 / 18 |
| Warp 1, different SMSP, opposite bank | 0/360 | 360/360 | 17 / 18 |
| Warp 1, different SMSP, RZ sources | 0/360 | 360/360 | 17 / 18 |

The contender span enclosed the victim span in all 4,320 alias launches.
At gap 7 with same-SMSP GPR traffic at least one internal contender clock
also fell inside every victim span. In those 720 launches the old-input
cases had a 21-clock median pair span and the replacement cases 17.
All 4,320 distinct-destination controls preserved the old input. Counts
use the whole 32-lane fragment; both cases verified the younger write.
Thus concurrent collection changed the outcome at the underscheduled gap
in the direction of *protecting* the old reader. The bracket includes
issue and scheduling delays and cannot locate the blocking stage. These
conditions do not establish a worst-case read-port grant bound.
[Probe](../../tests/asm_construct/probe_hmma_war_read_pressure.py) ·
[Joint value and clock histograms](data/hmma_war_read_pressure_5090.json.gz)

## Round 10 — Intervene after both fixed instructions

On the RTX 5090 (driver 615.71.10), a full issue-time reservation of RF reads,
bypass and RF writes predicts that younger unrelated traffic cannot reverse
two previously issued fixed instructions' effective write order or change a
previously issued reader's operand. We tested this prediction in a single warp.
Each on/off comparison used one cubin and the same instruction PCs. A parameter
set P0 before the window. Only the eight burst instructions consumed P0.
Each repetition ran both settings in shuffled order. The host checked all 32
lanes, an output of the burst, the settled values and the distinct-register
controls. The histograms exclude one warm-up per arm.

| Earlier pair | Immediately following burst | Observations with the dependent or aliased pair |
|---|---|---|
| Negated FSEL → LOP3.LUT, matching Ra slot | FSEL, two-source FADD, or SHFL | At programmed gap 4 the early word depended on register layout. Each layout gave the same word distribution with the burst on and off. At gap 5 all results included the correct negation. |
| HMMA reads C[2] or C[3], then MOV32I overwrites that word | FADD reading two distinct same-bank source registers, or SHFL in the loaded sweeps | At gap 7 the tensor used the overwrite (18.0); at gap 8 it used the original (16.0). Both parities agreed. |
| HMMA writes D[2] or D[3], then MOV32I writes the same word | Independent FFMA with reuse, or SHFL | At gap 21 the settled word was the HMMA's 17.0. At gap 22 it was the MOV's 2.0. The class-table gap of 24 also preserved the MOV. |

Across the eight datasets, active and inactive histograms of the selected
word agreed in every matched case with the burst immediately after the pair
(45,056 aliased/dependent launches), and with a CS2R inserted between pair
and burst (19,456). An equal number of independent/no-alias launches
checked the outputs. The gaps are encoded issue spacings, including NOP
padding above 7. The earlier instructions' issue timestamps and physical
RF access times are unobserved.

**A write-bank collision with an independent timing witness.** Before the
pair, issue twelve LDG.32 to separate registers in the target bank, reading
twelve distinct words from two explicitly warmed sectors. Sweep the nominal
padding after these loads. After the eight-instruction burst, take an
unconditional clock, then a clock waiting on the LDG scoreboard. Verify
all twelve load payloads. At WAW gap 22 with six cycles of padding, both
parities gave these exact timings in all 80 launches per arm and parity.
Times are relative to the common start immediately before the pair.

| Younger FFMA burst | Unconditional clock | Clock waiting on LDG | Settled aliased word |
|---|---:|---:|---:|
| Disabled, either destination bank | 37 | 42 | 2.0 |
| Enabled, opposite bank | 37 | 42 | 2.0 |
| Enabled, same bank | 37 | 46 | 2.0 |

This establishes that the suffix affected service on the LDG path. The
extra four clocks do not timestamp an individual load grant or prove that
a fixed writer was still awaiting its grant at that instant.

**Sensitivity to traffic before the pair.** Move the eight FADDs to
immediately before HMMA. At gap 7, on both C words and with either FADD
bank layout, enabling the burst changed the full-warp HMMA result from 18.0
to 16.0 (256/256 launches per arm). Adding a CS2R between the FADD burst
and HMMA removed that on/off difference in the preclock scan. This positive
control shows why a shift caused by a prefix or a concurrently executing
warp is insufficient to infer that a previously issued reservation moved.

This test found no reversal caused by younger traffic. A fixed physical
calendar, and an implementation with an admission-time service guarantee
plus ordered buffering and later bank arbitration, both permit this result.
The value tests detect an order or visibility change; both writes moving
later together leaves the same settled word. Short-gap races are diagnostic.
A counterexample there would constrain a claim about unconditional physical
scheduling; only a failure at a supported gap could challenge its correctness
guarantee.

[Probe](../../tests/asm_construct/probe_fixed_rf_reservation.py) ·
[Scalar RAW](data/fixed_reservation_raw_5090.json.gz) ·
[Tensor WAR](data/fixed_reservation_war_5090.json.gz) ·
[Clock after WAR prefix](data/fixed_reservation_preclock_5090.json.gz) ·
[Tensor WAW](data/fixed_reservation_waw_5090.json.gz) ·
[WAR with LDG backlog](data/fixed_reservation_war_loaded_5090.json.gz) ·
[WAW with LDG backlog](data/fixed_reservation_waw_loaded_5090.json.gz) ·
[WAR return phase](data/fixed_reservation_war_phase_5090.json.gz) ·
[WAW return phase](data/fixed_reservation_waw_phase_5090.json.gz).

To reproduce the write-bank collision and its adjacent WAW boundary:

```bash
python3 tests/asm_construct/probe_fixed_rf_reservation.py --kind waw \
    --words 2 3 --gaps 21 22 --traffic ffma --banks same opposite \
    --placements after --backlog --lead 6 --reps 80 --output /tmp/waw.json.gz
```

## Next discriminators

- Use scoreboarded MIO producers, whose completion can be observed through
  `smsp__mio2rf_writeback_active`, and collide their returned registers with a
  calibrated fixed-pipe write.  **Done for LDG.32 + FFMA; extend to other MIO
  producers.**
- Compare `.64`/`.128` destinations.  **Done for LDG; both banks are occupied
  and wider groups release the scoreboard later.  The internal word order is
  still unresolved.**
- Construct completion bursts with one scoreboard wait releasing several MIO
  results together, then sweep destination parity and width.  **Two adjacent
  LDG.32s are done; their naturally ordered returns do not collide.  A future
  version needs independently phase-controlled producers or separate warps.**
- Repeat the return-alignment experiment across two resident warps on one
  subcore.  **Done for LDG-vs-LDG, but NOP control shows only scheduler
  occupancy.  Done successfully for LDG-vs-FFMA: same-bank writeback conflict
  is subcore-local and crosses warp boundaries.**
- Round 6 reverses the roles for fixed RAW visibility. Absolute fixed RF
  commit time still requires an independently validated RF-only observer.
- Measure latency distributions, not only best-of slopes: a buffered collision
  may appear as a rare +1-cycle tail while leaving steady throughput intact.
- Probe source-read traffic and write completion together.  If collection and
  1W commit are independent, a saturated read stream should not move write latency; a
  shared crossbar/arbitration design may.


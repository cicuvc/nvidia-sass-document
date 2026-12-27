# CTA named barrier state on RTX 5090 (sm_120)

<!-- notes-status -->
**Status:** active
**Evidence:** sm80+sm90+sm120-silicon
**Tier confidence:** medium
**Last verified:** 2026-12-27
**Probe:** `tests/asm_construct/probe_b2r.py` and the linked probes below
**Open items:** Other targets' split behavior, reserved bits, issue stage and privileged restoration

## Conclusion

The CTA word counts arrival events and accumulates lane contributions.
Each warp retains its own result across barrier reuse. On RTX 5090 a
pending blocking arrival also constrains issue on sibling paths.
The A100 and H100 comparisons cover converged controls only.

[Probe](../../../tests/asm_construct/probe_b2r.py), 2026-12-27. One CTA per launch.
45 read cases × 20 launches passed all 991,860 per-thread word comparisons.
[Per-lane JSONL](../data/b2r/rtx5090.jsonl.gz) · [Run summary](../data/b2r/rtx5090.txt).
The three optional R2B launches faulted separately. These results apply to ordinary
compute kernels on this card. A [seven-case H100 cross-check](../../sm90/instr/b2r.md#h100-converged-controls)
also matched the converged controls. The split and timing probes below remain specific to sm_120.

```sh
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_b2r.py --repeat 20 --raw /tmp/b2r.jsonl --writes
```

Select the sm_120 device before running. Omit `--writes` to avoid intentional
fault tests. Each JSONL row records device, case, trial, read name and one
unsigned word per thread in threadIdx.x order. The terminal summary shows
distinct values, losing warp order. The checks use the full vectors.

## B2R Rd, id

For the live barriers sampled, this expression predicts the entire word.
`count` is the explicit BAR thread count (a multiple of 32 here), or zero
for the implicit whole CTA form.

```python
word = 0x80000000 | (mode << 28) | ((count // 32) << 20) | (acc << 8) | arrivals
```

| Bits seen varying | Interpretation | Discriminating observation |
|---|---|---|
| 31 | Set in live samples | Clear at entry and after completion |
| 29:28 | 0 SYNC/ARV, 1 POPC/SCAN, 2 AND, 3 OR | Same participants and count with different operations |
| 25:20 | Explicit count in warps | 128 gives 4, 1024 gives 32, implicit gives 0 |
| 17:8 | Accumulator | Live samples up to 992, including a 5-thread tail |
| 4:0 | Arrival events (one warp can contribute twice, see below) | 1 through 31, independent of warp ID in the permutations tested |

Bits 30, 27:26, 19:18 and 7:5 remained zero. These are observed ranges.
Field widths, reserved bits and the exact meaning of bit 31 remain open.
Completion clears the visible word, so the final increment is not directly sampled.
No persistent generation bit was visible on reuse.

* SYNC/ARV accumulate participating threads. A 37-thread CTA with the last
  five threads arriving first gave `80000501` in the observing warp.
* POPC and OR accumulate true threads. AND accumulates **false** threads.
  With 96 threads already waiting, 17 true, explicit count 128, POPC gave
  `90401103`, OR `b0401103`, AND `a0404f03` (79 false). Implicit POPC gave
  `90001103`. At 31 full warps of 32, all true, POPC gave `9203e01f`.
* ARV with CTA warps 2, 0, 3, 1 in that order gave
  `00000000 → 80402001 → 80404002 → 80406003 → 00000000` for every ID 0–15.
  Two live barriers 3 and 5 could each read `80402001`. Completing 3 left 5 intact.
* SCAN with PT and the same order gave intermediate words `90402001`,
  `90404002`, `90406003`, then zero. Each arriving warp could read its
  own exclusive prefix (0, 32, 64, 96 in arrival order) and execute a
  separate CTA sync **before** the next SCAN arrival. This establishes
  nonblocking behavior in this test.

## B2R.WARP and B2R.RESULT

The sampled WARP word matched the low 11 bits of RESULT. At entry both
were zero. After SYNC both held the participating thread count (including
37). After POPC both held the count, including 1024. After true OR or AND,
WARP gave `000007ff` and RESULT gave `ffffffff`. False gave zero for both.
The simultaneous RESULT predicate was set exactly when the result was
nonzero in these samples, including POPC 2. The SCAN series shows per-warp
results. A later SYNC overwrites them. No membership bitmap is established.

### Nonblocking result writes

The `--returns` [probe](../../../tests/asm_construct/probe_b2r.py) seeds
both warps with a POPC result of 13. W0 contributes 32 lanes and W1
contributes five, with an explicit target of 64. Each launch checks
both the live and cleared BAR word to verify the delay windows.
One RTX 5090 launch per case on 2026-12-27 matched all 444
[per-thread words](../data/b2r/returns.jsonl.gz).

| Operation | Live ID 3 | Early W0, W1 | After completion W0, W1 |
|---|---|---|---|
| ARV | `80202001` | 13, 13 | 13, 37 |
| SCAN with lanes 13–36 true | `90201301` | 0, 13 | 0, 19 |

Both WARP and RESULT gave these values. The earlier ARV sender retained
its old result while the completing sender obtained the full lane count.
SCAN wrote the exclusive count of true lanes, including a negated input
predicate. A later CTA sync would overwrite these distinctions.

## Controls and limitations

The ARV sequence uses a different named barrier before and after each read.
This orders the CTA snapshots but also sets the WARP result to the CTA size.
SCAN reads WARP and RESULT before that sync. Blocking tests delay one observer
warp by 128 NOPs, read the live word, then join the same barrier. Other warps
read after release. The delay is a timing assumption. A missed observation
window fails the expected word check. All comparisons include every live lane.
B2R writes SB0, STG waits on SB0 and claims SB1 for its source, and a NOP
waits on SB1 before R6 reuse.

The dump allows CS and TRAP. After `BAR.SYNC 0`, writing zero from R7 with
`R2B 0, R7`, `R2B.WARP 0, R7` or `@!PT R2B 0, R7` gave CUDA 715 in separate
CS processes. This does not identify the cause or demonstrate write semantics.
The WARP write format has a barrier ID even though the WARP read lacks one.
Treat restoration and any privilege requirement as open questions.

## A100 cross-check (sm_80)

On an A100-SXM4-40GB with driver 535.247.01, the same 45 read cases
passed five launches each (247,965 [per-thread words](../../sm80/data/b2r/a100.jsonl.gz)).
This includes nonzero barrier IDs, partial-warp participation, the 1024-thread
case, reductions and SCAN in the forced warp order 2, 0, 3, 1. The probe
supports `--arch sm80 --repeat 5 --writes`. We assembled locally and ran
the cubins remotely. All 45 read cubins matched the probe output byte for byte.

For GA100 the probe uses a direct constant-bank argument at byte offset
0x160. Driver 535 also needs the legacy barrier count in the executable
section's sh_flags. With only EIATTR_NUM_BARRIERS, even the BAR.SYNC 3
control faulted with 715. Setting the legacy count to 16 fixed that control
without changing code. R2B still faulted, including with barrier ID 0.
This compatibility adjustment is local to the probe.

In separate processes, `R2B 0, R7` (R7 zero), `R2B.WARP 0, R7` and
`@!PT R2B 0, R7` all faulted with 715, both with readback and in kernels
without global memory operations. A further [native cubin control](../../sm80/data/b2r/native.txt)
used CUDA 12.1 ptxas targeting sm_80 with `bar.sync 0; pmevent 0; ret;`.
We replaced only the 16-byte PMTRIG slot with the words in the log and
launched one warp. NOP, B2R RZ, 0 and B2R.WARP RZ passed. Both R2B modes
using RZ and predicated-off R2B (`off`) gave 715. Ordinary compute launches
therefore do not establish any working restore path on either card.

## Split arrivals on sm_120

On RTX 5090, ARRIVED counts **arrival events**. A single physical warp
can increment it twice, even at the same static ARV instruction. For
ARV/SYNC, ACC counts participating lanes. COUNT is the explicit target
in units of 32 threads. With converged full warps, arrivals and physical
warps coincide. Divergence separates the two.

```sh
timeout 60 python3 tests/asm_construct/probe_b2r.py --split --repeat 20 --raw /tmp/split.jsonl
```

[Summary](../data/b2r/split.txt) · [Per-lane data](../data/b2r/split.jsonl.gz).
32 cases × 20 launches, 184,320 word comparisons. Splits were 1+31, 5+27,
16+16 and 31+1. These deliberately divergent SASS experiments test observed
hardware behavior. They are unsuitable as a general synchronization idiom.
The A100 cross-check above covered the original converged cases only.

### Nonblocking arrival

With three warps and `BAR.ARV 3, 96`, a separate `BAR.SYNC 2` orders
snapshots before and after each group. W2 only observes barrier 3.

| Contribution | B2R 3 after the event | ARRIVED | ACC |
|---|---|---:|---:|
| W0 lanes 0–4 | `80300501` | 1 | 5 |
| W0 lanes 5–31 | `80302002` | 2 | 32 |
| W1 all lanes | `00000000` | reset | reset |

Thus 64 participating threads completed a nominal 96-thread barrier.
Complementary guards and actual branches gave identical results. The
single-PC control diverged via a branch over a NOP, executed one static
ARV on both paths before BSYNC, then read `80302002`. SCAN with PT gave
the same staged counts and mode 1. Separate single-arrival tests with
5 lanes in a 128-thread CTA gave `80200501` and `80300501` for counts 64
and 96. Counts 65, 95 and 127 each faulted with CUDA 715.

### Blocking arrival

A divergent W0 hits one static `BAR.SYNC 3, 64`. W1 delays, reads the word
and contributes `BAR.ARV 3, 64`, then repeats. For the 5+27 split the
fall-through 27 lanes arrived first (`80201b01`). Only after the first
release did the other five arrive (`80200501`). Both snapshots have
ARRIVED=1 in **different rounds**. The delays are timing assumptions.
An exploratory SYNC with target 96 and only one helper arrival timed
out after 8 seconds. Do not rely on a waiting group's sibling for release.

The guard-only SYNC control uses two distinct SYNC sites and one full
helper warp per round. For 5 then 27 lanes, RESULT was 37 then 59.
With implicit count the live words were `80000501` and `80001b01`, with
the same results. This independently distinguishes the arrival threshold
from the number of threads represented in the accumulator.

### Timing the two groups at one static SYNC

[Clock probe](../../../tests/asm_construct/probe_b2r_split_timing.py) and
[all samples](../data/b2r/split_timing.csv). RTX 5090, 20 launches at each
of 64, 128 and 512 helper NOPs for each of three modes. Run under a timeout
as the helper uses a timing window.

W0 branches over one NOP. Both paths execute the same clock, BAR, clock,
B2R.RESULT, scoreboard wait and clock sequence **before** BSYNC B0.
W1 skips this region, samples barrier 3 and timestamps immediately before
each of two BAR.ARV contributions. Only W1's snapshots are used. Times
are SR_CLOCKLO differences within one CTA, relative to W0's first clock.
The marker positions include instruction scheduling and readout overhead.

For plain SYNC with 128 NOPs, trial 0 gave these cycles.

| W0 lanes | Before SYNC | W1 B2R | Before W1 ARV | After SYNC | After result wait | RESULT |
|---|---:|---|---:|---:|---:|---:|
| 5–31 | 0 | 80201b01 | 1701 | 1739 | 1800 | 59 |
| 0–4 | 1829 | 80200501 | 3440 | 3478 | 3539 | 37 |

The two results are 27+32 and 5+32. The second group did not reach even
its pre-BAR clock until after the first release. Its pre-BAR clock moved
from 997–998 to 6821–6822 when the helper delay grew from 64 to 512 NOPs.
For ARV the second group reached that clock by cycle 159, before any
helper contribution. With SYNC.DEFER_BLOCKING the first post-BAR clock
was at 26 but the clock after the result wait still tracked the helper.
That experiment includes a result consumer and does not locate the
blocking point in an arbitrary deferred instruction stream.

This establishes serialization for this control flow. It does not
distinguish an SM scheduler warp stall from a restriction on dispatch
of the sibling group, or establish identical behavior on other chips.

### Explicit count alignment on RTX 5090

The immediate Sc field [53:42] preserves all 12 bits. Decoding the emitted
SYNC words recovered 64, 65, 95 and 96 exactly. In a 128-thread CTA, W0
and W1 executed guarded SYNC for 64, 65 or 95, with W2 also participating
for 96. Both immediate and uniform GPR counts gave 64 and 96 on the
participating lanes for the aligned controls. Both 65 and 95 raised CUDA
715 in both forms. Each test ran in a fresh process. Thus the observed
COUNT field represents aligned targets in warp units. Silently flooring
an arbitrary count to a multiple of 32 would not reproduce these results.
Implicit SYNC (zero count) is a separate case.

### Explicit YIELD following BAR.SYNC.DEFER_BLOCKING

[Probe](../../../tests/asm_construct/probe_b2r_yield.py) ·
[RTX 5090 samples](../data/b2r/yield.csv.gz). 49 configurations × 20 launches,
two CSV rows per launch. The split and helper are as above. The scheduler
bracket's final yield field stays at 1. The instruction under test is an
explicit `YIELD;[7:7:{}:5:1]` or a matched NOP. BAR uses `[7:7:{}:stall:1]`.
The first clock precedes BAR, the second follows the YIELD/NOP slot, and
the third follows the RESULT scoreboard wait. W1 timestamps immediately
before each ARV. All timestamps are relative to W0's first pre-BAR marker.
In the bare control the reference clock moves before divergence and the
per-group pre-BAR column is empty.

With 128 helper NOPs, the first helper marker was around cycle 1720.
Observed cycles for the 5-lane group's pre-BAR marker follow.

| Mode and next instruction | BAR stall | Second group pre-BAR | RESULT for 27 / 5 lanes |
|---|---:|---:|---|
| DEFER + NOP | 5 | 1845–1846 | 59 / 37 |
| DEFER + YIELD | 1 | 67 | 37 / 37 |
| DEFER + YIELD | 5 | 70 | 37 / 37 |
| DEFER + YIELD | 6 | 1810–1811 | 37 / 37 |

For immediate YIELD, stalls 1–5 permitted early execution of the sibling
clock, 6 and 13 did not. With stall 1, inserting one stall-1 NOP kept
the effect, two or four lost it. Plain SYNC did not show early sibling
execution. These boundaries refer to this instruction sequence. The dump
lists MIN_WAIT_NEEDED=6 for this BAR class. Shorter controls are exploratory.

**The second arrival remained pending across the first sample.** W1 saw
`80201b01` then `80200501` in every SYNC and deferred case, including the
bare control where the branch target was BAR itself. ARV instead showed
zero before the first helper contribution. A pre-BAR timestamp establishes
execution progress but cannot establish that the BAR reached the CTA counter.

With YIELD ahead of RESULT, the mask-first control measured MACTIVE
`ffffffff` before B2R.RESULT and all lanes obtained 37. With NOP the
masks were `ffffffe0` and `0000001f`. Moving YIELD after the result wait
retained 59 and 37 even though the subsequent mask was full. This is
consistent with both groups sharing the latest warp result after rejoining.
The probes do not identify which internal queue holds the second arrival.

```sh
timeout 60 python3 tests/asm_construct/probe_b2r_yield.py > yield.csv
```

### Can a sibling use a different barrier ID?

[Probe](../../../tests/asm_construct/probe_b2r_two_ids.py) ·
[RTX 5090 CSV](../data/b2r/two_ids.csv.gz), 56 configurations × 20 launches.
W0's fall-through group G0 (lanes 5–31) targets ID 3 and G1 (lanes 0–4)
targets ID 4, both with count 64. W1 samples both words before each of its
two ARVs. We also swapped IDs and reversed W1's arrival order. The snapshots
are sequential reads with W1 delaying its contribution until both finish.

Both a common BAR PC with per-group R8 and separate immediate BAR PCs gave
the same ordering. With SYNC.DEFER_BLOCKING, stall 1 and explicit YIELD,
G1 can execute independent instructions early. Its contribution to ID 4
is still absent until G0's ID 3 completes.

| W1 sample | ID 3 | ID 4 |
|---|---|---|
| Before either helper arrival | `80201b01` | `00000000` |
| After W1 arrives at 3 first | `00000000` | `80200501` |
| After W1 arrives at 4 first (separate run) | `80201b01` | `80202001` |
| After both helpers and CTA sync on ID 2 | `00000000` | `00000000` |

In the reverse case ID 4 holds exactly W1's 32 threads while ID 3 is
pending. G1's five would already have completed ID 4 had they arrived too.

| G0 | G1 | ID 4 before W1 contributes |
|---|---|---|
| SYNC.DEFER_BLOCKING | SYNC.DEFER_BLOCKING | `00000000` |
| SYNC.DEFER_BLOCKING | ARV | `00000000` |
| ARV | SYNC.DEFER_BLOCKING | `80200501` |
| ARV | ARV | `80200501` |

The bracketed variant inserts six G1 clock reads before BAR and one
immediately after, before its YIELD. With both deferred and 128 helper
NOPs, G1's first and last pre-BAR clocks were 67 and 199–201 cycles after
G0's marker. W1's first ARV marker was 1816–1817. G1's first post-BAR clock
was 1856–1857. Changing only G0 to ARV put that clock at 147–216.
The bare variant branches directly to G1's BAR and confirms the snapshots.
The probe checks helper delays of 64, 128 and 512 NOPs. The stall-1
schedule is exploratory, below the dump's MIN_WAIT_NEEDED of 6.

This supports a per-warp ordering constraint while a blocking arrival is
pending. The mixed ARV test matters because a later nonblocking contribution
is delayed too. A single hardware slot, a BAR issue interlock, and other
implementation details cannot be distinguished solely from these reads.
At separate immediate PCs with both operations deferred and early YIELD,
MACTIVE remained split (`ffffffe0` and `0000001f`) yet both RESULT reads
returned 37 after the second release. The common-PC variant measured full
masks. This supports shared result state even without reconvergence.

```sh
timeout 60 python3 tests/asm_construct/probe_b2r_two_ids.py > two_ids.csv
```

### Localizing the sibling wait

[Probe](../../../tests/asm_construct/probe_b2r_interlock.py) ·
[RTX 5090 data](../data/b2r/interlock.csv.gz). 25 X forms, 136 configurations,
20 launches each. G0 (27 lanes) executes either BAR.SYNC.DEFER_BLOCKING
or BAR.ARV on ID 3 followed by explicit YIELD. Both modes leave ID 3
active. Only the first creates a blocking obligation for W0. As above,
stall 1 on G0 is an experimental schedule below MIN_WAIT_NEEDED.

G1 (5 lanes) runs CS2R, X, independent CS2R, MOV with any required req,
then a third CS2R. The capture MOV reads X's result when there is one.
G1 contributes to ID 4 either at X or after the markers. W1 samples both
barriers and timestamps immediately before its respective ARVs. All
cycle values use G0's pre-BAR clock as origin. The W1 timestamp precedes
release and does not measure the release itself.

| G1 progress before W1's first ARV | G0 pending | G0 ARV control |
|---|---:|---:|
| Both post-X clocks early | 260 | 1360 |
| Both post-X clocks late | 1100 | 0 |
| Only the dependent clock late | 0 | 0 |

With G0 pending, MOV, IADD3, FFMA, UIADD3 and CS2R advanced early.
UMOV, NOP, S2R, BMOV, B2R (both IDs, WARP, RESULT), MUFU, SHFL, LDC,
LDS, LDG and BAR.ARV waited. Even @!PT NOP, @!PT BAR.ARV and BAR.ARV
guarded by a dynamic false predicate waited. Immediate and register
barrier IDs agreed, with or without a read scoreboard on the register.

**Issue timing.** At 128 helper NOPs, each of BAR.ARV, @!PT BAR.ARV,
NOP, B2R on ID 3 and S2R SR_CLOCKLO produced the following deltas, in
cycles from W1's pre-ARV marker to G1's independent post-X marker.

| X stall | 1 | 5 | 8 | 13 |
|---|---:|---:|---:|---:|
| Post-X minus helper | 40 | 43 | 46 | 51 |

Each delta held in all 20 trials per cell. S2R's own clock value was
helper + 38 in 100/100 pending samples including the longer delay.
The spacing after X still contributes after the long wait. For LDG with
stall 8 and 128 helper NOPs, the median independent clock was 1825 and
the median consumer clock was 2206.5. The load's data wait is separable
from the barrier wait. B2R on ID 3 saw zero in 100/100 pending samples
and 0x80201b01 in 100/100 ARV controls.

The observations favor a warp-level issue check selected by instruction
form. They weaken the earlier single-slot explanation as the sole cause.
Even an instruction that submits no request can wait. The [existing
whole-warp PC samples](../bar_defer_blocking_zh.md) agree for the 14
overlapping cases, including NOP and S2R at X and MOV and CS2R at the
later NOP. Those samples are from a separate experiment. We did not
collect new PC samples on split groups. The exact physical stage, any
pre-issue buffering, and the number of outstanding slots remain unknown.

```sh
timeout 60 python3 tests/asm_construct/probe_b2r_interlock.py > interlock.csv
```

### Observing the reset between G0 and G1

[Probe](../../../tests/asm_construct/probe_b2r_turnover.py) · [RTX 5090 samples](../data/b2r/turnover.csv.gz).
W0's 27 and 5 lanes take the same deferred SYNC 3,64 with stall 1 and
explicit YIELD. W1 contributes two ARVs. W2 never contributes to ID 3.
It records 48 clock/B2R pairs in registers before any stores. The serial
variant waits for each B2R before the next clock. The pipelined variant
rotates over six scoreboards and waits at the end.

Without extra W0 instructions, W2 saw `80201b01 → 00000000 → 80200501`
in 60/60 pipelined and 37/60 serial launches. The other 23 serial traces
skipped the zero sample. In serial trial 0 with helper delay 128 the
pre-read clocks for samples 10, 11 and 12 were −22, +11 and +44 cycles
relative to W1's pre-ARV clock. These clocks are markers, not transition
times. Pipelined reads can remain in flight across the release. Adding
eight NOPs before the shared W0 BAR lengthened the observed zero run
(typically 3–4 serial samples). Two of these 120 gap controls started
sampling too late to capture the full sequence.

Across all 360 launches, W1 read zero immediately after its first ARV
and `80200501` before the second. W1's result reads returned 59 and 37.
W0's two final reads both gave 37. In 120 separate instrumented launches
the common W0 site additionally read RESULT, WARP and ID 3 before BAR.
G1 saw **59, 59, 0** every time. The reads themselves force a wait on
G0 and postpone G1's contribution. They establish visibility before the
next arrival, not the contents of W0's result storage while G1 is pending.
The snapshots do not identify the precise cycle of issue grant.

```sh
timeout 60 python3 tests/asm_construct/probe_b2r_turnover.py > turnover.csv
```

### Per-warp POPC result retention across ID reuse

[Probe](../../../tests/asm_construct/probe_b2r_retention.py) ·
[RTX 5090 results](../data/b2r/retention.csv.gz). 12 cases × 20 launches,
268,800 per-thread comparisons. CSV columns w0–w3 show lane zero after
checking every lane. Only the tested BAR.RED.POPC operations touch the
barriers. Each stage uses fresh global flag words, one per warp, and
strong GPU-scope stores and polling loads. SHFL broadcasts lane zero's
poll result to keep each warp converged.

W0/W1 reduced on ID 3 and W2/W3 on ID 4. The next table shows the
observed WARP and RESULT values. The basic and mixed sequences start from
the same first stage in separate launches.

| Completed POPC | W0 | W1 | W2 | W3 |
|---|---:|---:|---:|---:|
| First stage | 17 | 17 | 43 | 43 |
| Basic reuse of 4 by W0/W1 | 29 | 29 | 43 | 43 |
| Mixed reuse of 4 by W0/W2 | 29 | 17 | 29 | 43 |
| Then W0 alone reuses 4 with count 32 | 11 | 17 | 29 | 43 |

Both ID words were zero at every completed snapshot. The unread control
omitted all first-stage B2R reads and still gave 29, 29, 43, 43. In the
active control, W1 withheld its second-stage arrival until W2 and W3
each saw the live ID 4 word 0x90201d01 and captured WARP and RESULT.
Both observers read 43 in both modes. The live CSV rows for W0 and W1
are zero placeholders. Swapping IDs and changing the three reduction
counts to 43, 17 and 53 in separate controls preserved the pattern.

Thus one ID can have three surviving POPC results from different rounds
on different warps. Neither first readout nor the continued existence of
a live CTA barrier is required for retention. This establishes per-warp
observable state without resolving its physical storage or what a
participating warp can read during its own pending wait.

```sh
timeout 30 python3 tests/asm_construct/probe_b2r_retention.py > retention.csv
```

# Physical register assignment on sm_120

The allocator consumes a selected `Kernel` after PHI elimination. The instruction
order is fixed at this point. Run it again after changing an instruction,
moving it, or changing a hard binding. `compile_kernel` does this and regenerates
all SASS controls before assembling a cubin.

```python
from pathlib import Path

from sassllvm.allocation import allocate
from sassllvm.allocation_banks import evaluate_banks
from sassllvm.compiler import select_ir
from sassllvm.pipeline import compile_kernel

kernel = select_ir(Path("llvm-sass/examples/vadd.ll").read_bytes())
options = dict(max_regs=16, reserved={"R": (0, 1)}, bank_aware=True,
               rematerialize=True, spill=True)
allocation = allocate(kernel, **options)
print(allocation.bindings, allocation.pressure, allocation.usage)
image = compile_kernel(kernel, **options)
banks = evaluate_banks(image.machine)
print(banks.conflicts, banks.hot_conflicts)
```

For a full build use `image.allocation` directly. The example calls both entry
points to illustrate where to inspect assignment separately from scheduling.

## Hard constraints

| File | Allocatable range | Legal widths in words |
| --- | --- | --- |
| Per-thread GPR | R0–R253 | 1, 2, 4 |
| Warp-uniform GPR | UR0–UR79 | 1, 2, 4 |
| Predicate | P0–P6 | 1 |

Pairs and quadruples use consecutive words, with the first number a multiple
of the width. R254 is excluded to respect the restricted destination window
of instructions such as LDG. RZ, URZ and PT are literal operands.

- `pins={"v17": 8}` binds the virtual register's first word to number 8 in
  its own file. Two disjoint live ranges may share a pin.
- `reserved={"R": (0, 3), "P": (5,)}` removes individual words for the
  whole kernel. A group overlapping any of these words is unavailable.
- `max_regs=16` permits GPR numbers 0 through 15. The default is 254.
  The assembler represents a rounded allocation with register headroom
  in the cubin, so this limit describes the physical names the pass may use.
- The caller's constraints are merged with all LLVM-authored constraints.
  Conflicting assignments fail. Neither bank balancing nor pressure
  splitting can move a pin or allocate a reserved word.

## Zero pairs and PHI copies

Use `select_ir(source, zero_pairs=True)`, `compile_ir(source, zero_pairs=True)`
or `--zero-pairs` to select `CS2R` from `SRZ` for an all-zero i64 literal
or a two- or four-word pack of zero literals. The test uses the exact bit
pattern. Negative floating-point zero and mixed packs keep their original
lowering. Each pair starts at an even GPR within an aligned tuple.

The selected seed has origin `ZERO_TUPLE`. Its PHI transfers stay visible
to the allocator, including the latch and exit views. When rendering the
assigned registers, identical copies disappear as usual. A remaining PHI
copy from an unchanged seed in the same block can clear its destination
directly. This expansion keeps the copy's site ID. Retaining a site for
explicit operand reuse preserves the original moves. The proof ends at a
redefinition or block boundary, so the first iteration's zero cannot
replace an updated accumulator on a backedge.

The [four-warp comparison](../experiments/sm120_schedule/bf16-zero-pairs-results.md)
includes actual SASS and examples with hard tile bindings. Open or replay
an edit session with the same selection options used for the initial build.

## Loop PHI saves

Use `--phi-split`, `compile_ir(..., phi_split=True)` or
`compile_kernel(..., phi_split=True)` for a bounded search over PHI copies.
It is off by default. Each candidate needs a physical assignment, controls
and verified cubin. The lower-level `allocate` function colors a single
layout. Inspect `image.allocation.phi_splits` to see the chosen saves and
`image.allocation.kernel` to see the rewritten ranges.

Consider a ring buffer with two PHIs. On the backedge, the next read slot
comes from an update and the next write slot takes the old read slot.
Their normal incoming snapshots preserve parallel-copy semantics, including
on the first iteration. If the update defines a new read slot before the
last use of the old one, a single register cannot hold both. Once the
current write slot dies, the allocator can try this layout.

~~~text
read  = read.in                   A
write = write.in                  B
... last use of write ...
saved = read                      B <- A
next = update(...)                A
... remaining reads use saved ...
read.in  = next                   A <- A
write.in = saved                  B <- B
~~~

The [pass](phi_split.py) inserts a fresh full-width copy. It redirects
all uses after the update and leaves the update's own inputs intact.
All original instructions retain their order. Earlier saves can overlap
the original value until its last use. The allocator keeps those two
ranges separate during copy alias analysis, prefers the PHI transfers
during coalescing, and may recolor the affected scalar chains together.
Every equality remains optional until the final bindings are known.
The normal whole-copy renderer drops identities.

The proof covers self-loops and straight-line paths from a header to a
latch. Each block before the latch must have one successor and each block
after the header one predecessor. The two old values need unique definitions
in the header and all their uses must be inside the loop. The first PHI
must have a pure unconditional update, an unpinned old value and one
outgoing PHI transfer of that value. Additional arithmetic users are
allowed. GPR widths 1, 2 and 4 use the same rule. Ties, early-clobber
updates, simultaneous swaps and protected sites keep their original
transfers. Placement stays in the update block and stops at the last
non-arithmetic or locked site. It never moves a load, barrier, MMA or branch.

For each loop the compiler tries saving all eligible values just before
their updates, in existing stall gaps, or as early as the previous values
allow. Failed groups are halved and retried. The entire kernel gets at
most 12 extra trials per order. A trial must shrink the loop and reduce
physical PHI transfer slots or the local frame. It cannot raise the loop
stall sum, kernel instruction count or register usage, introduce new
spills or rematerializations, or raise peak pressure. A smaller frame
can bring previously spilled words back into the GPR pressure count.
Among qualifying layouts the search prefers a smaller frame, fewer
transfers, fewer encoded stalls, fewer issues and lower read-bank and
optional writeback costs, in that order. Stalls are static estimates.
If the original layout fails for GPR pressure, the search may recover
a legal coloring under the same constraints. Failure preserves the
original diagnostic.

Use [agent edits](EDITING.md#placing-phi-saves) or
`compile_kernel(k, phi_saves={header_id: before_id})` to fix a location.
An explicit placement bypasses the profitability test and still goes
through the same eligibility, pin, allocation, reuse and timing checks.

The [rotating tuple tests](../tests/sassllvm/test_phi_split.py) demonstrate
the pressure fallback. A single recurrence fits in 6, 9 or 15 GPRs for
widths 1, 2 or 4. At those limits the original layout needs 8, 8 or 16
bytes of spill space respectively. Three independent scalar recurrences
fit in 12 GPRs when the search tries all three saves together.
The [GPU stress test](../tests/sassllvm/test_phi_split_stress.py) mixes
register windows, pinned and reserved words, one or two loop blocks,
reuse, scoreboards, and pressure relief. Run it with both
`SASSLLVM_GPU=1` and `SASSLLVM_STRESS=1`.

## Uniform argument selection

Use `compile_ir(source, uniform=True)` or the CLI's `--uniform` to try
moving immutable 4- and 8-byte arguments to URs. For a custom pipeline,
call `uniform.select_uniforms(kernel, pins=..., reserved=..., locked=...,
required_reuse=...)` after immediate folding and before ordering or opening
an edit session.

The pass requires a unique unconditional LDC definition and all uses in
the entry block before any branch. It skips an entry with a backedge.
A pin on the argument, an inline use, a tied operand, a protected issue site
or an incompatible consumer prevents the entire promotion. The assembler
checks candidate forms with distinct physical words for every operand.
Each retained form must read and write exactly the declared words.
The pass keeps original virtual names and site IDs, so the editor can
report the resulting register files and remaining legal choices.

An IMAD.WIDE form with a UR base consumes the field otherwise used by an
immediate multiplier. The pass uses a shared MOV32I for each distinct
stride. This can cut pressure and read conflicts, but the extra live
stride can increase pressure under some orders. For the 32-bit map in
`test_uniform.py`, adding a scalar parameter to a loaded element lowers
the default order's GPR peak from six to four words. The pass is opt-in.
Always measure the final order and allocation for the intended workload.

## Liveness and coloring

`allocation_analysis.live_out(kernel)` computes a backward CFG fixed point
and maps each block ID to its set of live-out virtual names before resolving
ties. Empty blocks, backedges, multiple definitions and
read-modify-write operands are supported. Each definition interferes with
the values live past it and with every other simultaneous output, including
dead ones. Early-clobber outputs also conflict with inputs. A last-use input
can normally share its physical words with the next output.

`tie_roots(kernel)` returns the representative of every virtual register.
A destructive tie imposes equal bases on compatible classes. Liveness uses
the original names so that a tied input still needed after the overwrite
raises `LiveConflict`. The selector can give such an instruction a private
input copy.

`allocation.py` uses bit masks of legal bases and starts with the fewest
available choices, breaking ties by weighted interference degree and name.
It tries bounded eviction of colored neighbors if an aligned group gets
blocked, starting with short chains. If the search budget runs out, the
pass can retry with low-degree vertices first and with the packing order
reversed. These bounded heuristics can miss a feasible coloring. When
coloring succeeds, the pass checks every domain and interference edge independently before
returning. An explicit identity copy is removed only if both values can
occupy a common safe group. Bank balancing keeps the coalesced values
together.

When a two- or four-word GPR PHI still needs a copy, the allocator tries
one additional coloring. It contracts compatible PHI transfers in the
original interference graph, intersecting their legal bases and checking
every member for overlap. This lets several tuples exchange positions in
one pass. The retry uses the first solution's register limit and cannot
request spills. It must eliminate both PHI words and total full-width copy
words to replace the original solution. The usual bank pass and independent
checks then apply to the chosen coloring.

`AllocationError` reports invalid operands or constraints. Its subclasses
`LiveConflict` and `RegisterPressureError` identify a conflicting pair or
the file and values involved in an allocation failure. `pressure` reports
the maximum simultaneous requirement in words for each file after splitting.
`peak_at` gives one witness instruction or block. `usage` is the highest
assigned word number plus one. Alignment, pins and holes can make it larger
than the peak.

## Equal-value copies

A source and a copy can remain live together when they hold identical
bits. For example, `tmp = MOV src` followed by an addition of `src` and
`tmp` needs only one physical input. The allocator checks full-register
copy templates and follows copy chains inside one block. A redefinition,
a tie or a read before definition breaks the proof. Conflicting pins
partition the chain into distinct groups. When sharing would extend a
pinned lifetime over another required location, the pass retries ordinary
coloring with explicit moves.

`copy_aliases` maps each grouped full-width copy to its representative.
`coalesced` lists the identity moves actually removed, including ordinary
copies whose live ranges merely touch. The distinction matters in PHI
transfers. A predecessor first snapshots all inputs, and the successor
reads the saved values before reusing their words. A regression executes
the emitted register moves through five loop backedges for all 24
permutations of four PHIs.

There are two ways to share PHI snapshots across blocks. When two
successors have exactly the same predecessors and each predecessor
copies the same immutable source to both PHIs, one incoming location
suffices. At a loop latch every read of the old snapshots must precede
the first new snapshot. A source can join the group only if its own
definition also follows all the old reads. The full predecessor check
prevents merging two PHIs that agree only along the bypass edge.

The other case is a conditional latch with a separate exit. For example,
the [BF16 HGEMM](../llvm-sass/examples/bf16_hgemm.ll) latch saves the HMMA
result for the next iteration. The exit uses the same result as two aligned
pairs. Both names can be live at the branch and still hold identical bits.
[The allocator](allocation_phi.py) checks for one snapshot per predecessor
and one header read, then follows immutable copies, WORD extractions,
single-input exit PHIs and ordered PACKs. Each destination word must map
to its original position in the result. The exit must have the latch as
its sole predecessor. The result and its accepted views must be defined
once and used only in the latch and exit.

When the header is the latch, the previous snapshot must be consumed
before the result is defined. The old accumulator remains a distinct live
range. Normal interference checks decide whether HMMA can reuse it for
the output. A late use or an early-clobber operand can require separate
storage. The proof runs on the current instruction order, including after
pressure rewrites. Incompatible word pins retain their moves, and ordinary
coloring remains available if keeping the full tuple live costs too much.

When two hard pins overlap, the allocator first checks whether a proven
copy or tuple equality permits that overlap. If unrelated values still
need to spill, it keeps the required aliases and protects their copy
sources during splitting. Rewriting a common PHI source as two independent
reloads would lose the equality proof. Locked copies, modified inputs
and unequal predecessor snapshots still conflict at the same address.

## Packing and extracting vector words

`Inst.word_copies` describes a pure PACK or WORD as one record per MOV.
Each record holds the destination operand index, destination word, source
operand index and source word, all numbered from zero. The renderer checks
the template and drops only moves between identical physical words.

The allocator first tries to make single-definition scalars aliases of their
corresponding tuple lanes. The local proof excludes ties and reads before
definition. Each group occupies its full
aligned width from the first live member to the last. A pin on a scalar also
constrains the tuple base. For example, pinning word 3 of a quadruple to R11
sets its base to R8. Scalar assembly of an independent pair or quadruple can
therefore use only two or four registers and emit no packing MOVs.

Before splitting, a scalar can also enter a PACK from its only predecessor.
The scalar must have exactly one definition and the PACK must be its only
use. A join with multiple incoming edges, a tied operand or an intervening
copy prevents this extension. If the placement fails, spill selection uses
the block-local preferences.

If separate input and output tuples do not fit, `allocation_pack.py`
checks whether each output can overwrite the corresponding input word
at its final read. Both tuples must be complete, unpinned and the same
width. Every use of the old tuple must extract one of its words. A
single-output operation without early clobber must consume that word
for the last time and define its replacement. A later read of the old
scalar, a permutation or another whole-tuple user prevents the overwrite.
For instance, a 128-bit load, four independent integer adds and a 128-bit
store can share a single aligned group in a six-GPR window. Two additional
words hold the store address.

If a pair is assembled from two scalar extracts of one quadruple in
the original order, it can share words 0–1 or 2–3 of that quadruple.
For example, two STG.64 instructions can consume both halves of an HMMA
result directly. A permutation, a misaligned pair or a locked MOV breaks
this proof. When a spill may separate the extracts from the PACK, the
allocator first estimates pressure with the ordinary lane aliases and
then checks whether the whole chain survived the rewrite.

If a wider lifetime makes the assignment infeasible, the pass retries
while grouping only PACK outputs, then tries ordinary values before
attempting spills. It reconsiders grouping after live-range splitting so
that a fresh reload can occupy its final tuple lane. Any remaining PACK keeps its
unrelated inputs disjoint from its output. A locked template keeps every
original part. `word_aliases` records successful groupings as
`member -> (tuple, first_word)`. Every entry points directly to the
complete group. An in-place output tuple has offset zero. Sharing
storage permits different values at different times. `coalesced_words`
maps each affected instruction ID
to the original zero-based parts removed, including incidental identities
that only became apparent after coloring. If changing banks restores extra
MOVs, the allocator retries once with their operands fixed. Independent
instructions can then benefit from bank balancing without losing the moves
already eliminated.

## Read banks and operand reuse

`bank_aware=True` is the default. `allocation_balance.py` imports the
physical SASS with the assembler's instruction catalog so that every word
of an expanded machine instruction is counted. It tries scalar parity
changes and, where needed, exchanges two colors on an interference
component. The search respects tuple alignment, the original rounded
register allocation, and the caller's register limit. Each physical
word indexes all of its current owners, including every word of a tuple.
Only interfering owners block a move.

The first search treats the initial reuse hits as fixed. It prefers
different banks for an A-B-A sequence of reads in one collector slot.
For optional reuse, `allocation_collectors.py` then revisits the rows
where changing parity could gain or lose a hit. It tracks the last eight
main-collector reads in each of Ra, Rb and Rc. A scalar A can survive
multiple intervening reads if all of them use the opposite bank.
Predication, flow boundaries and writes to A break the chain. A wide
access displaces both banks of its slot. For a broadcast the search
keeps the initial hit estimate, since a hit on one slot alone does
not eliminate the read. The model distinguishes saving the first read
cycle from removing a bank conflict.

This second search scores at most 16 candidate moves per scalar per
sweep. A free word comes first. In full windows it tries exchanges
starting near each scalar's own register number. Both searches use
at most four sweeps. The history and search limits apply to heuristics
only. Mandatory requests use the complete analysis below.

A proposal goes through a fresh physical rendering and reuse plan. A
feasible mandatory reuse request has priority over the bank score, including
when optional reuse is disabled. The pass keeps an existing feasible layout
if a proposed change would break such a request.

If the initial assignment misses a required scalar mark, the pass looks
for intermediate reads of that collector slot before the next use of the
same word. Each such read must use the opposite bank. The pass two-colors
these constraints. Each independent component can usually choose which
side uses the even bank. The allocator counts available words of each
parity at the GPR pressure peak after accounting for pins, reservations
and wide groups. A bit set records which totals the remaining components
can reach, so impossible combinations do not consume the bounded search
budget. It then attempts local moves before full GPR recoloring.
It tries the original rounded register allocation first. An explicit
request can use additional registers within `max_regs`, or increase the
cold read count at other PCs. All ordinary pin, reservation and alignment
constraints still apply. The assembler validates every required mark on
the result. An unsuccessful search preserves the original diagnostics.

Under pressure, rematerializing a retained input or reloading it from the
stack can overwrite the word needed by a required reuse mark. If scheduling
rejects such a mark and the producer has split inputs read again in the
same block, `compile_kernel` makes one additional allocation attempt. It
keeps those inputs in registers while trying to split other values. The
attempt observes the original pins, reservations and budget. If it fails,
the caller receives the first reuse diagnostic. Missing slots or parts,
ordinary optional reuse and already successful layouts skip this retry.

For ordinary bank balancing the allocator accepts a change only when
the instruction count, both read totals and both conflict totals do not
grow, and the sum of cold and hot read
totals decreases. The scheduler checks mandatory reuse again after grouping.
The result stores `initial_banks` and `banks`. Both are `None` when the pass
is disabled. `allocate` scores the planned layout. `compile_kernel` refreshes
`banks` using the final issue groups, controls and any inserted padding. To score a
fixed assignment after scheduling, call `evaluate_banks(image.machine)`.
An existing `machine.plan_reuse(add=False)` can be supplied as `reuse_plan`.

Within one compilation the first scheduling attempt can reuse a raw import
from bank scoring when the entire physical text matches. At most two
unannotated imports are retained. Required marks and newly padded layouts
receive fresh imports. The final controlled SASS is always assembled
independently with strict dependency checking and compared with the
scheduled machine encoding.

For each instruction, `even` and `odd` list distinct physical GPR words.
Repeated reads of one word broadcast. `cycles` is the larger bank count,
and `conflicts` counts the extra reads beyond the first clock. The hot
estimate removes a word only when every accessing slot has a recognized
reuse producer. A mark on just one of two slots reading the same register
leaves that word in the hot count. `uniform_rows` groups URs in rows of
four words. The report sums each static PC once. Its `peak` is the largest
cold GPR bank count of any one instruction. These counts omit loop trip
counts, pipeline overlap, stalls and dynamic cache behavior.

## Comparing dense read streams

`evaluate_read_overlap` is a separate diagnostic for comparing register
assignments or instruction orders when many independent FFMA, FADD or
FMUL instructions issue back to back. It leaves allocation, controls and
the per-PC bank report unchanged. A single warp can use the less busy
bank to start collecting an operand of a neighboring instruction.
Thus streams with identical per-PC costs can differ in throughput.

Pass the half-open slice `[start, stop)` of a scheduled
`image.machine.instructions`, in instruction units. Each source must be
a distinct scalar GPR within its own instruction. The window must stay
in one basic block with unconditional operations, stall 1, no scoreboard
controls and no reuse marks or recognized incoming reuse. Input words
must stay read-only throughout the window. Outputs may use RZ or separate
GPRs with at least 16 instructions between writes to the same word.
Unsupported windows raise `ValueError`. Narrow the slice or use
`evaluate_banks` for those cases.

The following examples vary only which bank serves Ra. All three have
384 serialized read clocks for 192 instructions.

```python
from assembler import import_sass
from sassllvm.allocation_overlap import evaluate_read_overlap

for pattern in ((0,), (0, 3), (0, 0, 0, 0, 3, 3, 3, 3)):
    body = "".join(
        f"FFMA RZ,R{pattern[i % len(pattern)]},R4,R5;[7:7:{{}}:1:0]\n"
        for i in range(192)
    )
    machine = import_sass("#fn probe() {\n" + body + "}\n")
    score = evaluate_read_overlap(machine)
    print(score.floor, score.cycles, score.serial_cycles)
# 384 384 384
# 288 288 384
# 288 337 384
```

`even` and `odd` count the words requested from each bank. The `floor`
is the larger of those totals and the instruction count, assuming at
most one issue and one read per bank per clock. `serial_cycles` sums
the cold per-PC costs. The overlap estimate `cycles` lies between
these two quantities. Divide it by the window size using
`cycles_per_op`. Each entry of `instructions` gives the physical PC,
the parity of each of Ra, Rb and Rc in `slots` (`E`, `O`, or `-` for
an unused slot), and the cumulative `cycles` estimate.

The model tracks a service clock per bank and an availability clock
per source slot and bank. Reads start at most two ticks ahead of the
previous instruction's estimated completion. A single read generally
lets that slot be used again one tick earlier. Two consecutive
two-input instructions that each use both banks lose this lead on
any slot that repeats the same bank. These are empirical rules for
ranking dense single-warp windows. The exact circuit is unknown.
Input readiness, earlier issue groups, instruction fetch, other warps,
result forwarding and writeback can all affect measured elapsed time.

## Optional writeback tie-break

`writeback_aware=True` enables a narrow sm_120 heuristic after read-bank
balancing. It assumes a hot scalar LDG.E and 32–64 dense issue slots before
the first consumer waits for the load. The load and intervening instructions
must issue with a one-cycle stall in one block. The probe admits leading
NOPs and unconditional scalar FFMA, FADD, FMUL, IADD, MOV and MOV32I writes
without intervening waits or recurring predicted read conflicts. The first
FFMA may fill the operand reuse cache. A conflict means that all five
destinations at offsets 28–32 from the load have the load's parity.

For each conflict the allocator tries changing the loaded word or one of
the five destinations to a free opposite-bank word within the existing
register range. It schedules at most eight proposals per kernel. A change
must remove a conflict while preserving instruction IDs, controls, reuse
marks and their producer-consumer links. No observed window may gain a
same-bank write. No instruction may require more cold or hot read cycles.
Pins, reservations and tuple constraints remain in force.

`allocation.initial_writeback` and `allocation.writeback` hold the original
and final static reports, or `None` with the option off. For a fixed
assignment call `allocation_writeback.evaluate_writeback(image.machine)`.
Each window gives the load PC, destination, parity, consumer PC and five
`(pc, register)` pairs. PCs are zero-based indices in the scheduled
instruction stream, including padding. The report's `peak` is the largest
number of matching writes in any such window. The heuristic cannot identify
actual cache hits. Check the measured kernel before enabling it.

## Optional pressure reduction

Pressure reduction runs only on a failed allocation. Predicate conversion
to GPRs is enabled by default. Set `spill_predicates=False` to disable it,
even with local spills enabled. Both `rematerialize` and `spill` default
to false. Independent regions above capacity are processed in batches.
A single instruction requiring more words than the physical window still
fails. Final SASS must be rendered from `allocation.kernel` with
`allocation.bindings` and `frame_size=allocation.frame_size`.

- Rematerialization clones a selected immutable zero-input recipe next to
  each distinct consuming instruction. The recipe must have one definition
  and the selector's `remat` flag. The allocator records original names in
  `rematerialized`.
- Predicate spills save a 0 or 1 to a GPR with SEL and restore the condition
  with ISETP. `predicate_spills` maps the original predicate to its carrier
  virtual register. GPR allocation then handles those carriers normally.
  If those values exceed the GPR budget, spilling their carriers to
  local memory requires `spill=True`.
- Local spills use STL after each definition and LDL before each use.
  `spills` maps each affected virtual register to a signed byte displacement
  from the launch ABI stack top, loaded into an allocated UR from
  `c[0][0x37c]`. Noninterfering values can reuse a slot. Widths of 4, 8
  and 16 bytes keep natural alignment. `frame_size` includes both fixed
  private objects and live spill slots. It rounds up to eight bytes and
  drives the cubin stack metadata.

Static per-thread objects reserve `kernel.private_bytes` immediately
below the ABI stack top, even when local spilling is disabled. The fixed
size must be a multiple of eight bytes. A kernel with private objects
can use up to 512 KiB per thread for the fixed area and spills together.
Spill-only kernels retain the existing signed displacement check.

Private objects and spill slots initially use separate uniform bases.
If UR allocation fails after adding spills, the allocator tries sharing
the private base once. The entry block must contain a unique, unconditional
compiler load of `frame.sp` from `c[0][0x37c]` before its first branch.
Spills before that instruction keep their own base. All later accesses,
including those in successor blocks, can use `frame.sp`. Recomputing
interference protects its longer lifetime from inline UR writes and
checks the original pins. With six GPRs and only UR0 through UR2 available,
`llvm-sass/examples/private.ll` fits a descriptor pair and a shared base.

Spill allocation starts below the fixed area, with alignment relative
to the stack top. For a 24-byte fixed area, the first scalar can occupy
offset −28, an aligned pair can occupy −32 and a quadruple starts at
−48. A pair and a quadruple can coexist in a 48-byte frame. Dead-store
removal and slot repacking always preserve the fixed area.

A local copy needed to satisfy one instruction's operand count receives
priority for staying in registers. If independent splits exhaust their
choices, the allocator retries once from the original ranges, preserving
more copy groups and counting overlapping lanes only once. Both attempts
can still fail when the physical window is too small.

Live-ins, fixed values and tied operands are excluded from splitting.
A nonempty frame rejects manual LDL/STL, generic LD/ST, CALL/RET and
local-base changes. Compiler-generated LDL and STL for declared private
objects are identified by the `LOCAL_LOAD` and `LOCAL_STORE` origins.
Inline SASS cannot claim these accesses. Uniform registers have no spill
path.

After coloring, a later load or recipe can reuse a surviving copy even
if the allocator chose a different destination. This check stays within
one basic block, stops at inline assembly and fences, and requires every
word of a pair or quadruple to remain intact. The old words must also be
free throughout the new temporary's lifetime, including any intervening
reloads and early-clobber outputs. The allocator rebuilds the interference
graph for the extended ranges before attempting further color changes.
A second liveness pass over the private stack slots removes unobservable
stores. It also records which slots must survive each remaining store,
including across loop backedges. A value can release its slot after its
last physical reload even if the register stays live. The allocator tries
placing wider slots first to reduce alignment holes and keeps this layout
only if the frame shrinks after rounding to eight bytes.

## Validation

From the repository root, run the CPU checks or opt into device tests
after building `sass-llc`. Set `SASS_CLANG` to Clang++ 23, or put it on
`PATH`, to include the Clang-generated kernels. Timing probes need an
otherwise idle device.

```sh
python3 -m unittest discover -s tests/sassllvm -p 'test_allocation*.py'
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 -m unittest discover -s tests/sassllvm -p 'test_allocation*.py'
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 -m unittest discover -s tests/sassllvm -p 'test_uniform.py'
SASSLLVM_TIMING=1 python3 -m unittest discover -s tests/sassllvm -p '*bank_timing.py'
SASSLLVM_TIMING=1 SASSLLVM_STRESS=1 python3 -m unittest discover -s tests/sassllvm -p '*overlap_timing.py'
SASSLLVM_TIMING=1 python3 -m unittest discover -s tests/sassllvm -p '*writeback.py'
```

The stress matrix runs guarded vector addition, a divergent loop with PHI
transfers, and destructive inline SASS. It covers 384 combinations of
kernel, scheduling policy, order pass, bank policy, reuse, rematerialization
and register window, executing each kernel twice. A second stress test
keeps 150 i64 results live and then consumes them in shuffled order under
a 12-register limit. It checks generated spill traffic in a frame larger
than 1 KiB against a host reference for all 128 lanes. Vector tests cover
every permutation and broadcast of four input words and exercise 192
vector arithmetic configurations over 4–16 or 6–16 register windows.
Clang tests compile a six-output matrix-vector product, a divergent
four-PHI recurrence and a float4 butterfly through LLVM IR. The extended
matrix checks 144 combinations against exact host results. The first two
kernels run with only four GPRs. The butterfly runs with six, the minimum
for a 128-bit store with a two-word address.

The inline pressure test binds all seven operands of a two-output
SASS statement. It checks that mandatory reuse on Ra, Rb or Rc survives
local copies, rematerialization, stack traffic and a legal minimum stall.
Rebinding a source onto an early-clobbered destination or forcing a
13-clock stall that would end the reuse group rejects the edit and
preserves the previous image. Six GPRs cannot hold seven simultaneous
operands. A three-input PLOP3 has the same restriction when only two
predicates remain available.

The binary64 pressure matrix checks division and square root in four
orders with only P0–P2 and 6, 8 or 12 GPRs. It compares every output
bit against integer midpoint calculations, including subnormal division
cases. Together the eight device runs check 51,200 results including
padding to whole 256-thread blocks.

Uniform argument tests change both addresses and scalar bits between
launches of one loaded module. An extended matrix compares integer and
floating-point results, including FP64, with ordinary GPR parameter loads
across four instruction orders and both scheduling policies.

Measurements below used a single warp on an RTX 5090. The read probe
deliberately forces two distinct even sources on an unrolled FADD stream.
It fits a line through median clock deltas for 128, 256, 512 and 1024
operations. This isolates collection throughput in the chosen stream.

| Bank pass | Reuse | Measured clocks per FADD |
| --- | --- | --- |
| Off | Off | 2.00 |
| On | Off | 1.10 |
| Off | On | 1.10 |
| On | On | 1.10 |

The second probe uses an FFMA stream. Ra alternates two reads of A with
two of C. Rb alternates two distinct even words and Rc alternates two
distinct odd words. With optional reuse, assigning A and C to the same
bank measured 1.50 clocks per instruction. Moving C to the opposite bank
let A and C survive each other's two intervening reads and measured 1.09.
The estimated cold cost stayed at two rows on the busier bank. These
counts describe individual instructions. Adjacent instructions may
overlap collection, and other bottlenecks can hide the difference.

The overlap probe disables reuse and changes just one pin, C from R2
to R3. Both choices give the same per-PC bank costs. The first FFMA can
have a setup stall, so the diagnostic compares the interior only.
Its predicted savings matched the clock differences in these runs.

| FFMA count | R2 clocks | R3 clocks | Estimated clocks saved |
| ---: | ---: | ---: | ---: |
| 16 | 32 | 25 | 7 |
| 32 | 64 | 49 | 15 |
| 64 | 128 | 97 | 31 |
| 192 | 384 | 289 | 95 |

For a separate check, `test_allocation_overlap_timing.py` uses seed
61786 to generate 128 streams per family, with each pattern repeated
to 192 operations. Each runs with RZ and with rotating R12–R27 outputs.
Inputs rotate within each bank. The timings include the small fixed
cost of the clock reads. The table shows mean absolute differences from
the median of 12 timed launches, in clocks per instruction.

| Stream | Layouts | Serialized reads | Bank floor | Overlap estimate |
| --- | ---: | ---: | ---: | ---: |
| FFMA | 256 | 0.45760 | 0.08781 | 0.02067 |
| FADD | 256 | 0.21330 | 0.10075 | 0.02490 |
| FMUL | 256 | 0.24528 | 0.11393 | 0.02486 |
| Mixed choices | 256 | 0.32015 | 0.07658 | 0.02454 |
| All | 1024 | 0.30908 | 0.09477 | 0.02374 |

In that sample 986 estimates were within 0.04 clocks per instruction.
The largest difference was 0.14583. Repeating
`EEO EOE OOO OOO EOE EOE` took 324 clocks against an estimate of 352.
Another FFMA sequence used during development,
`EOE EOE EEE EOO EOO OOO`, differed by 0.3125 clocks per instruction.
The observed range on the test set is specific to those layouts.
Measure the actual kernel before relying on small predicted improvements.

The writeback probe changes only destination parity. It checks that every
read set and control field stays fixed, and rotates 24 output registers.
All tested parity layouts gave the same fitted slope within each sequence.

| Repeated math sequence | Layouts | Measured clocks per operation |
| --- | ---: | ---: |
| FFMA, FFMA | 4 | 1.10 |
| HADD2, FFMA | 4 | 2.00 |
| IADD3, HADD2, FFMA | 8 | 1.33 |

A separate test places a hot 32-bit LDG before a stream of 40 reuse-fed
FFMAs. The first consumer waits for the loaded word. With all writes in
the same bank as the LDG destination, the median interval was 51 clocks.
Opposite-bank writes and alternating writes both measured 43 clocks.
The effect followed the load's parity. With reuse disabled all three
layouts measured 83 clocks. This effect depends on load completion and
issue density. The allocator applies no generic adjacent-write penalty.

With 40 distinct FFMA destinations, changing just the destination of
FFMA number 28 or number 32 (counting from one) to the opposite bank
also reduced the interval from 51 to 43 clocks. Changing number 27
alone left it at 51. Both load parities gave this result in the probe.
The position depends on the load timing and is specific to this stream.

To check the allocator itself, the next probe frees either the load result
or one writer in the window. Every lane reports both its timestamps and
the value consumed. The two choices gave the same median clock counts
below with a warmed address, for both broadcast and consecutive lane loads.

| 40-slot stream | Default | With writeback tie-break |
| --- | ---: | ---: |
| FFMA with reuse | 51 | 43 |
| FADD | 53 | 45 |
| IADD | 53 | 46 |
| MOV32I | 51 | 44 |
| Repeating FADD, MOV, FMUL, IADD | 52 | 44 |

Without the warmup load the intervals were about 355–369 clocks with no
consistent improvement. These measurements apply to the synthetic
single-warp probe. See also [the sm_120 writeback experiments](../notes/sm120/rf_writeback_conflict.md).

# Editing a selected sm_120 kernel

An [editor session](editor.py) starts after instruction selection, PHI
elimination and any initial ordering. Use it to change instruction choices,
placement and register assignment, to try additional stalls or waits, or
to try a short integer SASS sequence.
Every candidate goes through the [compiler pipeline](pipeline.py), including
physical allocation, control synthesis, schedule verification and cubin
assembly. Execution is disabled by default. A host can authorize explicit
`validate` requests for trusted code and test vectors.

## First edit

For a complete example, run `python3 llvm-sass/examples/edit_vadd.py` at
the repository root after building the backend. This [JSON-lines
client](../llvm-sass/examples/edit_vadd.py) previews two candidates with
the same instruction selection and move. Only one uses an aligned register
pair. It commits that candidate, replays the patch in a new process and
checks the cubin bytes. See `build/edit-vadd/` for the patch, SASS and
both images. The example runs on the CPU.

Build [sass-llc](../llvm-sass/) first. From the repository root, run this
Python example to commute the two factors of the thread-index multiply-add.

~~~python
import json
from pathlib import Path

from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.ordering import order

source = Path("llvm-sass/examples/vadd.ll").read_bytes()
session = Session(order(select_ir(source)))
info = session.dispatch({"op": "inspect"})
mad = next(i for i in info["instructions"] if i["origin"] == "IMAD")
edit = {"op": "select", "id": mad["id"], "choice": 1}
batch = session.dispatch({"op": "preview", "base": info["revision"],
                          "candidates": [[edit]], "ids": [mad["id"]]})
trial = batch["candidates"][0]
assert trial["ok"], trial["error"]
print(trial["delta"], trial["changes"]["rows"])

result = session.dispatch({"op": "apply", "base": batch["revision"],
                           "expected_revision": trial["revision"],
                           "edits": trial["edits"]})
assert result["ok"] and result["revision"] == trial["revision"]
patch = session.dispatch({"op": "patch", "checked": True})["patch"]
Path("build").mkdir(exist_ok=True)
Path("build/vadd.patch.json").write_text(json.dumps(patch, indent=2))
Path("build/vadd.edited.cubin").write_bytes(session.compiled.cubin)
print(session.compiled.sass)
~~~

Replay the same patch against a fresh compiler run and compare the binaries.

~~~sh
python3 -m sassllvm llvm-sass/examples/vadd.ll --patch build/vadd.patch.json \
  --emit cubin -o build/vadd.replayed.cubin
cmp build/vadd.edited.cubin build/vadd.replayed.cubin
~~~

For a persistent JSON-lines process, start the CLI with a file input.

~~~sh
python3 -m sassllvm llvm-sass/examples/vadd.ll --interactive --emit patch -o build/session.json
~~~

Write one request object per line to stdin. Each line gets one response on
stdout. EOF writes the final artifact when `-o` is present. Use `--emit sass`
or `--emit cubin` to save the edited code instead. To continue a saved session,
use the same input and initial options and add `--patch build/session.json`.
The JSON reader rejects duplicate keys at any depth, non-finite numbers
and nesting beyond 64 levels. A malformed line gets an error and the
session continues with the previous revision. The CLI reads saved patches
and the search client reads test cases and settings using the same rules.

## A complete search client

[editor_optimize.py](editor_optimize.py) is a runnable agent example.
It communicates through JSON lines with a dedicated compiler process.
Pass search options before `--`, then the LLVM input and ordinary compiler
options. In this example the first `-o` saves the patch and the second
saves the compiler's final image.

~~~sh
python3 -m sassllvm.editor_optimize --objective cycles --latencies '{"*":12}' \
  --rounds 3 --budget 20 --report build/fib.report.json -o build/fib.patch.json \
  -- llvm-sass/examples/loop.ll --schedule tuned --emit cubin -o build/fib.cubin
python3 -m sassllvm llvm-sass/examples/loop.ll --schedule tuned \
  --patch build/fib.patch.json --emit cubin -o build/fib.replay.cubin
cmp build/fib.cubin build/fib.replay.cubin
~~~

This example has one loop path. On the tested revision, choosing a
different add instruction reduced the steady-state estimate from 22
cycles to 21. A pressure-oriented reorder then reduced the static stall
sum from 42 to 41 with the same loop estimate. The latency table is
hypothetical. Verify runtime separately on the intended workload.

To repeat the paired timing experiment, run the following test on an
otherwise idle 5090. It checks the final cubin against replay, verifies
the numerical output and guard regions, and times single-block launches.

~~~sh
SASSLLVM_GPU=1 SASSLLVM_TIMING=1 python3 tests/sassllvm/test_editor_optimize_timing.py
~~~

At revision `90111d27`, the cycle objective on `loop.ll` reduced the
median time for 256 threads to 0.956 of the original with default
scheduling and 0.963 with tuned scheduling. At 1,024 threads the ratios
were 0.989 and 0.979. Each ratio is the median across three runs with
13 paired CUDA graph samples and 32 launches per graph. The small
estimated gain for `warp_sum.ll` did not lead to a consistent timing
improvement across runs and block sizes.

The client compares all four order strategies, then cycles through
applicable `fill`, `fuse` and `tune` queries. It starts with long issue
gaps, dependent integer expressions or bank conflicts according to the
objective. For `cycles` it uses `trace` to include waits on the chosen
path and tries `hoist` on the producers of those waits. When possible,
it previews disjoint fusions in a single batch
before locking any region in place.

Each round accepts at most one batch whose score improves in
lexicographic order, including the tie breakers. It stops when no
evaluated batch improves the score or the round limit is reached.
`--budget` bounds candidate evaluations per round, including the original
order and rejected candidates. The defaults are three rounds, 16
evaluations per round and the `stalls` objective. Use `--path` for
`cycles` when a kernel has multiple traces, or `--pattern '[1,0]'`
for a [periodic mix of loop paths](#periodic-loop-paths).
The report records the score
fields, exact edits and prospective revisions. A patch with no edits is
valid.

For explicit numerical checks on trusted inputs, supply `--cases
cases.json` before `--` and `--allow-execution semu` or
`--allow-execution gpu` after it. The file is a JSON array using the
[validation format](#running-differential-tests). The client compares
each winning batch to the image at the start of the search, before
applying the batch. When continuing a session or using `--patch`, this
includes any edits already applied. The saved patch is cumulative and
replays from the original unedited kernel. Failed validation aborts the CLI search without
publishing the patch or output image. No validation runs by default.
For repeatable GPU workloads, add `--timing '{"pairs":13,"batch":32}'`
before `--` to [time the final image](#timing-a-repeatable-workload)
against the initial one. Results appear in the report's `timing` field or
on stderr if `--report` is absent. The client still selects edits by the
declared static objective. Timing noise cannot change the selected patch.

Python agents can call `optimize(session.dispatch, objective="size")`
from `sassllvm.editor_optimize`. The function applies accepted changes to
that session and returns the report with a `patch` field. Give it a
dedicated session. Completed rounds remain committed if a later round
fails.

## Requests and revisions

Responses carry `ok` and the current `revision`. A revision identifies the
selected kernel, choices, order, constraints, options, physical bindings and
rendered schedule. A batch of edits is atomic. Rejected batches and all
previews preserve the session, including its previous compiled image. A stale
`base` fails with `kind="stale_revision"`. Always take the next base from the
**outer** response. Each successful preview candidate has its own prospective
revision for comparison after applying.

Use a candidate's `revision` as `expected_revision` in `apply` or `validate`
to require the exact previewed result. The editor checks it after compiling
the candidate and before committing the batch or starting an execution
worker. A mismatch returns `kind="target_mismatch"`, `expected_revision`
and `candidate_revision`. The live session retains its previous version.

The CLI's `--emit patch` and the search client include this result check
automatically. Python and JSON clients can request it with
`{"op":"patch","checked":true}`. The plain `patch` request still returns
an apply request with just the original base and accepted edits. Both
formats replay through the same checks. Revision comparisons detect stale
inputs and unexpected compiler results. Only use trusted kernels, edits
and launch vectors when enabling execution.

Calls to `dispatch` on one session are serialized. Treat `session.compiled`
as read-only and make changes through the API.
The session can reuse a verified candidate image for identical edits on
the same revision. For batches containing only `move` and `order`, any
strategy reaching the same instruction permutation shares that image.
For batches containing only stall or wait edits, the editor reuses
the original automatic schedule for that allocation. It resolves
the complete set of active requirements again, so a released wait
or lowered floor cannot leave behind a stale delay.
The session still checks the legality of each submitted batch and saves
the edits actually applied. A different latency scenario recomputes diagnostics.
The cache keeps up to eight recent trials and 4,096 emitted rows across
the trial results, retaining the latest trial even if it exceeds this size. Applying
a batch clears the candidate cache.

| Request | Meaning |
|---|---|
| `{"op":"inspect"}` | Return virtual instructions, their stable IDs and choices, block dependencies, register classes, hard constraints, LLVM aliases and the current allocation. |
| `{"op":"check"}` | Recheck the whole scheduled machine function. Return physical rows, issue gaps, sharing of waits, register pressure, read-bank demand and timing paths. |
| `{"op":"trace","scenario":"hot","scenarios":{"hot":{"*":12}},"path":0}` | Explain issue and wait cycles on one path. Optionally compare a candidate batch supplied in `edits`. |
| `{"op":"read_overlap","first":"x","last":"y"}` | Estimate [overlapping register reads](#comparing-dense-register-reads) in a dense, independent FFMA/FADD/FMUL sequence. Optional `candidates` compares edits without applying them. |
| `{"op":"live","id":"x"}` | Show live values, occupied words and local free ranges at one instruction. Select a peak, register or physical word for other liveness queries. |
| `{"op":"preview","candidates":[[edit1,edit2],[edit3]]}` | Evaluate the first two edits together and the third separately on the same snapshot. Each candidate has an independent success or error result. |
| `{"op":"fill","before":"id","depth":2,"limit":8}` | Try one or more later instructions immediately before the target. Compare the target's issue time, empty slots, full schedule and loop costs. |
| `{"op":"hoist","id":"ld","depth":2,"limit":8}` | Try earlier positions for one instruction, moving any required predecessors along with it. |
| `{"op":"fuse","id":"add","depth":4,"limit":8}` | Find shorter scalar integer computations ending at this site. Preview ordinary move and rewrite edits with equality checks. |
| `{"op":"tune","id":"id","limit":8}` | Try enabling bank-aware allocation and reuse, alternate forms, reuse requirements, opposite-parity assignments or moves near a shared input. |
| `{"op":"orders","block":"bb2","objective":"pressure"}` | Compare all ordering strategies on one block or, with `block` omitted, the whole function. |
| `{"op":"region","ids":["mul","add"]}` | Inspect the input and output contract of consecutive scalar instructions. Get a `rewrite_region` edit containing the original computation. |
| `{"op":"validate","base":"revision","edits":[edit1],"cases":[case1]}` | Run an authorized differential test on a proposed batch. Compare guarded global-memory images and optional expected bytes. |
| `{"op":"apply","base":"revision","edits":[edit1,edit2]}` | Apply one checked batch. Return the resulting revision, register changes and control-code diff. |
| `{"op":"patch","checked":true}` | Return a replayable `apply` request for all accepted edits since the original baseline, including the expected result revision. Save its `patch` member. |

Here `edit1`, `edit2`, and `edit3` stand for the objects below. All requests
accept an optional `base`, required on `apply` and `validate`. The request-level `ok` on
`preview`, `fill`, `hoist`, `fuse`, `tune` and `orders` covers the query itself. Inspect `ok` separately
on each candidate.

`check`, `preview`, `fill`, `hoist`, `fuse`, `tune`, `orders` and `apply` accept `ids` to filter physical
rows by stable instruction ID. The filtered object reports `row_count`
before filtering. Pass `"ids":[]` to omit row detail. Metrics, binding
changes and verification always cover the full function. `fill`, `hoist`, `fuse` and `tune`
also include the target's first issue slot when present. Their default
limit is eight candidate evaluations. `available` counts generated batches
before the limit. Pass `next_offset` as the next request's `offset` to
continue evaluating batches on the same revision. Ranking applies within
the returned page. The search includes tradeoffs and can return candidates
that increase cost.

`fill` defaults to one move per batch. Increase `depth` to bring a short
chain, for example an address calculation and the load using it. The
search considers each later instruction with all of its required
predecessors still below the gap, and one group with nearby ready
instructions when space allows. These are selected instructions. Each
can expand into several physical issue slots. The search preserves their
relative order and skips groups that depend on the target, cross a
locked boundary or exceed `depth`. It does not enumerate every subset.

`hoist` starts with a specified producer such as the source of a
`limiting` claim from `trace`. For each earlier position, the search
collects the smallest set of preceding instructions that must move with
it. `depth` includes the producer and defaults to 1. A depth of 2 can
advance a load together with its address calculation. The search
considers the earliest location for each group size, then the second
earliest and so on. Issuing a load sooner can increase register pressure
or delay another load. Use the path and whole-kernel costs to compare.

### Running differential tests

Enable execution only for trusted kernels, edits and launch vectors. Choose
one backend when creating the session, with `allow_execution="semu"` or
`allow_execution="gpu"` in Python, or `--allow-execution=semu` or
`--allow-execution=gpu` in the interactive CLI. `inspect.validation_backend`
reports this setting. Only a `validate` request runs code. Editing, checking,
previewing, applying and replaying saved patches never launch kernels.
Requests cannot enable execution, change backends or set executable paths.
The `trace` request uses the static schedule and a latency scenario without
launching code.

This example exercises an inline SASS multiply-add with inputs 8 and 2.
The expected result is `(8 + 2) * 7 + 2 + 8 = 80`.

~~~python
from pathlib import Path
from sassllvm import select_ir
from sassllvm.editor import Session

kernel = select_ir(Path("llvm-sass/examples/inline.ll").read_bytes())
s = Session(kernel, allow_execution="semu")
edits = [{"op": "order"}]
trial = s.dispatch({"op": "validate", "base": s.revision, "edits": edits,
                    "cases": [{
                        "name": "multiply-add", "grid": [1], "block": [1],
                        "buffers": {"out": {"size": 4}},
                        "args": [{"buffer": "out"}, {"int": 8}, {"int": 2}],
                        "expected": {"out": "50000000"}
                    }]})
assert trial["ok"], trial
accepted = s.dispatch({"op": "apply", "base": trial["revision"], "edits": edits})
assert accepted["revision"] == trial["candidate_revision"]
~~~

By default the baseline is the current revision. Set `"reference":"initial"`
to compare against the first compiled image of the session, including when
rechecking a replayed patch with `"edits":[]`. The result identifies both
`reference_revision` and `candidate_revision`. All cases must be well formed
and the candidate must compile and pass schedule checks before execution.
Validation preserves session state and leaves test vectors out of saved
patches. Matching on these inputs alone cannot prove equivalence.

You can also pass a trusted checked patch object as `reference` to compare
two independently edited images. For example, save a reference before a
series of tuning rounds using
`reference = s.dispatch({"op": "patch", "checked": True})["patch"]`.
Later include `"reference": reference` in a `validate` request, with the
current session revision in the outer `base`. The reference patch must
name the original kernel base, its edits and the expected result revision.
Both images are verified before launch. Neither patch is committed by
validation. The result says `"reference":"patch"` and identifies both
revisions. Changing a reference's commands or expected revision triggers
a fresh result check. The editor can reuse the latest verified reference
binary across requests.

Each case has a unique optional name, a block of one to three positive
dimensions, an optional grid (default `[1]`), named buffers and ordered
arguments. Specify the input image of each buffer as `{"size":128,"fill":0}`
or `{"hex":"0000803f"}`. Fill defaults to zero. Use `"readonly":true` inside
a buffer to require its final contents to match the input. Supply full
little-endian output bytes by buffer name in `expected` to check both
results independently.

* `{"buffer":"x","offset":4}` points four bytes into buffer `x`. Offset
  defaults to zero. Multiple arguments can alias a buffer. Arguments listed
  in `inspect.pointer_params` require named buffers. When pointer metadata
  is unavailable this field is null.
* `{"int":-1}` supplies a signed negative or unsigned nonnegative integer
  of the declared width. `{"float":1.25}` packs a finite IEEE value for
  two-, four- or eight-byte scalar parameters.
* `{"hex":"0000c07f"}` supplies exact scalar bytes, including arbitrary
  floating-point bit patterns.

For differential checks the workers restore the entire initial image before each launch, including
at least 256 guard bytes before, between and after buffers. The editor
compares every byte, reports SHA-256 digests and gives the first difference
per buffer in `first_difference` with relative byte offset. `guard_errors`
uses offsets in the whole image. Mismatch returns `ok=false`,
`kind="mismatch"` and per-case evidence. A shared wrong output can be
detected with `expected`. For repeatable results use deterministic kernels
whose outputs do not depend on addresses or launch timing.

The simulator uses the local `semu run --precise` executable. Set
`SASSLLVM_SEMU` on the host to override discovery. GPU tests run each pair
in its own Python process on the local CUDA device. The defaults are 15
seconds per worker (one simulation or one GPU pair) and 64 MiB of initial
guarded images per request. Configure with `execution_timeout` and
`validation_bytes` or `--execution-timeout` and `--validation-bytes`.
Execution failures report `execution_disabled`, `execution` or `timeout`.
Worker isolation and guard checks provide diagnostics only. Kernels can
still access arbitrary addresses, hang a device or write beyond the
guards. A timeout cannot guarantee immediate device preemption.

### Timing a repeatable workload

Only use this option with trusted, repeatable GPU workloads. Running a
kernel again on its own output must be valid and perform the same work.
In-place increments, destructive reductions, queue draining and inputs
whose contents depend on a previous launch are unsuitable.

In a GPU-enabled session, add `"timing":{}` to a `validate` request or
provide explicit settings. The defaults are 13 pairs, 32 launches per
graph and seed 47. The limits are 1 through 128 pairs, 1 through 256
launches per graph and an unsigned 32-bit seed.

~~~python
from pathlib import Path
from sassllvm import select_ir
from sassllvm.editor import Session

kernel = select_ir(Path("llvm-sass/examples/inline.ll").read_bytes())
s = Session(kernel, allow_execution="gpu")
edits = [{"op": "order"}]
cases = [{"name": "multiply-add", "grid": [1], "block": [1],
          "buffers": {"out": {"size": 4}},
          "args": [{"buffer": "out"}, {"int": 8}, {"int": 2}],
          "expected": {"out": "50000000"}}]
trial = s.dispatch({"op": "validate", "base": s.revision, "edits": edits,
                    "cases": cases, "timing": {"pairs": 13, "batch": 32, "seed": 47}})
assert trial.get("passed"), trial
for report in trial["cases"]:
    t = report["timing"]["candidate"]
    print(report["name"], t["median_us"], t["ratio"], t["p10"], t["p90"])
~~~

The editor first compares **every** case using ordinary single launches.
Only if all pass does it start a fresh timing worker per case, subject
to the same timeout. Inside the worker both images use the same device
addresses. Each image first runs twice from restored inputs, with no
reset between the first and second launch. Each result must match the
entire single-launch reference, including guard bytes. Changes return
`kind="nonrepeatable"` with the arm, phase and first differing byte.

The timed run uses the settled contents of memory. Each image runs once
before graph capture, then warms up with two graph replays. Each sample
averages a randomized ordering of both graphs and its reverse. CUDA
events measure graph replay time, divided by the launch count. The worker
copies back and checks all buffers and guards after each warmup and
measured graph, outside the event interval. These checks can affect cache
state. They cannot detect changes that disappear within one graph.

The response includes per-launch `samples_us` and `median_us` for both
arms. The candidate's `ratio` is the median of paired candidate/baseline
ratios. A value below one favors the candidate. `p10` and `p90` are
empirical bounds from the sorted ratios. No samples are filtered. Inspect
the spread and repeat on an idle GPU before treating a small difference
as a speedup. A passing run cannot establish that future launches will
perform the same work.

### Comparing candidates

For a small response that compares changes to one target, try

~~~json
{"op":"orders","block":"bb1","objective":"pressure","focus":"bb1.term0","compact":true,"ids":[]}
~~~

`orders` includes the current order, which wins ties. `orders`, `tune`,
`fill`, `hoist`, `fuse` and `preview` accept an `objective` to sort verified candidates by
whole-function metrics. Rejected candidates remain at the end with their
errors. By default `preview`, `fill` and `hoist` preserve input or discovery order.
Ranked replies expose `score_fields`, `baseline_score` and
`candidate_scores`. Compare score arrays lexicographically, preferring
smaller values. A null score indicates a rejected or unscored candidate.

| Objective | Sort priority |
|---|---|
| `stalls` (default for `orders`) | Static stall sum, hot bank conflicts, GPR usage. |
| `banks` (default for `tune`) | Hot bank conflicts, hot bank cycles, cold bank conflicts, static stall sum, GPR usage. |
| `size` (default for `fuse`) | Number of emitted instructions including padding, static stall sum, hot bank conflicts, GPR usage. |
| `pressure` | Frame size, predicate spill count, peak pressure and usage of the selected file, sum of all file peaks, static stall sum. |
| `cycles` | Estimated cycles on a chosen path under an explicit latency scenario, then static stall sum, hot bank conflicts and GPR usage. |

The pressure objective scores GPRs by default. Set `pressure_file` to
`R`, `P` or `UR` for a specific file. In an `orders` query an explicit
file also guides the pressure scheduler.

Use `check` to identify a baseline path by its `choices`. Pass its
zero-based index as `path`, optional when there is only one trace.
For example, the following query ranks the orders of `vadd` on its
second path using hypothetical claim latencies.

~~~json
{"op":"orders","objective":"cycles","scenario":"memory","path":1,"scenarios":{"memory":{"LDG":80,"*":12}},"ids":[],"compact":true}
~~~

`baseline_cycles` is the estimate for the chosen path. `candidate_cycles`
lists estimates in the same order as `candidates`. The baseline must have
an estimate. A legal change can introduce a wait with an unknown latency.
It keeps `ok:true` and a null cost, after all scored candidates.
`delta.paths` matches path indices in `before` and `after` by stable
branch decisions and loop latch IDs. It gives changes in encoded cycles
and in each scenario's estimate. An unmatched or ambiguous path has a
null index on the missing side.

Use `focus` on `preview`, `orders` or `apply` to return a row even if
its schedule stays the same. Give an ID for the first emitted part or
`{"id":"x","part":1}` for a specific part. The `target_before` and
`target` rows may be null when a site is inserted or removed. Compare
`delta.target_issue`, `target_distance` and `target_idle_before` where
both measures exist. A motion can improve one metric while hurting
another. The full `delta` also reports changes in `emitted_count`, stalls,
reuse marks, bank demand, and `allocation` pressure, usage, frame size
and counts for spilling and rematerialization.

Use `compact:true` to shorten search and edit responses. This keeps
summary metrics, compact physical rows and counts for changed bindings,
proofs, operand bindings and required reuse. Request detailed mode for
the actual maps and timing constraints. The resulting revision and
replayable edits are the same in either mode.

### Paging through a large kernel

`inspect` pages selected instructions. `check` pages the physical rows
after expansion and allocation. Start with a compact view, then request a
smaller detailed view for any ID of interest.

~~~json
{"op":"inspect","offset":0,"limit":16,"compact":true}
{"op":"inspect","ids":["bb1.0","bb1.1"]}
{"op":"check","around":"bb1.1","limit":7}
~~~

Both queries first filter by optional `ids`, retaining program order.
`offset` is zero-based in this filtered sequence. Use `page.next_offset`
until it is null. Keep the same `base` and filter while paging.
`around` centers a window on the first matching row of an ID and defaults
to 15 rows. Use it instead of `offset`. The `page` object reports `total`,
`matching`, `offset` and returned `count`.

Detailed inspect pages include edges incident on the selected instructions,
even across page boundaries. Their `regs`, `aliases`, `proofs` and
`allocation.bindings` refer to the visible instructions. Pins and
reservations remain global. Compact inspect pages omit edges, operand
constraints, template alternatives and flags, and provide `choice_count`.
Use detailed mode before changing an unfamiliar instruction.

Compact checks show the scheduled SASS, issue distances, reuse slots and
bank conflicts. Paths show endpoints and lengths. Bindings are restricted
to the visible sites. Use detailed mode for the limiting edges, waits and
reuse explanations. Both modes verify the full function.
Compiler-generated timing NOPs have their own IDs and origins in `check`.
Detailed `inspect` lists any such physical slots under `padding`. They can
move or disappear after a new schedule. Edit their selected neighbors.

### Inspecting register lifetimes

Use exactly one selector in each `live` request.

~~~json
{"op":"live","peak":"R"}
{"op":"live","id":"bb1.0"}
{"op":"live","reg":"v0","stage":"selected"}
{"op":"live","word":"R8"}
~~~

The default `allocated` stage reflects pressure rewrites, including spill
and reload sites. Use `selected` with `id` or `reg` for the virtual names
before pressure relief. The stages share the allocator's CFG analysis.
Both operate at selected instruction boundaries. A copy that was removed
still has a liveness site and an empty `pcs` list. Additional physical
timing slots are visible through `check`.

`peak` selects a site of maximum pressure in `R`, `P` or `UR`. A site
reports the states `before`, `write` and `after`. The write includes
dead outputs and any inputs still needed under early-clobber constraints.
`last_reads` includes the old value at a read-modify-write. `virtual_words`
counts the widths of all named values. At the allocated stage `pressure`
counts distinct occupied words, including the whole reserved tuple
when a single aliased lane remains live. `occupied` and `free` use half-open
ranges. For example, `[4,8]` within `free.R` covers R4 through R7.
The local free ranges exclude kernel reservations. A pin still has to
fit the value's full lifetime, register class, tuple alignment and ties.
Use `preview` to check those constraints and the resulting timing hazards.

`reg` returns intervals split at every definition. A null definition
denotes a block input. Each interval lists local uses and, when the value
is live out, the successors it reaches, including loop backedges. `word`
finds all values assigned to a physical word at any time, including any
wide operands covering it. Different values can share a word in disjoint
ranges. Word queries use the assigned base and width of each value. A
`word_alias` identifies storage by its root tuple and starting offset.
The stored bits can change when the previous value's last use has passed.

## Edits

| Edit | Effect |
|---|---|
| `{"op":"select","id":"x","choice":1}` | Select one template from `inspect`'s zero-based `choices`. Choice 0 is the original. |
| `{"op":"move","id":"x","before":"y"}` | Move within the same virtual block. Use `after` in place of `before` for the other side. |
| `{"op":"order","strategy":"pressure","block":"bb2"}` | Run the local scheduler with a selected priority. Omit `block` for all blocks. The default strategy is `default`. |
| `{"op":"lock","id":"x"}` | Retain the form, issue site and position relative to other selected instructions. `unlock` reverses this. |
| `{"op":"pin","reg":"v4","base":12}` | Fix a value and its uses to physical base 12 in its own file. A width-two GPR gets R12 and R13. Use `unpin` with just `reg` before choosing a different base. |
| `{"op":"bind_operand","id":"x","role":"use","index":0,"base":12}` | Fix one instruction's first input to base 12. Use `role:"def"` for an output. Remove the constraint with `unbind_operand` and the same fields except `base`. |
| `{"op":"reserve","file":"R","words":[0,1]}` | Exclude individual physical words kernel-wide. Files are `R`, `UR`, and `P`. `release` takes the same fields. |
| `{"op":"place_phi_save","id":"bb2.v292","before":"bb2.85"}` | Preserve a loop PHI's old value before a selected site. `release_phi_save` takes just the PHI read ID. |
| `{"op":"require_reuse","id":"x","part":0,"slots":["Ra","Rc"]}` | Retain specific collector operands at a producer. The optional zero-based `part` defaults to 0. Use `release_reuse` with the same fields to remove requirements. |
| `{"op":"scoreboards","policy":"conservative"}` | Rerun [scoreboard allocation](#scoreboard-allocation) for the kernel while retaining the latency and reuse profiles. |
| `{"op":"min_stall","id":"x","cycles":3}` | Require at least three encoded stall cycles on this instruction. Use `release_stall` without `cycles` to remove the floor. |
| `{"op":"wait_for","id":"y","producer":"x","field":"wr_sb"}` | Add a wait on the scoreboard claimed by a preceding instruction. Use `release_wait` with the same fields to remove the requirement. |
| `{"op":"options","reuse":false,"bank_aware":true}` | Set one or more boolean switches. `phi_split` searches for [loop PHI saves](#placing-phi-saves). `rematerialize`, `spill` and `spill_predicates` control pressure relief. `writeback_aware` enables an experimental destination-bank preference. |

Use the `reg` names from `inspect.regs`. The `aliases` map associates a
vreg with a named LLVM binding, where present. `constant3_bytes` reports
the size of the module's read-only bank 3 image. Its contents participate
in the revision and survive reordering and retiming.
`private_bytes` gives the per-thread storage reserved by static allocas
before register spills. `allocation.frame_size` reports the full frame.
[Source bindings](../llvm-sass/examples/bind.ll)
and constructor or CLI pins and reservations are immutable. The register
budget and schedule mode also belong to the baseline. To compare `default`
and `tuned` schedules, open two sessions with `schedule_mode=` or use the
CLI's `--schedule` option.

The [order pass](ordering.py) preserves RAW, WAR and WAW on virtual values,
including repeated definitions, partial updates and block inputs. It allows
ordinary loads to commute, preserves potentially aliasing stores, and treats
atomic and volatile accesses, control flow, inline SASS, ties and locks as boundaries.
It checks a batch's final permutation so several dependent instructions can
move together. The list heuristic prioritizes long dependence chains and
separates users of slow results. The physical scheduler independently solves
the actual instruction timings.

For ordinary loads and stores, `inspect` reports `memory_space` as
`global` for selected LDG/STG, `shared` for LDS/STS, `local` for LDL/STL
from static allocas and `constant` for immutable bank 3 loads. The backend lowers
generic pointers remaining after address-space inference as global and
LLVM address space 3 as shared. Only sites where the selected opcode and
the single SASS operation agree get this classification. A null value
conservatively participates in all memory dependencies. The pass can
issue independent global loads before shared stores, or shared loads
before global stores. Same-space dependencies and CTA barriers still
apply. More loads in flight can require more registers. Use
`--pressure-retry` with a register budget to try a less demanding order.

On the [32 × 32 tile transpose](../experiments/sm120_schedule/tiles.py)
this issues eight LDGs before the corresponding shared stores. Both
versions use 48 instructions. GPR usage rises from 9 to 21. At a budget
of 10 the pressure retry fits in 7 without spilling. The optional test
checks all three versions against a host transpose and compares the
first two using paired CUDA graph timings.

~~~sh
SASSLLVM_GPU=1 SASSLLVM_TIMING=1 python3 tests/sassllvm/test_ordering_spaces.py
~~~

These are measured time ratios on a 5090 against the previous single
memory chain (`native`), with 128 threads per block. Each entry is the
median of three runs of 13 paired samples with 32 launches per graph.
Smaller ratios mean less time. These results depend on the selected
kernel and the rest of the compiler.

| Tile side | Grid sizes in blocks | Default | Tuned |
|---|---|---|---|
| 32 | 64, 1,024, 8,192 | 0.530, 0.826, 0.923 | 0.501, 0.795, 0.909 |
| 16 | 64, 2,048, 32,768 | 0.851, 0.867, 0.989 | 0.848, 0.870, 0.989 |

Within one block, independent arithmetic can cross a converged data
exchange. These `inspect` rows retain `effect="fence"` and have
`data_collective=true`. The pass preserves the order of these operations
relative to memory and to each other with `collective` edges. This applies
to single-instruction shuffles, votes, ballots, matches and reductions.
Active-mask reads, warp synchronization, inline SASS, multi-instruction
fences and explicit locks remain boundaries.

On the [warp_loop](../experiments/sm120_schedule/flow.py) workload this
lets the loop counter and predicate run while a shuffle is outstanding.
The following optional 5090 test compares both orders with the same
backend, checks host reference results for 0, 1, 7 and 16 iterations,
then prints paired CUDA graph timings.

~~~sh
SASSLLVM_GPU=1 SASSLLVM_TIMING=1 python3 tests/sassllvm/test_ordering_collectives.py
~~~

Here `native` uses the previous full-fence rule. In three runs of 13
pairs, 32 launches per graph, the median time ratio for the tuned
schedule was 0.910–0.912 at 64 blocks and 256 iterations, and 0.994–0.997
at 1,024 blocks and 128 iterations. The 33-instruction version used 10
GPRs versus 9 for the earlier 35-instruction version. These measurements
apply to this workload and revision. The ratio can change as selection,
allocation or scheduling evolves.

When multiple fixed operands share any physical word, automatic ordering,
`fill`, `hoist`, `fuse` and `tune` keep the current order of conflicting accesses to that
word. This includes inputs tied to an output and overlaps between groups of
different widths. A local operand copy can also write a word held by
a pinned group elsewhere. The ordering pass associates this write with
the bound instruction, so moving the instruction preserves the range
already occupied by the pin. Inspect these edges in each block's
`fixed_dependencies`.
An explicit batch can move entire independent ranges. The allocator checks
the resulting lifetimes and rejects conflicting pins with `live_conflict`.
Pass external bindings as `order(kernel, pins=pins)` before opening a
`Session` with the same bindings. LLVM bindings are always included.

Use an `order` edit in a `preview` to compare the following strategies.

| Strategy | Priority |
|---|---|
| `default` | Prefer long dependence chains among operations estimated ready. |
| `pressure` | Compare the source order with two backward schedules. One minimizes temporary growth in live words. The other finishes shallow subtrees when all choices increase pressure. Compare file limits, peak words and total live words across the block. |
| `reuse` | Prefer ready operations with a shared source in the same position of a matching instruction form. Final slot matching happens after physical allocation. |
| `source` | Preserve the supplied order. In an edit this leaves the current order unchanged. |

An optional `block` names a block in `inspect.blocks`. It limits the
selected permutation, keeping other blocks in their current order.
Liveness, allocation and timing still cover the full CFG, so physical
registers and control codes outside the block may change. The Python
pass accepts the same option, for example
`order(kernel, strategy="pressure", block="bb2", pressure_file="P")`.
The optional `pressure_file` focuses the pressure heuristic on `R`,
`P` or `UR`.

### Interleaving matrix operations and async copies

Recognized matrix instructions and async copies have `effect="fence"`
and remain fixed relative to arithmetic by default. To try placing
independent arithmetic in the gaps, specify `interleave` on an individual
`move` or `order` edit. For example, when the address calculation is
independent of the MMA instruction, try

~~~json
{"op":"move","id":"address","before":"mma","interleave":"matrix"}
~~~

| Mode | Instructions that independent arithmetic may cross |
|---|---|
| `none` | Default. Keep matrix and async copy boundaries. |
| `matrix` | LLVM-generated HMMA, IMMA, QMMA, LDSM and STSM. |
| `async` | LLVM-generated LDGSTS, LDGDEPBAR and fixed-count DEPBAR.LE waits on SB0. |
| `all` | Both groups. |

Use `inspect` with the same `interleave` to display the proposed dependency
edges. Individual rows identify eligible sites through `interleave_group`.
`orders`, `fill` and `hoist` also accept the option and include it in the
returned edits. Python callers can pass it to `order`, `dependencies` and
`validate_order`. A patch records the permission separately for each edit.
It never extends to another move, even in the same transaction.

Every mode keeps these sites ordered relative to each other, memory and
other collectives. Data dependencies, explicit locks, destructive ties,
inline SASS, atomics, volatile accesses and synchronization still apply.
Only single unguarded templates qualify. A copy that includes a protective
prefix of three `@!PT LDS` instructions keeps its full boundary. The
physical scheduler still derives the required waits and issue gaps after
allocation. Compare candidate pressure and test performance on the target
workload. Reducing static stalls can increase runtime.

### Placing PHI saves

The automatic search is available at startup through `--phi-split` or
`Session(k, phi_split=True)`. To compare against the same baseline, start
without that switch. In the [three-stage BF16 example](../llvm-sass/README.md),
use the default order, `--schedule tuned` and `--zero-pairs`.

~~~json
{"op":"preview","candidates":[[{"op":"options","phi_split":true}]]}
{"op":"tune","id":"bb2.v292","objective":"stalls","ids":[],"compact":true}
~~~

Read `summary.allocation.phi_splits` in the full preview. Each record
includes `loop` (block IDs in execution order), `block` (the insertion
block), `header` (the PHI read ID), `current`, `incoming`, `target`,
the `update` site, the selected anchor `before`, and the `rewritten` site
IDs. The synthetic copy's ID and virtual register are both `save`.
`pcs` lists the emitted parts. Use the actual header ID for your input.
`tune` accepts that ID or the outgoing snapshot site and proposes explicit
placements, starting with the latest legal anchor before ranking.

Pass the chosen candidate's `edits`, the current `base` and the preview's
`expected_revision` to `apply`. The following candidates fix the save
immediately before the slot update or earlier in its arithmetic sequence.

~~~json
{"op":"preview","candidates":[[{"op":"place_phi_save","id":"bb2.v292","before":"bb2.85"}],[{"op":"place_phi_save","id":"bb2.v292","before":"bb2.83"}]]}
~~~

Explicit positions in `inspect.phi_saves` remain in force regardless of
the automatic switch. They can increase pressure or issue count. The
allocator validates them against the final batch's order, locks, bindings
and hard reuse constraints. An invalid placement or an eliminated required
save rejects the transaction. Release a fixed position with
`{"op":"release_phi_save","id":"bb2.v292"}` to return to the current
automatic policy. A transfer with an explicit stall floor or wait keeps
its issue site during the search.

`inspect.instructions` and `live` with `stage:"selected"` retain the
original semantic inputs. Use `check` and the default allocated `live`
view for the new copy and its consumers.

~~~json
{"op":"check","ids":[".phi.save.v292"],"compact":true}
{"op":"live","id":".phi.save.v292"}
~~~

### Initial register pressure

The CLI and `compile_ir` use `default` ordering. `Session` preserves the
supplied order by default. Choose an initial strategy with `--order` or
the Python keyword `order_strategy`. `--no-order` is an alias for
`--order source`.

For a constrained register window, try

~~~sh
python3 -m sassllvm llvm-sass/examples/vadd.ll --max-regs 7 --pressure-retry --emit inspect
~~~

`--pressure-retry` or `pressure_retry=True` first attempts allocation
without spilling or rematerializing. Each order can still use the optional
PHI save search. If register pressure prevents allocation, the compiler
tries different legal orders including two tie-breaks for the exhausted
register file. Once ordinary orders are exhausted, eligible kernels also
try `pressure` and `default` with matrix or async interleaving. Those
attempts report `interleave` in the ordering log. The search skips duplicate
permutations. Only after these attempts
can predicate conversion, `--rematerialize` or `--spill` take effect. The first successful
permutation becomes the initial session order. Inspect `initial_ordering`
on `inspect` or `check`, or `compile_ir(...).ordering`, for attempts
and outcomes. This bounded search can still fail on a feasible input.

The retry happens when opening a session. Each subsequent batch keeps its
explicit order. To retry inside an edit, include an `order` edit in that
candidate before requesting pressure relief.

When predicate registers run out, the allocator can save a predicate as
a 0/1 GPR and reconstruct it at the next use. This fallback is enabled by
default. It uses no local memory with `spill=false`. Set
`spill_predicates=False` in Python, pass `--no-spill-predicates` at
startup or include `{"op":"options","spill_predicates":false}` in
a batch to require predicates to stay in the predicate file. GPR spilling
to local memory is controlled independently by `spill`, off by default.

A lock keeps its own copy or constant materialized. Physical registers can
still change unless pinned. Spill and reload instructions can appear between
locked sites. The allocator reports `coalesced`, `rematerialized`, `spills`,
`frame_size`, `pressure`, `peak_at`, `usage` and the final `bindings`.
`predicate_spills` maps predicates to the GPRs carrying their 0/1 values.
An instruction's `pcs` can be empty after coalescing or have multiple entries
for an expanded template. Use `id` and zero-based `part` in physical rows to
track expansions through an edit. These are original template indices, so
omitting a redundant MOV in part 0 leaves the next MOV numbered 1.
`allocation.coalesced_words` records omitted parts. `allocation.word_aliases`
maps a scalar to its vector and lane where the allocator shared their word.
`allocation.copy_aliases` maps equivalent full-width copies to the value
representing their shared group. This sharing is optional. A new pin may
separate the copies again. In `live.regs`, `pinned` follows hard constraints
and ties, while `copy_alias` describes the current allocation.
A word-copy site's
`parts` array corresponds to its `pcs`. A lock or required reuse keeps
the whole template materialized. PC indices change when the layout changes.

### Binding one operand

Use `pin` when every access to the value must use the same physical group.
Use `bind_operand` when an instruction needs a particular register and the
rest of the live range can be allocated freely. Number each of the `uses`
and `defs` lists in `inspect.instructions` from zero. These numbers stay
with the value when a selected form permutes SASS source positions.
For example, the following batch requests the two inputs of an ordinary
scalar subtract in R9 and R8 and its output in R9.

~~~json
[
  {"op":"bind_operand","id":"sub","role":"use","index":0,"base":9},
  {"op":"bind_operand","id":"sub","role":"use","index":1,"base":8},
  {"op":"bind_operand","id":"sub","role":"def","index":0,"base":9}
]
~~~

The [binding pass](editor_bindings.py) inserts typed copies around the site
before allocation. The allocator can coalesce an identity or use extra
registers for a swap. Distinct inputs have to fit together. The same input
at the same base can share a copy with itself. All outputs have to fit
together, and early-clobber or multi-instruction forms need disjoint
inputs and outputs. Values still needed after the instruction remain
live through all writes. A width-two or width-four operand binds the
whole naturally aligned group, including for component access.

`inspect`, `check` and successful edits or previews report the active
`operand_bindings`. Each entry gives the original `reg`, constrained
`value`, file, width, base and verified physical `words` accessed.
`copy` identifies a generated copy, or is null when an existing pin
satisfies the constraint. `copy_pcs` lists emitted copy instructions
and is empty for a coalesced copy. These generated sites appear in
`check` and allocated `live` queries. The selected sites keep their IDs.
Use those IDs for edits. Unbind before changing an operand's base.

Existing pins, including those inherited through ties, take precedence.
By default, binding a different register is rejected. To explicitly
copy an already pinned input for one instruction, try

~~~json
{"op":"bind_operand","id":"sub","role":"use","index":0,"base":9,"copy_pinned":true}
~~~

The original value remains pinned up to and including the semantic
input. The copy must read every word at its current base and write the
full group at a different aligned base. For example, if the source is
in R4, a MOV reads R4 and supplies R9 to `sub`. A second operand cannot
clobber R4 while preparing the inputs. `pinned_base` and `pinned_words`
record the source location. If no direct input still references the
original group, the allocated `live` view appends it to `uses` and labels
it in `retained_uses`. Only the machine rows in `check` show physical
reads. To try such copies during bank search, set `"copy_pinned":true`
on `tune`. This option never permits moving the original pin or copying
a fixed output to a different register.

Changing a locked site or targeting a tied instruction, fixed inline
SASS, read-modify-write or checked sequence is rejected. Output constraints require a straight-line
unconditional definition in a pure, load or inline instruction.
An unsupported operand gives `kind="operand"` and a reason `code`.
The allocator still checks interference, reservations and pressure.
The final machine accesses are checked before publishing a candidate.

For a scalar GPR in a busy bank, `tune` can propose an operand-local
assignment to a free word of opposite parity. It checks locally available
words in the allocated code and groups repeated uses of one value in
one edit batch. Existing bindings remain active. A local move can improve
bank conflicts while adding a copy or a longer dependency chain. Compare
`emitted_count`, stalls and path costs as well as `banks`.

### Reuse constraints

Use `check` to find a producer whose `reuse_info` has a `candidate` or
`marked` operand. Request the indicated slot name from `Ra`, `Rb`, `Rc`.
It names the physical collector input at that part of the selected template,
so changing the template can change which virtual value is retained.
Every candidate resolves the requirement after allocation. It keeps the
producer materialized and rechecks the [assembler's reuse rules](../ASSEMBLER_MANUAL.md#reuse-planning)
after scheduling. Bank-aware allocation also tests proposed color changes
against hard marks. It can choose opposite parities to keep the required
source across a different read of the same slot. This search is bounded.
A missing part, overwritten source or intervening
group end rejects the batch with `kind="reuse"`, the producer, part, slot,
and a reason code. See the row's `reuse_info` for the actual consumer or
an obstacle. A marked operand with a null consumer receives no bank credit.

`reuse:false` disables optional marks. Hard marks still apply. Releasing
a requirement lets the planner choose the slot again if optional reuse is
enabled. Python callers can set immutable baseline constraints through
`Session(kernel, required_reuse={("x", 0): ("Ra", "Rc")})` or the same
argument to `compile_kernel` and `compile_ir`. The JSON form returned by
`inspect` lists the current `required_reuse` and the baseline
`hard_required_reuse`.

### Scoreboard allocation

Use a `scoreboards` edit to compare policies under the same scheduling
profile. The CLI accepts `--scoreboards`, and `Session`, `compile_kernel`
and `compile_ir` accept the Python argument `scoreboards`. The defaults are
`conservative` with `--schedule default` and `grouped` with `--schedule tuned`.

- `conservative` uses the assembler's default allocation and CFG handling.
- `bounded` assumes a converged entry with empty counters, using bounds on
  outstanding claims to share counters across control flow.
- `grouped` uses the same entry contract. It can group outstanding requests
  by their first conflicting access, and it favors delays at loop entry over
  delays repeated at a loop header.

The session reports the active policy in `inspect.scoreboards`,
`check.scoreboards` and candidate summaries. Changing it triggers a fresh
compile, including physical hazard analysis, optional reuse checks, padding
and verification. Existing `wait_for` and `min_stall` edits are reapplied to
the new automatic schedule. Invalid combinations reject the batch.
The policy participates in revision checks even if a particular kernel
has identical controls under both policies.

~~~json
{"op":"preview","candidates":[[{"op":"scoreboards","policy":"conservative"}],[{"op":"scoreboards","policy":"bounded"}]]}
~~~

The [short_mix example](../experiments/sm120_schedule/scoreboard_edit.py)
previews and replays a change from grouped to conservative, checking both
images against the [narrow-load experiment](../experiments/sm120_schedule/narrow-results.md).
Add `--gpu` to validate inputs, outputs and guard regions and collect
paired timings on a 5090. The best choice depends on the grid and data.

~~~sh
python3 experiments/sm120_schedule/scoreboard_edit.py --dump-dir build/short
python3 -m sassllvm build/short/short_mix.ll --schedule tuned \
  --patch build/short/short_mix.patch.json --emit cubin -o build/short/replay.cubin
cmp build/short/short_mix.cubin build/short/replay.cubin
~~~

### Additional waits and minimum stalls

These edits are optional and start from the normal verified schedule
on each compile. Both name a selected instruction and an optional
zero-based `part`. Use `check.rows` to see the emitted parts, physical
PCs and automatic controls. A missing or coalesced part rejects the
edit. To preserve an identity copy, `lock` the selected site first.
Site references follow moves and resolve to the newly selected form
after a template change. The [retiming pass](editor_controls.py)
preserves the group boundaries, reuse bits, scoreboard assignments
and every automatic wait. It rechecks the schedule, assembles the
cubin again and checks the encoded bit changes.

`min_stall` sets a lower bound on the delay **after** the issue. A
new value replaces an earlier bound on the same part. The supported
range is 1–11 with an open issue group and 1–15 with an existing
group end. No floor can reduce the automatic stall. Use `release_stall`
with the same `id` and `part` to return to automatic timing.

`wait_for` accepts an optional `producer_part`, defaulting to 0.
The default field `wr_sb` selects a result claim. Use `rd_sb` for an
actual source-release claim. The wait goes in the target's `req_bits`.
It waits for **all** pending claims sharing that scoreboard. The pass
may raise the delay on the latest co-claim to maintain the two-cycle
claim-to-wait gap. It never allocates a new claim. A wait already
present at the target satisfies the request and remains automatic
after `release_wait`.

The producer must precede the target in the same selected block and
the same physical block. Intervening waits on the counter, guarded
instructions, control transfers, barriers and asynchronous protocols
can prevent a placement. The pass excludes fixed controls, drains
and counters used for protocols such as LDGSTS groups. It also checks
first-access restrictions of outstanding constant loads. A rejected
constraint has `kind="controls"` and a reason `code`.

For example, preview a wait between two contending increments without
executing the kernel.

~~~python
from pathlib import Path
from sassllvm import select_ir
from sassllvm.editor import Session

ir = Path("experiments/sm120_schedule/ticket_overlap.ll").read_bytes()
s = Session(select_ir(ir), order_strategy="default", schedule_mode="tuned")
rows = s.dispatch({"op": "check"})["rows"]
x, y = [r for r in rows if r["mnemonic"] == "ATOMG"][:2]
edits = [{"op": "min_stall", "id": x["id"], "cycles": 2},
         {"op": "wait_for", "id": y["id"], "producer": x["id"]}]
trial, = s.dispatch({"op": "preview", "candidates": [edits],
                     "ids": [x["id"], y["id"]]})["candidates"]
assert trial["ok"], trial.get("error")
print(trial["control_overrides"], trial["changes"]["rows"])
~~~

`control_overrides` in `inspect`, `check` and successful transactions
reports the actual PC and stall for each active requirement. Waits
include the board number, producer PC, whether a bit was added and
any `gap_fix` for a shared claim. Compact candidate and apply replies
give only `control_override_count`. Even an already satisfied constraint
affects the revision and persists in a patch. Compare `trace` under a
supplied latency scenario and use explicit validation for performance
measurements. Contention and the cost of serialization depend on the
actual workload. The [four-increment measurements](../experiments/sm120_schedule/ticket-results.md)
show both improvements and regressions as contention changes.

## Checked local SASS

Use `rewrite` to replace one pure scalar low-word integer instruction.
Original output `$0` and inputs `$1`, `$2`, … keep their numbers. A private
temporary `$t0` can hold a partial result. For an add of two registers, try

~~~json
{"op":"rewrite","id":"add","temps":1,"sass":"MOV $t0, $1; IMAD $0, $t0, 1, $2"}
~~~

Use `insert` to put a private sequence before an anchor. A fresh ID names
the sequence. `uses` is a list of vregs already read by the anchor. Each
must be a scalar GPR. The inputs start at `$0`, and writes are confined to
the declared private temporaries. With no inputs or temporaries, `NOP` can
provide a timing slot.

~~~json
{"op":"insert","id":"probe","before":"add","uses":["a","b"],"temps":1,"sass":"IADD $t0, PT, $0, $1; NOP"}
~~~

An insert fixes both positions until restored. Use
`{"op":"restore","id":"probe"}` to remove the insert or
`{"op":"restore","id":"add"}` to recover the previously selected form.
Scratch vregs such as `probe.tmp0` can be pinned. Unpin them before restoring.

The [sequence checker](editor_sequences.py) accepts up to 16 operations and
eight private 32-bit GPRs. It recognizes `NOP`, register `MOV`, `MOV32I`,
`IADD` with carry discarded into PT, `IADD3` and low `IMAD`. Use plain
register sources or RZ. Source B of an add may be negated. A single source
literal can occupy source B or IMAD source C. Decimal and
hexadecimal literals in the signed or unsigned 32-bit range are accepted.
Every declared output must be initialized. Only validated tokens enter the
assembler. The allocator keeps scratch and multi-instruction outputs separate
from the inputs. One operation can overwrite a dying input.

The checker also understands these bit operations.

| Form | Restrictions |
|---|---|
| `LOP3.LUT $0,$1,$2,$3,0xca,!PT` | 8-bit truth table, no predicate output. The second source can be an immediate. |
| `SHF.R.S32.HI $0,RZ,16,$1` | `L` or `R`, optional `.W`, `U32` or `S32`, optional `.HI`, immediate amount 0–63 or RZ. |
| `PRMT $0,$1,0xbb32,RZ` | Default byte permutation with a 16-bit immediate selector. |
| `BREV $0,$1` | Full 32-bit bit reversal. |

For example, replace an arithmetic right shift by 16 with a byte
permutation that repeats the original sign bit in the upper two bytes.

~~~json
{"op":"rewrite","id":"shift","sass":"PRMT $0,$1,0xbb32,RZ"}
~~~

For arithmetic rewrites the checker compares formal polynomials modulo
2³², including the low half of a constant left shift as multiplication
by a power of two. It limits degree to 16 and term count to 128. Matching
coefficients prove equality for every input word. Rewrites involving other
bit operations use [reduced ordered binary decision diagrams](editor_bits.py)
for all 32 output bits. This second checker allows additions and constant
IMAD multipliers, with a budget of 16,384 nodes and 65,536 conditionals.
It returns the node count with a successful proof. A mismatch rejects the
edit with `kind="equivalence"` and a counterexample when one can be found.
A null counterexample records an inconclusive check such as a proof budget
overrun. Such an edit is rejected even if specific test vectors match.
This check covers only the listed operations. The compiler and any caller
constructing a `Kernel` are responsible for the equivalence of declared
`choices` and for complete effect and operand declarations.

### Replacing a region

Use `region` with two through eight consecutive instruction IDs in one
block. The reply's `edit` contains equivalent source text using `$0` for
the final result, `$1` onward for inputs in first-use order, and `$t0`
onward for intermediate values. Keep `ids` and `uses` intact. Change
`sass` and `temps` to describe the proposed implementation.

For example, suppose two successive instructions `mul` and `add` compute
`x = a * b` and `y = x + c`, with no other use of `x`. The response to
`{"op":"region","ids":["mul","add"]}` identifies `y` as the output
and `x` as internal. An agent can preview this edit to fuse both operations.

~~~json
{"op":"rewrite_region","ids":["mul","add"],"uses":["a","b","c"],"temps":0,"sass":"IMAD $0,$1,$2,$3"}
~~~

The [region checker](editor_regions.py) accepts at most four external
inputs and 16 original operations. Each member must be a supported pure
scalar instruction with one fresh result. No intermediate may appear
outside the region, even in a different block. Named LLVM bindings and
pins on intermediate values prevent elimination. Pins on inputs and the
final output remain in force. Sites with operand bindings, explicit reuse
requirements, locks or other active sequences are excluded.

The final ID carries the new sequence. Earlier IDs remain visible with
empty `pcs` and each member's `region` field names the final ID. The
entire span retains its position until restored. Use
`{"op":"restore","id":"add"}` to recover the selected templates and
intermediate registers. The [integration test](../tests/sassllvm/test_editor_regions.py)
uses this interface to replace four scalar LLVM operations with a byte
permutation and an integer multiply-add, and verifies the exact results.

### Finding replacements

Use `fuse` to search backward from one result and preview replacements
without specifying the producer IDs or the SASS. For the multiply-add
above, try the following query.

~~~json
{"op":"fuse","id":"add","depth":4,"objective":"size","compact":true,"ids":[]}
~~~

The response includes both source orders of IMAD. To try one, use the
candidate's entire `edits` array with `preview`, `validate` or `apply`. It
can begin with moves that bring the producers together before the final
operation. These moves preserve fixed register dependencies and go
through the same order checks as a hand-written batch. Restoring a region
recovers the instructions in their moved positions.

The [search](editor_fusion.py) tries connected groups of 2 to `depth`
instructions in one block, up to 32 groups. The default depth is 4,
with accepted values from 2 through 8. It recognizes small sums and
products modulo 2³², powers of two, bitwise functions expressible by
one LOP3, byte copies and sign extensions, shifts, rotates and bit
reversal. For two inputs a constant mask can select different Boolean
operations at different bit positions. Each result must still pass the
ordinary region proof, allocation, scheduling and encoding checks.

`search.examined` counts groups tried. `search.matched` counts groups
with proposed forms before verification. `search.truncated` reports the
32-group bound and `search.skipped` gives at most eight examples of
excluded groups with reasons. Candidate pagination applies after this
search. An empty page can mean that no recognized form fit the group
or that a limit prevented exploration. Use `region` to try a specific
proposal directly.

The [end-to-end test](../tests/sassllvm/test_editor_fusion.py) discovers
two replacements in an interleaved LLVM kernel, serializes the moves and
rewrites, then checks 256 output words on each enabled execution backend.

Other failures include `order` with the violated edge, `live_conflict` for
overwriting a still-needed value, `pressure` for insufficient registers,
`allocation` for invalid groups or reservations, `sequence` for excluded
syntax or effects, and `compile` for encoding or scheduling failures.

## Reading the measurements

The `issue` field is the sum of encoded stalls from the start of the
physical block. `distance` and `idle_before` refer to the previous local
issue. At a block entry use the block's `incoming` edges instead. `limits`
contains tight constraints longer than one cycle, including the physical
connector rule, required distance and one shortest witness path. A repeated
PC in a path crosses a backedge. `static_stall_sum` counts each reachable
instruction once, including its trailing stall. A branch can skip part of
that sum or repeat it.

`waits` groups possible reaching claims by physical scoreboard. Each claim
identifies its producer, release or completion field, physical words,
direct conflicts and shortest encoded elapsed time. Joins union possible
claims. A guarded wait may leave obligations live. The actual schedule verifier
also checks placement and first-access rules.

The following request supplies hypothetical event latencies in cycles.

~~~json
{"op":"check","scenarios":{"example":{"LDG":80,"*.rd_sb":6,"*.wr_sb":12}}}
~~~

The same `scenarios` map works with `preview`, `apply`, `fill`, `hoist`, `fuse`, `orders` and `tune`.
`LDG` denotes `LDG.wr_sb`. Use `LDG.rd_sb` for source release. A field-specific
key takes priority over a mnemonic, then `*.wr_sb` or `*.rd_sb`, then `*`.
A claim's `remaining` subtracts its shortest encoded elapsed time without
crediting dynamic waits. Missing latencies stay unknown. Changing scenarios
on a verified image reuses the physical dependency analysis and recomputes
the costs of its paths and outstanding claims. This also works for cached
candidates before committing an edit.

To model different return times for two loads on the same scoreboard,
override one instruction in `sites`. Here the first load takes 250 cycles
and other LDG results take 48. Use the current physical rows from `check`
to find the actual IDs, parts and mnemonics for your kernel.

~~~json
{"op":"trace","path":1,"scenario":"one_miss","scenarios":{"one_miss":{"*":12,"LDG":48,"sites":[{"id":"bb2.3","part":0,"mnemonic":"LDG","wr_sb":250}]}}}
~~~

Each override requires an `id` and at least one of `wr_sb` or `rd_sb`.
These values take precedence over all mnemonic and wildcard defaults.
`part` defaults to zero and refers to the original template, including
when another part was removed. The optional `mnemonic` guard checks the
base mnemonic. The same override follows the site through reordering and
register allocation, even if its physical PC or scoreboard number changes.
An unclaimed field incurs no delay. A missing or eliminated site, duplicate
override or mnemonic mismatch fails the affected request or candidate with
`kind="scenario"`. Use one override per site and part.

`paths` estimates a linear trace, distinct arms of an acyclic CFG, or a
repeated route through a loop. The [trace builder](editor_paths.py) follows the
physical successors. For an acyclic function it enumerates at most 16
entry-to-exit paths. When more paths exist, `truncated:true` marks the
returned subset. Each `choices` entry names a branch ID, part and edge
kind. For example, `vadd` has a short `branch` path that skips both loads
and a `next` path that reads and stores vector elements. The costs of
different paths are separate. The trace builder does not determine whether
branch predicates can take a given combination of outcomes.

For cyclic code, the [estimator](editor_scenarios.py) propagates issue
and completion clocks, including outstanding claims across iterations.
It uses the maximum cycle mean of the loop's clock transfer to estimate
steady-state cycles per iteration. It considers up to 16 paths from
the header to each latch. If several routes reach a latch,
`iteration_pattern="repeat"` means the reported iteration always takes
that particular route. A loop that sometimes skips a load therefore has
separate estimates for always executing and always skipping that load.
Use `path` to rank alternatives for either route. The model assumes
that every claim and wait on that trace executes.

Inner loops can have estimates even when an outer loop reports
`unsupported="nested backedge"`. DRAIN, dynamic or mixed-producer
threshold waits and opaque calls also have no scenario estimate. Warp
divergence, contention, predicate outcomes, cache behavior and extra
control-transfer time remain outside this model.

### Periodic loop paths

If a loop alternates between routes, supply the path indices for a whole
period. For example, an iteration taking path 1 followed by an iteration
taking path 0, repeated indefinitely, uses `"pattern":[1,0]`.
The [alternating example](../llvm-sass/examples/alternating.ll) adds
a loaded value on even iterations and multiplies on odd iterations.
Launch its editor with

~~~sh
python3 -m sassllvm llvm-sass/examples/alternating.ll --schedule tuned --interactive
~~~

Use `check` to confirm which arm contains the LDG, then try

~~~json
{"op":"check"}
{"op":"check","pattern":[1,0],"scenarios":{"hot":{"*":12,"LDG":80}}}
{"op":"trace","pattern":[1,0],"scenarios":{"hot":{"*":12,"LDG":80}},"scenario":"hot"}
{"op":"orders","objective":"cycles","pattern":[1,0],"scenarios":{"hot":{"*":12,"LDG":80}},"scenario":"hot"}
~~~

The indices must name 1 to 64 concrete loop paths in the baseline
`check.paths`, all returning to the same header. Repeated indices and
different latches are allowed. Omit `path` when using `pattern`. The
request appends a temporary trace to `paths`. The cycle objective ranks
that trace and matches its phases across edits by branch and latch IDs.
The search client carries the new indices into the next round. The
pattern belongs to the request and does not appear in the patch.

`cycles`, `encoded_cycles` and `wait_cycles` cover a full period.
`cycles_per_iteration` gives the mean for that period. The estimator
propagates event clocks across each backedge, including the final edge
back to phase zero. A load in one iteration can still be outstanding
after a skipped use in the next. Reordering the same set of phases can
therefore change total cost. The caller supplies the intended sequence
of outcomes and remains responsible for whether it can occur.

In the trace, `phase` indexes the supplied pattern and `step` indexes an
issue within the full period. Claims and deferred commits carry the
producer's phase and step. Their `iteration` counts original loop
iterations relative to the current instruction. For example, a load
from two iterations earlier has `iteration:-2` even if that crosses the
period boundary.

For a bounded search over the same alternating path, run

~~~sh
python3 -m sassllvm.editor_optimize --objective cycles --pattern '[1,0]' \
  --latencies '{"*":12,"LDG":80}' --budget 8 -- llvm-sass/examples/alternating.ll --schedule tuned
~~~

### Async copy groups

For different copy-group latencies, use separate `sites` entries for the
LDGDEPBAR commits. The group keeps the latency of its own commit across
iteration boundaries. Individual LDGSTS source releases can be priced
separately through `rd_sb` on the copy instructions.

For an immediate `DEPBAR.LE` on a dedicated `LDGDEPBAR.wr_sb` stream,
the [estimator](editor_groups.py) counts committed groups. One commit
can include several copies. An immediate threshold of one allows the
newest group to remain in flight while waiting on older ones. This
uses the [measured sm_120 group ordering](../notes/sm120/instr/depbar.md#measured-behaviour).
The threshold and ordinary full waits can share a single issue.

With `llvm-sass/examples/staged_mma.ll`, try

~~~json
{"op":"trace","scenario":"copy","scenarios":{"copy":{"LDGDEPBAR":80,"*":12}}}
~~~

The table assumes 80 cycles from each commit to completion. The
`LDGSTS.rd_sb` events for releasing source registers are separate.
`ordered_waits` shows how many group obligations each positive threshold
retires and retains. On the first `DEPBAR.LE`, `claims` identifies the
older commit and `group_wait.deferred` identifies the newer one. The next
full drain waits on the newer commit only. Retained groups may have
completed early. Here the counts describe logical obligations, independent
of estimated time. In `check.rows`, which combines possible incoming paths,
the residual wait for a partial drain remains unknown.

In a loop the estimator carries the ordered queue across iterations.
For example, a stream with one commit each iteration followed by a
threshold of three can wait for a producer with `iteration:-3`. Estimates
assume the specified route or pattern and commit latencies repeat.
They exclude limits on hardware queue capacity and arrival order of the
individual copies within a group.

### Attributing waits to producers

To see where the estimated cycles go, first choose a path from `check`.
Use the same path index and scenario names as for the `cycles` objective.
This example compares the reading path of `vadd` with a pressure-oriented
order, assuming 80 cycles for global results and 12 for all other events.

~~~json
{"op":"trace","path":1,"scenarios":{"cold":{"LDG":80,"*":12}},"scenario":"cold","edits":[{"op":"order","strategy":"pressure"}]}
~~~

`trace` is read-only. The top-level result explains the current schedule.
Include `edits` for a `candidate` matched by the same branch decisions
and latch. A successful candidate has its own prospective revision and a
`delta` for the full route. Check `candidate.ok` separately. An unknown
latency, unsupported timing path or invalid edit can prevent the
comparison while leaving the original trace available.

Each row follows the selected path, including jumps across blocks.
`arrival` is the previous issue plus its encoded stall, starting at
cycle zero. It already includes delays at earlier waits. `issue` follows
any scoreboard wait at this instruction. `wait_cycles` is their difference
and `distance` is the time from the preceding issue. The path total
`cycles` is `encoded_cycles` plus the sum of `wait_cycles`, including the
last encoded stall. `delayed_issues` counts positive waits.

`claims` lists events drained here on the chosen path. Each has a producer
ID, part, physical PC, scoreboard, field, issue and due times, and time
remaining on arrival. If two loads on the same board are 97 and 98 cycles
from completion, the wait costs 98 cycles. Only the second load is
`limiting`. Ties can have several limiting events. Use `compact:true` for
only the limiting events in each row. The `ids`, `offset`, `limit` and
`around` filters work on trace rows. They leave full-route totals intact.

For a loop, the [timeline](editor_trace.py) solves for steady-state
completion times at the iteration boundary and replays one preceding
iteration to identify outstanding producers. A claim from the preceding
iteration has `iteration:-1` and a negative `issued` time. A recurrence
spanning several iterations can give a fractional number of cycles per
iteration. In this case the displayed issue times belong to a periodic
solution at the average rate. Individual hardware iterations can differ.

`banks` counts [static register read demand](allocation_banks.py).
`conflicts` sums extra parity-bank row services beyond the first at each
PC. `hot_conflicts` assumes matching encoded reuse marks hit. Per-row
`reuse` lists the actual marked producer slots and `banks.reused` lists
the consumer words credited by the model. `tune` sorts successful trials by
hot conflicts, hot read demand, cold conflicts, static stall sum and GPR
usage. Measure hardware time separately before drawing performance conclusions.

### Comparing dense register reads

`read_overlap` is an optional [single-warp diagnostic](ALLOCATION.md#comparing-dense-read-streams).
It estimates how adjacent reads can share bank capacity, assuming the
inputs are already available. It has no effect on automatic allocation,
timing or ranking. Use it only on contiguous, independent FFMA, FADD
or FMUL instructions in one physical block. Each must be unconditional
with stall 1, no scoreboard claims or waits, and no reuse within or
into the window. Each instruction reads distinct scalar GPRs. It may
write RZ or a destination separate from all inputs. Repeated writes
to a destination must be at least 16 instructions apart.

Specify **inclusive** endpoints as instruction IDs for part zero or
objects with `id` and `part`. `candidates` accepts the same batches as
`preview`. Members may move together or change order. A new copy in
the middle, elimination of a member or a changed number of parts for
a member invalidates the comparison. Instructions outside the window
are excluded from the estimate. Compare the full kernel separately.

~~~python
from sassllvm import select_ir
from sassllvm.editor import Session

body = "FFMA RZ,$0,$2,$1; FFMA RZ,$3,$2,$1; " * 8
source = """
define void @probe(i32 %a, i32 %b, i32 %c, i32 %d) {
  call void asm sideeffect "IADD3 RZ,$0,$1,$2; MOV RZ,$3; BODY",
      "r,r,r,r"(i32 %a, i32 %b, i32 %c, i32 %d)
  ret void
}"""
kernel = select_ir(source.replace("BODY", body))
inst = next(i for i in kernel.instructions if i.effect == "inline")
a, b, c, d = inst.uses
s = Session(kernel, pins={a: 0, b: 1, c: 4}, reuse=False, bank_aware=False)
result = s.dispatch({"op": "read_overlap", "compact": True,
                     "first": {"id": inst.id, "part": 2},
                     "last": {"id": inst.id, "part": 17},
                     "candidates": [[{"op": "pin", "reg": d, "base": 3}]]})
assert result["ok"], result.get("error")
trial, = result["candidates"]
assert trial["ok"], trial.get("error")
print(result["baseline"], trial["window"], trial["delta"])
~~~

The setup operations consume argument loads first. The next 16 FFMA
instructions have 32 `serial_cycles` in both layouts. Moving the fourth
input to R3 balances the `even` and `odd` read counts at 24 words each.
The estimated `cycles` goes from 32 to 24. `floor` is a lower bound
and `cycles_per_op` is the estimated average. Omit `compact` to inspect
each row's cumulative `cycles` and `slots` for Ra, Rb and Rc in order,
with `E` for even, `O` for odd and `-` for unused.

Unsupported windows return `kind="read_overlap"`, a reason `code`,
`detail`, the model's `assumptions` and the offending PC and site when
known. A candidate outside the model can still compile successfully.
Use ordinary `preview` to compare its full schedule.

### Inspecting possible writeback conflicts

`check.writeback` reports the number of matching static load windows
(`window_count`), the subset with `conflicts`, and the maximum number of
same-bank writes in a window (`peak`). The [model](allocation_writeback.py)
assumes a hot scalar `LDG.E` followed by a dense sequence of independent
writes. A matching load row has a `writeback` object with its bank and
physical register, the waiting consumer, and the writers at issue offsets
28 through 32. A conflict means all five writes target the load's bank.
This observation covers a narrow measured pattern. A missing window gives
no prediction for that load.

Use `Session(kernel, writeback_aware=True)` to enable the allocator's
optional preference from the start, or compare against the default using

~~~json
{"op":"preview","candidates":[[{"op":"options","writeback_aware":true}]]}
~~~

`delta.writeback` compares the two final schedules regardless of the
setting. Check that the windows still cover the same loads. When enabled,
`inspect.allocation.initial_writeback` and `inspect.allocation.writeback`
summarize the tentative and final schedules. Additional stall or wait edits
are reflected in the final schedule only. The initial
summary can be null when its tentative schedule failed. A `tune` query
on a conflicting load tries enabling this option. Existing hard pins and
required reuse marks still apply.

## Tests

~~~sh
python3 -m unittest discover -s tests/sassllvm -p 'test_ordering*.py'
python3 -m unittest discover -s tests/sassllvm -p 'test_editor*.py'
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 -m unittest discover -s tests/sassllvm -p 'test_editor*.py'
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 python3 tests/sassllvm/test_ordering_stress.py
~~~

The last two commands require the compiled target and an sm_120 GPU.
Editor tests check vector, loop and inline kernels across 192 combinations
of initial options and random dependency-preserving batches, including
exact cubin replay. Another twelve sessions each preview and apply twenty
successive batches. They check rollback on rejection, replay a cumulative
checked patch every five batches and verify the final output on-device.
The ordering stress test generates eight LLVM reduction
trees and their integer reference results. It checks 64 combinations of
ordering strategy, register budget and scheduling mode on-device both
before and after a coordinated batch of edits. The operand binding
stress test runs 64 further combinations with 14 local constraints per
kernel. It swaps the inputs of a comparison, keeps both originals live,
and exercises register pairs, predicates, uniform descriptors, spilling
and rematerialization under 10- and 16-GPR budgets. The CPU fusion stress
test checks all 256 LUT tables with a second Boolean operation, all
64 immediate left shift counts in both clamp and wrap modes, and
31 funnel shifts built from disjoint high and low parts. The instruction
test compares 2,304 accepted constant rewrites against independently
computed host values. It includes all shift directions, half selectors,
signedness, wrap modes and counts through 63, all 256 LUTs, byte selectors
and integer add and multiply-add forms. With both environment flags set
it runs every case on-device in both schedule modes.
The control tests run the four-increment kernel at six different degrees
of contention in both schedule modes. Stress mode exercises all eight
combinations of waits between adjacent atomics.

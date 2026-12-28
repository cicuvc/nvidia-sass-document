"""JSON request/response API for editing a selected sm_120 kernel.

Each accepted candidate takes the normal allocation, scheduling and cubin
verification path. No state is published until every stage has succeeded.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
import json
import re
from threading import Lock

from .allocation import AllocationError, LiveConflict, RegisterPressureError
from .constraints import merge_constraints
from .editor_bindings import OperandError, materialize, verify_operands
from .editor_controls import CONTROL_EDITS, ControlError, retime
from .editor_edits import EditError, Plan, change, fields, interleave_option, operation
from .editor_fusion import fusion_edits
from .editor_latency import ScenarioError, difference
from .editor_live import live_view
from .editor_overlap import ASSUMPTIONS as OVERLAP_ASSUMPTIONS, OverlapError, Window
from .editor_paths import path_changes
from .editor_patterns import matching_pattern, with_pattern
from .editor_regions import region
from .editor_scenarios import project, validate_scenarios
from .editor_search import fill_edits, hoist_edits, order_edits, rank_options, rank_trials, tune_edits
from .editor_sequences import SequenceError, Unproved
from .editor_timing import explain
from .editor_trace import timeline
from .editor_validation import DEFAULT_BYTES, DEFAULT_TIMEOUT, Executor, ValidationError, timing_options
from .editor_views import (
    VIEW_FIELDS, allocation, allocation_counts, check_view, inspect_view, trace_view, transaction_view,
)
from .model import Kernel
from .ordering import OrderError
from .ordering_retry import compile_ordered
from .pipeline import DEFAULT_SCOREBOARDS, Compiled, compile_kernel, retain_sites
from .reuse import ReuseError, normalize, records


# Required and optional fields in addition to the common request envelope.
_RANK = ("objective", "pressure_file", "scenario", "path")
_OPERATIONS = {
    "check": ((), VIEW_FIELDS),
    "apply": (("edits",), ("focus", "expected_revision")),
    "preview": (("candidates",), ("focus", *_RANK)),
    "orders": ((), ("block", "focus", "interleave", *_RANK)),
    "fill": (("before",), ("offset", "limit", "depth", "interleave", *_RANK)),
    "hoist": (("id",), ("offset", "limit", "depth", "interleave", *_RANK)),
    "fuse": (("id",), ("offset", "limit", "depth", *_RANK)),
    "tune": (("id",), ("offset", "limit", "copy_pinned", *_RANK)),
}


class StaleRevision(EditError):
    pass


class TargetMismatch(EditError):
    def __init__(self, expected, actual, target="candidate"):
        self.expected, self.actual, self.target = expected, actual, target
        super().__init__(f"expected {target} revision {expected}, got {actual}")


def _expected(request):
    expected = request["expected_revision"]
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise EditError("expected_revision needs the prospective revision from a preview")
    return expected


def _error(exc):
    data = {"ok": False, "error": str(exc)}
    if isinstance(exc, StaleRevision):
        data["kind"] = "stale_revision"
    elif isinstance(exc, TargetMismatch):
        data.update(kind="target_mismatch", expected_revision=exc.expected, target=exc.target)
        data[f"{exc.target}_revision"] = exc.actual
    elif isinstance(exc, ValidationError):
        data.update(exc.fields)
    elif isinstance(exc, ScenarioError):
        data["kind"] = "scenario"
    elif isinstance(exc, OverlapError):
        data.update(exc.fields)
    elif isinstance(exc, ControlError):
        data.update(kind="controls", code=exc.code, detail=exc.detail)
        if exc.site:
            data.update(id=exc.site.id, part=exc.site.part)
    elif isinstance(exc, Unproved):
        data.update(kind="equivalence", counterexample=exc.witness)
    elif isinstance(exc, SequenceError):
        data["kind"] = "sequence"
    elif isinstance(exc, EditError):
        data["kind"] = "invalid_edit"
    elif isinstance(exc, OrderError):
        data.update(kind="order", edge=asdict(exc.edge))
    elif isinstance(exc, ReuseError):
        data.update(kind="reuse", producer=exc.producer, part=exc.part, pc=exc.pc,
                    slot=exc.slot, code=exc.code, detail=exc.detail)
    elif isinstance(exc, OperandError):
        data.update(kind="operand", id=exc.site, role=exc.role, index=exc.index,
                    code=exc.code, detail=exc.detail)
    elif isinstance(exc, LiveConflict):
        data.update(kind="live_conflict", site=exc.site, values=list(exc.values))
    elif isinstance(exc, RegisterPressureError):
        data.update(kind="pressure", file=exc.file, values=list(exc.values))
    elif isinstance(exc, AllocationError):
        data["kind"] = "allocation"
    else:
        data["kind"] = "compile"
    return data


def _check(compiled, scenarios):
    report = explain(compiled.machine, compiled.ids, scenarios,
                     latency_profile=compiled.latency_profile,
                     writeback=compiled.allocation.writeback,
                     coalesced_words=compiled.allocation.coalesced_words)
    text = compiled.sass.splitlines()
    sources = {i.id: i for i in compiled.allocation.kernel.instructions}
    padding = compiled.padding
    for inst, row in zip(compiled.machine.instructions, report["rows"], strict=True):
        site = row["id"]
        if site in padding:
            origin, flags = padding[site], 0
        elif site in sources:
            origin, flags = sources[site].origin, sources[site].flags
        else:
            raise ValueError(f"physical instruction {inst.id} has unknown source {site!r}")
        row.update(sass=text[inst.line - 1].strip(), origin=origin, flags=flags)
    report.update(allocation=allocation(compiled), verified=True, schedule_mode=compiled.schedule_mode,
                  scoreboards=compiled.machine.cfg_scoreboards)
    return report


@dataclass
class _Snapshot:
    """One verified image and its last scenario-dependent diagnostics."""
    compiled: Compiled
    revision: str
    operands: list[dict] = field(default_factory=list)
    overrides: list[dict] = field(default_factory=list)
    automatic: Compiled | None = None
    scenarios: dict | None = None
    report: dict | None = None

    def check(self, scenarios):
        if self.scenarios != scenarios:
            self.report = (_check(self.compiled, scenarios) if self.report is None
                           else project(self.report, scenarios))
            self.scenarios = deepcopy(scenarios)
        return self.report


def _summary(report):
    metrics = ("schedule_mode", "scoreboards", "static_stall_sum", "paths", "banks", "writeback", "reuse_marks")
    return {k: report[k] for k in metrics} | {
        "emitted_count": len(report["rows"]),
        "allocation": {k: v for k, v in report["allocation"].items() if k != "bindings"}}


def _comparison(before, after):
    old = {(r["id"], r["part"]): r for r in before["rows"]}
    new = {(r["id"], r["part"]): r for r in after["rows"]}
    rows = [{"id": key[0], "part": key[1], "before": old.get(key), "after": new.get(key)}
            for key in old | new if old.get(key) != new.get(key)]
    a, b = before["allocation"]["bindings"], after["allocation"]["bindings"]
    bindings = {v: {"before": a.get(v), "after": b.get(v)} for v in sorted(a.keys() | b.keys())
                if a.get(v) != b.get(v)}
    delta = {k: after[k] - before[k] for k in ("static_stall_sum", "reuse_marks")}
    delta["emitted_count"] = len(new) - len(old)
    delta["banks"] = {k: after["banks"][k] - n for k, n in before["banks"].items()}
    delta["writeback"] = {k: after["writeback"][k] - before["writeback"][k]
                          for k in ("conflicts", "peak", "window_count")}
    delta["paths"] = path_changes(before["paths"], after["paths"])
    previous, current = before["allocation"], after["allocation"]
    changes = {k: {f: current[k][f] - n for f, n in previous[k].items()}
               for k in ("pressure", "usage")}
    counts = allocation_counts(current)
    changes.update({k: counts[k] - n for k, n in allocation_counts(previous).items()})
    changes["frame_size"] = current["frame_size"] - previous["frame_size"]
    delta["allocation"] = changes
    return {"scope": "kernel", "verified": True, "summary": _summary(after),
            "delta": delta, "changes": {"rows": rows, "bindings": bindings}}


def _focus(request):
    if "focus" not in request:
        return None
    item = request["focus"]
    if isinstance(item, str):
        return item, None
    if (isinstance(item, dict) and item.keys() == {"id", "part"} and isinstance(item["id"], str)
            and type(item["part"]) is int and item["part"] >= 0):
        return item["id"], item["part"]
    raise EditError("focus needs an instruction ID or an object with id and a nonnegative part")


def _target(rows, focus):
    site, part = focus
    return next((r for r in rows if r["id"] == site and (part is None or r["part"] == part)), None)


def _options(request):
    op = request["op"]
    if op not in _OPERATIONS:
        raise EditError(f"unknown request operation {op!r}")
    required, optional = _OPERATIONS[op]
    fields(request, required, ["base", "scenarios", "pattern", "ids", "compact", *optional])
    if type(request.get("compact", False)) is not bool:
        raise EditError("compact must be a boolean")
    scenarios = request.get("scenarios", {})
    validate_scenarios(scenarios)
    return scenarios, _focus(request)


class Session:
    """An edit session over one valid kernel. See EDITING.md for the wire format."""

    def __init__(self, kernel: Kernel, *, pins=None, reserved=None, max_regs=254,
                 bank_aware=True, reuse=True, writeback_aware=False, rematerialize=False, spill=False,
                 spill_predicates=True, phi_split=False,
                 schedule_mode="default", scoreboards=None, required_reuse=None, order_strategy="source",
                 pressure_retry=False, allow_execution=None, execution_timeout=DEFAULT_TIMEOUT,
                 validation_bytes=DEFAULT_BYTES):
        options = dict(bank_aware=bank_aware, reuse=reuse, writeback_aware=writeback_aware,
                       rematerialize=rematerialize, spill=spill, spill_predicates=spill_predicates,
                       phi_split=phi_split)
        if any(type(v) is not bool for v in options.values()):
            raise ValueError("compiler switches must be booleans")
        self._max_regs = max_regs
        self._schedule_mode = schedule_mode
        self._executor = Executor(allow_execution, execution_timeout, validation_bytes)
        pins, reserved = merge_constraints(kernel, pins, reserved)
        required = normalize(required_reuse)
        kernel, compiled = compile_ordered(
            replace(kernel, regs=kernel.regs.copy()), order_strategy=order_strategy,
            pressure_retry=pressure_retry,
            pins=pins, reserved=reserved, required_reuse=required, max_regs=max_regs,
            schedule_mode=schedule_mode, scoreboards=scoreboards, **options)
        self._initial_ordering = deepcopy(compiled.ordering)
        self._initial = Plan(
            kernel, pins,
            {f: words for f, words in reserved.items() if words},
            options, {}, set(), required_reuse=required, scoreboards=compiled.machine.cfg_scoreboards)
        self._catalog = {i.id: (i.text, *i.alternatives) for i in kernel.instructions}
        self._plan = self._initial
        self._original = self._revision(self._plan, compiled)
        self._original_image = compiled.cubin if allow_execution else None
        self._reference_cache = None
        self._current = _Snapshot(compiled, self._original)
        self._previews = OrderedDict()
        self._history = []
        self._lock = Lock()

    @property
    def kernel(self):
        return replace(self._plan.kernel, regs=self._plan.kernel.regs.copy())

    @property
    def compiled(self):
        return self._current.compiled

    @property
    def revision(self):
        return self._current.revision

    @property
    def pins(self):
        return self._plan.pins.copy()

    @property
    def reserved(self):
        return self._plan.reserved.copy()

    @property
    def required_reuse(self):
        return self._plan.required_reuse.copy()

    @property
    def operand_bindings(self):
        return self._plan.operand_bindings.copy()

    def _revision(self, plan, compiled):
        snapshot = asdict(plan)
        # Preserve revisions of pre-existing kernels when a new switch
        # uses its default and the generated code is unchanged.
        for name in ("constant3", "private_bytes"):
            if not snapshot["kernel"][name]:
                del snapshot["kernel"][name]
        if not plan.options["writeback_aware"]:
            snapshot["options"].pop("writeback_aware")
        if not plan.options["phi_split"]:
            snapshot["options"].pop("phi_split")
        if not plan.phi_saves:
            snapshot.pop("phi_saves")
        if compiled.allocation.phi_splits:
            snapshot["phi_splits"] = [asdict(s) for s in compiled.allocation.phi_splits]
        if plan.options["spill_predicates"]:
            snapshot["options"].pop("spill_predicates")
        if not plan.controls:
            snapshot.pop("controls")
        if plan.scoreboards == DEFAULT_SCOREBOARDS[self._schedule_mode]:
            snapshot.pop("scoreboards")
        snapshot.pop("operand_bindings")
        if plan.operand_bindings:
            snapshot["operand_bindings"] = sorted(plan.operand_bindings.items())
        snapshot.pop("copy_pinned")
        if plan.copy_pinned:
            snapshot["copy_pinned"] = sorted(plan.copy_pinned)
        if padding := compiled.padding:
            snapshot.update(padding=padding, ids=compiled.ids)
        if removed := compiled.allocation.coalesced_words:
            snapshot.update(coalesced_words=removed)
        if aliases := compiled.allocation.word_aliases:
            snapshot.update(word_aliases=aliases)
        if aliases := compiled.allocation.copy_aliases:
            snapshot.update(copy_aliases=aliases)
        snapshot.update(locked=sorted(plan.locked), max_regs=self._max_regs, catalog=self._catalog,
                        schedule_mode=self._schedule_mode,
                        hard_pins=self._initial.pins, hard_reserved=self._initial.reserved,
                        required_reuse=records(plan.required_reuse),
                        hard_required_reuse=records(self._initial.required_reuse),
                        sass=compiled.sass, bindings=compiled.allocation.bindings)
        raw = json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()
        return sha256(raw).hexdigest()

    def _compile(self, plan):
        kernel = retain_sites(plan.kernel, plan.order_locks)
        kernel, operands = materialize(kernel, plan.pins, plan.operand_bindings, plan.proofs, plan.copy_pinned)
        protected = plan.phi_protected | {o["copy"] for o in operands if o["copy"]}
        automatic = compile_kernel(kernel, pins=plan.pins, reserved=plan.reserved,
                                   required_reuse=plan.required_reuse, max_regs=self._max_regs,
                                   schedule_mode=self._schedule_mode, scoreboards=plan.scoreboards,
                                   phi_saves=plan.phi_saves or None, _protected_sites=protected,
                                   **plan.options)
        return self._finish(plan, automatic, operands)

    def _finish(self, plan, automatic, operands):
        compiled, overrides = retime(automatic, plan.controls, plan.kernel)
        verify_operands(compiled, operands)
        return _Snapshot(compiled, self._revision(plan, compiled), operands, overrides,
                         automatic if plan.controls else None)

    def _prepare(self, edits, expected_revision=None):
        plan = change(self._plan, self._initial, self._catalog, edits)
        # The key is relative to this revision. Recheck syntax, order and
        # constraints on every request. Orders and moves can only permute
        # IDs within each block. Strategies that reach the same permutation
        # share one verified result, including the current image itself.
        controls_only = all(e["op"] in CONTROL_EDITS for e in edits)
        if controls_only:
            key = None if plan.controls == self._plan.controls else plan.controls
        elif all(e["op"] in ("order", "move") for e in edits):
            key = (None if self._plan.kernel.blocks == plan.kernel.blocks else
                   tuple(i.id for i in plan.kernel.instructions))
        else:
            key = json.dumps(edits, sort_keys=True, separators=(",", ":"))
        snapshot = self._current if key is None else self._previews.get(key)
        if snapshot is None:
            if controls_only and (not plan.options["phi_split"] or plan.timed_phis == self._plan.timed_phis):
                # No selection, order, RA or automatic timing input changed.
                # Always reapply the entire plan to the unmodified controls,
                # so replacing or releasing a floor cannot leave stale delays.
                automatic = self._current.automatic or self.compiled
                snapshot = self._finish(plan, automatic, deepcopy(self._current.operands))
            else:
                snapshot = self._compile(plan)
        if expected_revision is not None and snapshot.revision != expected_revision:
            raise TargetMismatch(expected_revision, snapshot.revision)
        return plan, key, snapshot

    def _remember(self, key, snapshot):
        if key is None:
            return
        self._previews[key] = snapshot
        self._previews.move_to_end(key)
        # Bound lifetime and memory, retaining at least the latest trial.
        while len(self._previews) > 1 and (len(self._previews) > 8 or
                sum(len(s.compiled.ids) for s in self._previews.values()) > 4096):
            self._previews.popitem(last=False)

    def _reference(self, reference):
        """Resolve a trusted reference without changing the current plan."""
        if reference == "initial":
            return reference, self._original, self._original_image
        if reference == "current":
            return reference, self.revision, self.compiled.cubin
        if not isinstance(reference, dict) or operation(reference) != "apply":
            raise EditError("reference must be current, initial or a checked patch")
        fields(reference, ["base", "edits", "expected_revision"])
        if reference["base"] != self._original:
            raise StaleRevision("reference patch needs the original session base")
        expected = _expected(reference)
        edits = reference["edits"]
        plan = change(self._initial, self._initial, self._catalog, edits)
        # A single, immutable reference can span many tuning rounds. A
        # changed request with the same expected revision still needs its
        # own compilation and result check.
        raw = json.dumps(edits, sort_keys=True, separators=(",", ":")).encode()
        key = sha256(raw).digest()
        if self._reference_cache is not None and self._reference_cache[0] == key:
            _, actual, image = self._reference_cache
        elif edits:
            snapshot = self._compile(plan)
            actual, image = snapshot.revision, snapshot.compiled.cubin
        else:
            actual, image = self._original, self._original_image
        if actual != expected:
            raise TargetMismatch(expected, actual, "reference")
        self._reference_cache = key, actual, image
        return "patch", actual, image

    def _validate(self, request):
        fields(request, ["base", "edits", "cases"], ["reference", "timing", "expected_revision"])
        cases = self._executor.prepare(self._plan.kernel, request["cases"])
        timing = timing_options(request["timing"]) if "timing" in request else None
        reference, base, image = self._reference(request.get("reference", "current"))
        plan, key, candidate = self._prepare(request["edits"], request.get("expected_revision"))
        result = self._executor.run(plan.kernel, image, candidate.compiled.cubin, cases, timing)
        self._remember(key, candidate)
        return dict(result, reference=reference, reference_revision=base, edits=request["edits"],
                    candidate_revision=candidate.revision)

    def _read_overlap(self, request):
        fields(request, ["first", "last"], ["base", "candidates", "compact"])
        batches = request.get("candidates", [])
        if not isinstance(batches, list):
            raise EditError("candidates must be a list of edit lists")
        window = Window.resolve(self.compiled, request)
        trials = []
        for edits in batches:
            try:
                _, key, snapshot = self._prepare(edits)
                summary, delta = window.compare(snapshot.compiled)
                trials.append(dict(ok=True, base=self.revision, revision=snapshot.revision,
                                   edits=edits, window=summary, delta=delta))
                self._remember(key, snapshot)
            except ValueError as exc:
                trials.append(dict(_error(exc), edits=edits))
        return dict(scope="window", assumptions=OVERLAP_ASSUMPTIONS,
                    baseline=window.baseline, candidates=trials)

    def _trace(self, request):
        fields(request, ["scenario", "scenarios"], ["base", "path", "pattern", "edits", *VIEW_FIELDS])
        scenarios = request["scenarios"]
        validate_scenarios(scenarios)
        before = with_pattern(self._current.check(scenarios), request)
        query = rank_options(dict(request, objective="cycles"), before)
        index, name = query["path"], query["scenario"]

        def view(report, path):
            return trace_view(timeline(report, path, name, scenarios[name]), request)

        result = view(before, index)
        if "edits" in request:
            edits = request["edits"]
            try:
                _, key, snapshot = self._prepare(edits)
                after = matching_pattern(before, snapshot.check(scenarios), scenarios)
                match = path_changes(before["paths"], after["paths"])[index]["after"]
                if match is None:
                    raise EditError(f"no unique candidate route for baseline path {index}")
                trial = view(after, match)
                delta = {k: difference(trial[k], result[k]) for k in
                         ("encoded_cycles", "wait_cycles", "cycles", "delayed_issues")}
                if "cycles_per_iteration" in result:
                    delta["cycles_per_iteration"] = difference(trial["cycles_per_iteration"],
                                                               result["cycles_per_iteration"])
                result["candidate"] = dict(trial, ok=True, revision=snapshot.revision, edits=edits, delta=delta)
                self._remember(key, snapshot)
            except ValueError as exc:
                result["candidate"] = dict(_error(exc), edits=edits)
        return result

    def _evaluate(self, edits, baseline, scenarios, *, apply=False, focus=None, expected_revision=None):
        plan, key, snapshot = self._prepare(edits, expected_revision)
        after = matching_pattern(baseline, snapshot.check(scenarios), scenarios)
        result = _comparison(baseline, after)
        result.update(ok=True, base=self.revision, revision=snapshot.revision, edits=edits,
                      options=plan.options, proofs=plan.proofs, phi_saves=plan.phi_saves,
                      control_overrides=snapshot.overrides,
                      required_reuse=records(plan.required_reuse), operand_bindings=snapshot.operands)
        if focus is not None:
            target = _target(after["rows"], focus)
            previous = _target(baseline["rows"], focus)
            if target is None and previous is None:
                site, part = focus
                if part is not None or (site not in self._catalog and
                                        site not in self._plan.proofs and site not in plan.proofs):
                    raise EditError(f"no matching focus {site!r} part {part}")
            result.update(target=target, target_before=previous)
            if target and previous:
                for metric in ("issue", "distance", "idle_before"):
                    if target[metric] is not None and previous[metric] is not None:
                        result["delta"][f"target_{metric}"] = target[metric] - previous[metric]
        if apply:
            self._history.extend(deepcopy(edits))
            self._plan, self._current = plan, snapshot
            self._previews.clear()
        else:
            self._remember(key, snapshot)
        return result

    def _preview(self, candidates, baseline, scenarios, *, focus, ranking):
        if not isinstance(candidates, list):
            raise EditError("candidates must be a list of edit lists")
        results = []
        for edits in candidates:
            try:
                results.append(self._evaluate(edits, baseline, scenarios, focus=focus))
            except ValueError as exc:
                results.append(dict(_error(exc), edits=edits))
        response = {"scope": "kernel", "baseline": _summary(baseline), "candidates": results}
        rank_trials(response, ranking)
        return response

    def _dispatch(self, request):
        op = operation(request)
        if op in ("apply", "validate") and "base" not in request:
            raise EditError(f"{op} requires a base revision")
        if request.get("base", self.revision) != self.revision:
            raise StaleRevision("stale base revision, inspect the current kernel before applying edits")
        if op in ("apply", "validate") and "expected_revision" in request:
            _expected(request)
        if "ids" in request and (not isinstance(request["ids"], list)
                                 or any(not isinstance(v, str) for v in request["ids"])):
            raise EditError("ids must be a list of instruction IDs")
        if op == "patch":
            fields(request, optional=["base", "checked"])
            checked = request.get("checked", False)
            if type(checked) is not bool:
                raise EditError("checked needs a boolean")
            patch = {"op": "apply", "base": self._original, "edits": self._history}
            if checked:
                patch["expected_revision"] = self.revision
            return {"patch": patch}
        if op == "region":
            fields(request, ["ids"], ["base"])
            return region(self._plan, request["ids"]).describe()
        if op == "live":
            return live_view(self._plan, self.compiled, self._max_regs, request)
        if op == "read_overlap":
            return self._read_overlap(request)
        if op == "trace":
            return self._trace(request)
        if op == "validate":
            return self._validate(request)
        if op == "inspect":
            fields(request, optional=["base", "interleave", *VIEW_FIELDS])
            info = inspect_view(self._plan, self._initial, self._catalog, self.compiled,
                                self._max_regs, request)
            return dict(info, initial_ordering=self._initial_ordering, pointer_params=self._plan.kernel.pointer_params,
                        validation_backend=self._executor.backend,
                        control_overrides=self._current.overrides,
                        operand_bindings=self._current.operands)
        scenarios, focus = _options(request)
        baseline = with_pattern(self._current.check(scenarios), request)
        if op == "check":
            report = check_view(baseline, self._plan, self.compiled, request)
            return dict(report, initial_ordering=self._initial_ordering,
                        control_overrides=self._current.overrides,
                        operand_bindings=self._current.operands)
        if op == "apply":
            return self._evaluate(request["edits"], baseline, scenarios, apply=True, focus=focus,
                                  expected_revision=request.get("expected_revision"))
        ranking = rank_options(request, baseline)
        if op in ("preview", "orders"):
            batches = request["candidates"] if op == "preview" else list(order_edits(self._plan, request))
            return self._preview(batches, baseline, scenarios, focus=focus, ranking=ranking)
        offset, limit = request.get("offset", 0), request.get("limit", 8)
        if type(offset) is not int or offset < 0:
            raise EditError("offset must be a nonnegative integer")
        if type(limit) is not int or limit <= 0:
            raise EditError("limit must be a positive integer")
        search = {}
        if op in ("fill", "hoist"):
            focus = request["before" if op == "fill" else "id"]
            depth = request.get("depth", 1)
            if type(depth) is not int or depth <= 0:
                raise EditError("depth must be a positive integer")
            generate = fill_edits if op == "fill" else hoist_edits
            candidates = generate(self._plan, focus, depth=depth, interleave=interleave_option(request))
        elif op == "fuse":
            focus = request["id"]
            depth = request.get("depth", 4)
            if type(depth) is not int or not 2 <= depth <= 8:
                raise EditError("fusion depth must be an integer in 2..8")
            candidates = fusion_edits(self._plan, self._initial, self._catalog, focus, depth, search)
        else:
            focus = request["id"]
            copy_pinned = request.get("copy_pinned", False)
            if type(copy_pinned) is not bool:
                raise EditError("copy_pinned needs a boolean")
            candidates = tune_edits(self._plan, focus, baseline["rows"], self.compiled, self._max_regs,
                                    copy_pinned=copy_pinned)
        page, available = [], 0
        for edits in candidates:
            if offset <= available < offset + limit:
                page.append(edits)
            available += 1
        result = self._preview(page, baseline, scenarios, focus=(focus, None), ranking=ranking)
        result.update(available=available, offset=offset, target=_target(baseline["rows"], (focus, None)),
                      next_offset=offset + limit if offset + limit < available else None)
        if search:
            result["search"] = search
        return result

    def dispatch(self, request: dict) -> dict:
        """Handle one request. Failed edits and previews leave the session unchanged."""
        # Keep the base check and the eventual commit atomic for Python
        # clients sharing a session, including while the assembler runs.
        with self._lock:
            try:
                result = self._dispatch(request)
                if request["op"] not in ("inspect", "check", "trace", "read_overlap"):
                    result = transaction_view(result, request)
            except ValueError as exc:
                result = _error(exc)
            return deepcopy({"ok": True, "revision": self.revision, **result})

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
from threading import Lock

from .allocation import AllocationError, LiveConflict, RegisterPressureError
from .constraints import merge_constraints
from .editor_bindings import OperandError, materialize, verify_operands
from .editor_edits import EditError, Plan, change, fields, operation
from .editor_live import live_view
from .editor_scenarios import validate_scenarios
from .editor_search import fill_edits, rank_tune, tune_edits
from .editor_sequences import SequenceError, Unproved
from .editor_timing import explain
from .editor_views import VIEW_FIELDS, allocation, check_view, inspect_view
from .model import Kernel
from .ordering import OrderError
from .ordering_retry import compile_ordered
from .pipeline import Compiled, compile_kernel, retain_sites
from .reuse import ReuseError, normalize, records


class StaleRevision(EditError):
    pass


def _error(exc):
    data = {"ok": False, "error": str(exc)}
    if isinstance(exc, StaleRevision):
        data["kind"] = "stale_revision"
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
    report.update(allocation=allocation(compiled), verified=True, schedule_mode=compiled.schedule_mode)
    return report


@dataclass
class _Snapshot:
    """One verified image and its last scenario-dependent diagnostics."""
    compiled: Compiled
    revision: str
    operands: list[dict] = field(default_factory=list)
    scenarios: dict | None = None
    report: dict | None = None

    def check(self, scenarios):
        if self.scenarios != scenarios:
            self.report = _check(self.compiled, scenarios)
            self.scenarios = deepcopy(scenarios)
        return self.report


def _summary(report):
    return {k: report[k] for k in ("schedule_mode", "static_stall_sum", "paths", "banks", "reuse_marks")} | {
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
    delta["banks"] = {k: after["banks"][k] - n for k, n in before["banks"].items()}
    return {"scope": "kernel", "verified": True, "summary": _summary(after),
            "delta": delta, "changes": {"rows": rows, "bindings": bindings}}


def _filter_rows(result, ids):
    """Limit only the returned details. Legality and metrics cover the kernel."""
    if "candidates" in result:
        for trial in result["candidates"]:
            _filter_rows(trial, ids)
    detail = result.get("changes", result)
    if "rows" in detail:
        rows = detail["rows"]
        detail["row_count"] = len(rows)
        detail["rows"] = [r for r in rows if r["id"] in ids]


class Session:
    """An edit session over one valid kernel. See EDITING.md for the wire format."""

    def __init__(self, kernel: Kernel, *, pins=None, reserved=None, max_regs=254,
                 bank_aware=True, reuse=True, rematerialize=False, spill=False,
                 schedule_mode="default", required_reuse=None, order_strategy="source",
                 pressure_retry=False):
        options = dict(bank_aware=bank_aware, reuse=reuse, rematerialize=rematerialize, spill=spill)
        if any(type(v) is not bool for v in options.values()):
            raise ValueError("compiler switches must be booleans")
        self._max_regs = max_regs
        self._schedule_mode = schedule_mode
        pins, reserved = merge_constraints(kernel, pins, reserved)
        required = normalize(required_reuse)
        kernel, compiled = compile_ordered(
            replace(kernel, regs=kernel.regs.copy()), order_strategy=order_strategy,
            pressure_retry=pressure_retry,
            pins=pins, reserved=reserved, required_reuse=required, max_regs=max_regs,
            schedule_mode=schedule_mode, **options)
        self._initial_ordering = deepcopy(compiled.ordering)
        self._initial = Plan(
            kernel, pins,
            {f: words for f, words in reserved.items() if words},
            options, {}, set(), required_reuse=required)
        self._catalog = {i.id: (i.text, *i.alternatives) for i in kernel.instructions}
        self._plan = self._initial
        self._original = self._revision(self._plan, compiled)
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
        snapshot.pop("operand_bindings")
        if plan.operand_bindings:
            snapshot["operand_bindings"] = sorted(plan.operand_bindings.items())
        if padding := compiled.padding:
            snapshot.update(padding=padding, ids=compiled.ids)
        if removed := compiled.allocation.coalesced_words:
            snapshot.update(coalesced_words=removed)
        if aliases := compiled.allocation.word_aliases:
            snapshot.update(word_aliases=aliases)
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
        kernel, operands = materialize(kernel, plan.pins, plan.operand_bindings, plan.proofs)
        compiled = compile_kernel(kernel, pins=plan.pins, reserved=plan.reserved,
                                  required_reuse=plan.required_reuse, max_regs=self._max_regs,
                                  schedule_mode=self._schedule_mode, **plan.options)
        verify_operands(compiled, operands)
        return _Snapshot(compiled, self._revision(plan, compiled), operands)

    def _evaluate(self, edits, baseline, scenarios, *, apply=False, focus=None):
        plan = change(self._plan, self._initial, self._catalog, edits)
        # The key is relative to this revision. Recheck syntax, order and
        # constraints on every request. Exact repeats can reuse the verified
        # candidate, including preview -> apply with different scenarios.
        key = json.dumps(edits, sort_keys=True, separators=(",", ":"))
        snapshot = self._previews.pop(key, None)
        if snapshot is None:
            snapshot = self._compile(plan)
        after = snapshot.check(scenarios)
        result = _comparison(baseline, after)
        result.update(ok=True, base=self.revision, revision=snapshot.revision, edits=edits,
                      options=plan.options, proofs=plan.proofs,
                      required_reuse=records(plan.required_reuse), operand_bindings=snapshot.operands)
        if focus is not None:
            result["target"] = next((r for r in after["rows"] if r["id"] == focus), None)
            old_target = next((r for r in baseline["rows"] if r["id"] == focus), None)
            target = result["target"]
            if target and old_target and target["issue"] is not None and old_target["issue"] is not None:
                result["delta"]["target_issue"] = target["issue"] - old_target["issue"]
        if apply:
            self._history.extend(deepcopy(edits))
            self._plan, self._current = plan, snapshot
            self._previews.clear()
        else:
            self._previews[key] = snapshot
            # Bound lifetime and memory, retaining at least the latest trial.
            while len(self._previews) > 1 and (len(self._previews) > 8 or
                    sum(len(s.compiled.ids) for s in self._previews.values()) > 4096):
                self._previews.popitem(last=False)
        return result

    def _preview(self, candidates, baseline, scenarios, *, focus=None):
        if not isinstance(candidates, list):
            raise EditError("candidates must be a list of edit lists")
        results = []
        for edits in candidates:
            try:
                results.append(self._evaluate(edits, baseline, scenarios, focus=focus))
            except ValueError as exc:
                results.append(dict(_error(exc), edits=edits))
        return {"scope": "kernel", "baseline": _summary(baseline), "candidates": results}

    def _dispatch(self, request):
        op = operation(request)
        if op == "apply" and "base" not in request:
            raise EditError("apply requires a base revision")
        if request.get("base", self.revision) != self.revision:
            raise StaleRevision("stale base revision, inspect the current kernel before applying edits")
        if "ids" in request and (not isinstance(request["ids"], list)
                                 or any(not isinstance(v, str) for v in request["ids"])):
            raise EditError("ids must be a list of instruction IDs")
        if op == "patch":
            fields(request, optional=["base"])
            return {"patch": {"op": "apply", "base": self._original, "edits": self._history}}
        if op == "live":
            return live_view(self._plan, self.compiled, self._max_regs, request)
        if op == "inspect":
            fields(request, optional=["base", *VIEW_FIELDS])
            info = inspect_view(self._plan, self._initial, self._catalog, self.compiled,
                                self._max_regs, request)
            return dict(info, initial_ordering=self._initial_ordering,
                        operand_bindings=self._current.operands)
        required = {"check": [], "apply": ["edits"], "preview": ["candidates"],
                    "fill": ["before"], "tune": ["id"]}
        if op not in required:
            raise EditError(f"unknown request operation {op!r}")
        optional = list(VIEW_FIELDS) if op == "check" else ["ids"]
        if op in ("fill", "tune"):
            optional.append("limit")
        fields(request, required[op], ["base", "scenarios", *optional])
        scenarios = request.get("scenarios", {})
        validate_scenarios(scenarios)
        baseline = self._current.check(scenarios)
        if op == "check":
            report = check_view(baseline, self._plan, self.compiled, request)
            return dict(report, initial_ordering=self._initial_ordering,
                        operand_bindings=self._current.operands)
        if op == "apply":
            return self._evaluate(request["edits"], baseline, scenarios, apply=True)
        if op == "preview":
            return self._preview(request["candidates"], baseline, scenarios)
        limit = request.get("limit", 8)
        if type(limit) is not int or limit <= 0:
            raise EditError("limit must be a positive integer")
        if op == "fill":
            focus = request["before"]
            candidates = list(fill_edits(self._plan, focus))
        else:
            focus = request["id"]
            candidates = list(tune_edits(self._plan, focus, baseline["rows"],
                                         self.compiled.allocation, self._max_regs))
        result = self._preview(candidates[:limit], baseline, scenarios, focus=focus)
        if op == "tune":
            result["candidates"].sort(key=rank_tune)
        result.update(available=len(candidates),
                      target=next((r for r in baseline["rows"] if r["id"] == focus), None))
        return result

    def dispatch(self, request: dict) -> dict:
        """Handle one request. Failed edits and previews leave the session unchanged."""
        # Keep the base check and the eventual commit atomic for Python
        # clients sharing a session, including while the assembler runs.
        with self._lock:
            try:
                result = self._dispatch(request)
                if "ids" in request and request["op"] not in ("inspect", "check"):
                    _filter_rows(result, set(request["ids"]))
            except ValueError as exc:
                result = _error(exc)
            return deepcopy({"ok": True, "revision": self.revision, **result})

"""Bounded retries of initial local ordering under register pressure."""
from __future__ import annotations

from .allocation_analysis import AllocationError, RegisterPressureError
from .constraints import merge_constraints
from .model import Kernel
from .ordering import order
from .ordering_staging import staging_group
from .pipeline import Compiled, compile_kernel


def _alternatives(kernel, pins, file):
    for reverse in (False, True):
        yield (dict(strategy="pressure", target_file=file, reverse_ties=reverse),
               order(kernel, pins=pins, strategy="pressure", pressure_file=file, reverse_ties=reverse))
    for strategy in ("pressure", "source", "default", "reuse"):
        yield dict(strategy=strategy), order(kernel, pins=pins, strategy=strategy)
    # Preserve the familiar permutations first. Matrix accumulation can
    # keep address components live across many wide results. Moving pure
    # arithmetic into the chain may free enough words to avoid splitting.
    groups = {group for i in kernel.instructions if (group := staging_group(i))}
    policies = [g for g in ("matrix", "async") if g in groups]
    if len(policies) > 1:
        policies.append("all")
    for interleave in policies:
        for strategy in ("pressure", "default"):
            choice = dict(strategy=strategy, interleave=interleave)
            yield choice, order(kernel, pins=pins, **choice)


def compile_ordered(kernel: Kernel, *, order_strategy="default", pressure_retry=False,
                    **options) -> tuple[Kernel, Compiled]:
    """Choose the initial permutation, returning it before any spill rewrites.

    Only register pressure triggers alternatives. Never reorder a supplied
    edit batch. The original preference gets the first attempt with spills
    or rematerialization if no spill-free permutation succeeded.
    """
    if type(pressure_retry) is not bool:
        raise ValueError("pressure_retry must be a boolean")
    if type(options.get("spill_predicates", True)) is not bool:
        raise ValueError("spill_predicates must be a boolean")
    pins = options.get("pins")
    if pins is not None or options.get("reserved") is not None:
        # Ordering may inspect pins and each allocation attempt consumes
        # reservations. Snapshot one-shot inputs before the first pass.
        try:
            pins, reserved = merge_constraints(kernel, pins, options.get("reserved"))
        except (TypeError, ValueError) as exc:
            raise AllocationError(str(exc)) from exc
        options.update(pins=pins, reserved=reserved)
    primary = order(kernel, strategy=order_strategy, pins=pins)
    attempts = []
    relief = set()
    if options.get("spill") or options.get("rematerialize"):
        relief.add("R")
    if options.get("spill_predicates", True):
        relief.add("P")
    direct = dict(options, spill=False, rematerialize=False, spill_predicates=False)

    def attempt(choice, selected, split):
        info = dict(choice, allow_splitting=split)
        attempts.append(info)
        try:
            image = compile_kernel(selected, **(options if split else direct))
        except RegisterPressureError as exc:
            info.update(status="pressure", file=exc.file, reason=str(exc))
            raise
        except ValueError as exc:
            info.update(status="rejected", reason=str(exc))
            raise
        a = image.allocation
        info.update(status="accepted", pressure=a.pressure, frame_size=a.frame_size,
                    rematerialized=len(a.rematerialized), predicate_spills=len(a.predicate_spills))
        image.ordering = {"requested": order_strategy, "pressure_retry": pressure_retry,
                          "selected": choice["strategy"], "attempts": attempts}
        return selected, image

    preferred = dict(strategy=order_strategy)
    try:
        return attempt(preferred, primary, bool(relief) and not pressure_retry)
    except RegisterPressureError as exc:
        if not pressure_retry:
            raise
        original = exc

    fallback = [(preferred, primary)] if original.file in relief else []
    seen = {tuple(i.id for i in primary.instructions)}
    for choice, selected in _alternatives(kernel, pins, original.file):
        ids = tuple(i.id for i in selected.instructions)
        if ids in seen:
            continue
        seen.add(ids)
        try:
            return attempt(choice, selected, False)
        except RegisterPressureError as exc:
            if exc.file in relief:
                fallback.append((choice, selected))
        except ValueError:
            # A legal permutation can still violate a required reuse slot
            # or fail a target constraint after assigning physical words.
            continue
    for choice, selected in fallback:
        try:
            return attempt(choice, selected, True)
        except ValueError as exc:
            if selected is primary:
                original = exc
    raise original

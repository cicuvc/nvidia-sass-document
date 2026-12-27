"""Bounded retries of initial local ordering under register pressure."""
from __future__ import annotations

from .allocation_analysis import RegisterPressureError
from .model import Kernel
from .ordering import order
from .pipeline import Compiled, compile_kernel


def _alternatives(kernel, pins, file):
    for reverse in (False, True):
        yield (dict(strategy="pressure", target_file=file, reverse_ties=reverse),
               order(kernel, pins=pins, strategy="pressure", pressure_file=file, reverse_ties=reverse))
    for strategy in ("pressure", "source", "default", "reuse"):
        yield dict(strategy=strategy), order(kernel, pins=pins, strategy=strategy)


def compile_ordered(kernel: Kernel, *, order_strategy="default", pressure_retry=False,
                    **options) -> tuple[Kernel, Compiled]:
    """Choose the initial permutation, returning it before any spill rewrites.

    Only register pressure triggers alternatives. Never reorder a supplied
    edit batch. The original preference gets the first attempt with spills
    or rematerialization if no spill-free permutation succeeded.
    """
    if type(pressure_retry) is not bool:
        raise ValueError("pressure_retry must be a boolean")
    pins = options.get("pins")
    primary = order(kernel, strategy=order_strategy, pins=pins)
    attempts = []
    can_split = bool(options.get("spill") or options.get("rematerialize"))
    direct = dict(options, spill=False, rematerialize=False)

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
        return attempt(preferred, primary, can_split and not pressure_retry)
    except RegisterPressureError as exc:
        if not pressure_retry:
            raise
        original = exc

    fallback = [(preferred, primary)]
    seen = {tuple(i.id for i in primary.instructions)}
    for choice, selected in _alternatives(kernel, pins, original.file):
        ids = tuple(i.id for i in selected.instructions)
        if ids in seen:
            continue
        seen.add(ids)
        try:
            return attempt(choice, selected, False)
        except RegisterPressureError:
            fallback.append((choice, selected))
        except ValueError:
            # A legal permutation can still violate a required reuse slot
            # or fail a target constraint after assigning physical words.
            continue
    if can_split:
        for choice, selected in fallback:
            try:
                return attempt(choice, selected, True)
            except ValueError as exc:
                if selected is primary:
                    original = exc
    raise original

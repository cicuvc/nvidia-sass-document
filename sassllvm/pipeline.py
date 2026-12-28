"""Compile selected virtual instructions into an independently checked cubin."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import assembler
from assembler.machine_ir import MachineFunction
from assembler.sass_encoder import EncodeError

from .allocation import Allocation, AllocationError, allocate
from .constraints import merge_constraints
from .model import Kernel
from .render import attach_controls, render
from .padding import schedule
from .reuse import ReuseError, normalize

SCOREBOARD_POLICIES = ("conservative", "bounded", "grouped")
DEFAULT_SCOREBOARDS = {"default": "conservative", "tuned": "grouped"}


@dataclass
class Compiled:
    allocation: Allocation
    machine: MachineFunction
    ids: tuple[str, ...]
    sass: str
    cubin: bytes
    schedule_mode: str = "default"
    latency_profile: tuple[Path, ...] | None = None
    padding: dict[str, str] = field(default_factory=dict)
    ordering: dict | None = None


def timing_options(mode, scoreboards=None):
    if not isinstance(mode, str) or mode not in DEFAULT_SCOREBOARDS:
        raise ValueError(f"unknown schedule mode: {mode!r}")
    policy = DEFAULT_SCOREBOARDS[mode] if scoreboards is None else scoreboards
    if policy not in SCOREBOARD_POLICIES:
        raise ValueError(f"unknown scoreboard policy: {policy!r}")
    if mode == "default":
        return policy, None
    root = Path(__file__).resolve().parents[1] / "assembler/latencies"
    return policy, (root / "sm120.raw-gap-rules.json", root / "sm120.scalar-pairs.json",
                    root / "sm120.kernel-pairs.json", root / "sm120.math-pairs.json")


def retain_sites(kernel: Kernel, sites) -> Kernel:
    """Prevent copy elision and rematerialization at locked issue sites."""
    if not sites:
        return kernel
    blocks = tuple(replace(block, instructions=tuple(
        replace(i, copy=False, remat=False, word_copies=()) if i.id in sites else i
        for i in block.instructions)) for block in kernel.blocks)
    return replace(kernel, blocks=blocks)


def _scheduled_allocation(kernel, options, policy, profile):
    required = options.get("required_reuse", {})
    physical = options.get("_import_physical")

    def issue(a):
        source, ids = render(a.kernel, a.bindings, frame_size=a.frame_size)
        occupied = {i.id for i in kernel.instructions} | {i.id for i in a.kernel.instructions}
        initial = physical(source) if physical is not None else None
        if physical is not None:
            physical.cache_clear()
        scheduled = schedule(source, ids, occupied, required, reuse=options["reuse"],
                             policy=policy, profile=profile, initial=initial)
        return (a, *scheduled)

    a = allocate(kernel, **options)
    try:
        return issue(a)
    except ReuseError as error:
        # A split can introduce a write to a retained word. Try once
        # without splitting the producer's locally reused inputs. Preserve
        # the first physical diagnostic if this layout is infeasible.
        from .allocation_rewrite import reuse_retry_inputs
        keep = reuse_retry_inputs(kernel, a, error)
        if keep:
            try:
                return issue(allocate(kernel, **options, _keep_unsplit=keep))
            except (ValueError, SyntaxError, assembler.MatchError, EncodeError):
                pass
        raise


def compile_kernel(kernel: Kernel, *, pins=None, reserved=None, max_regs=254, schedule_mode="default",
                   bank_aware=True, reuse=True, rematerialize=False, spill=False, spill_predicates=True,
                   required_reuse=None, writeback_aware=False, scoreboards=None,
                   phi_split=False, phi_saves=None, _protected_sites=()) -> Compiled:
    """Preserve the given instruction order. Call ordering.order separately."""
    if type(phi_split) is not bool:
        raise ValueError("phi_split must be a boolean")
    policy, profile = timing_options(schedule_mode, scoreboards)
    reuse_policy = "balanced" if reuse and schedule_mode == "tuned" else reuse
    options = {"bank_aware": bank_aware, "reuse": reuse_policy}
    if writeback_aware is not False:
        options.update(writeback_aware=writeback_aware, _writeback_timing=(policy, profile))
    if rematerialize:
        options["rematerialize"] = True
    if spill:
        options["spill"] = True
    if spill_predicates is not True:
        options["spill_predicates"] = spill_predicates
    required = normalize(required_reuse)
    # At most two unannotated layouts are scored by normal bank balancing.
    # Retain their unmodified imports within this compile only. The complete
    # text, including the frame pragma and labels, is the cache key.
    if required:
        options["required_reuse"] = required
    elif bank_aware:
        physical = lru_cache(maxsize=2)(assembler.import_sass)
        options["_import_physical"] = physical
    if phi_split or phi_saves is not None or (required and (spill or rematerialize)):
        # All attempts must see identical constraints, including a
        # caller's one-shot iterable of reserved physical words.
        try:
            pins, reserved = merge_constraints(kernel, pins, reserved)
        except (TypeError, ValueError) as exc:
            raise AllocationError(str(exc)) from exc
    retained = {site for site, _ in required}
    kernel = retain_sites(kernel, retained)
    options.update(pins=pins, reserved=reserved, max_regs=max_regs)

    def compile_once(selected):
        return _compile_once(selected, options, policy, profile, schedule_mode)

    if phi_split or phi_saves is not None:
        from .phi_split import optimize
        return optimize(kernel, compile_once, pins, retained.union(_protected_sites), phi_split, phi_saves)
    return compile_once(kernel)


def _compile_once(kernel, options, policy, profile, schedule_mode):
    try:
        a, source, ids, machine, padding = _scheduled_allocation(kernel, options, policy, profile)
        # Group boundaries can invalidate a prospective cache hit even
        # when no instruction padding was needed.
        if a.banks is not None:
            from .allocation_banks import evaluate_banks
            a = replace(a, banks=evaluate_banks(machine))
        if options.get("writeback_aware"):
            from .allocation_writeback import evaluate_writeback
            a = replace(a, writeback=evaluate_writeback(machine, banks=a.banks))
        sass = attach_controls(source, machine)
        image = assembler.assemble_kernel(sass, arch="sm120", strict_deps=True)
        if image.encoded != machine.encode():
            raise ValueError("machine IR and rendered SASS encode differently")
    except (SyntaxError, assembler.MatchError, EncodeError) as error:
        raise ValueError(str(error)) from error
    return Compiled(a, machine, ids, sass, image.code, schedule_mode, profile, padding)

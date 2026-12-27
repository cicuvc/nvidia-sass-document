"""Compile selected virtual instructions into an independently checked cubin."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import assembler
from assembler.machine_ir import MachineFunction
from assembler.sass_encoder import EncodeError

from .allocation import Allocation, allocate
from .model import Kernel
from .render import attach_controls, render
from .padding import schedule
from .reuse import normalize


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


def timing_options(mode):
    if mode == "default":
        return "conservative", None
    if mode == "tuned":
        root = Path(__file__).resolve().parents[1] / "assembler/latencies"
        return "grouped", (root / "sm120.raw-gap-rules.json", root / "sm120.scalar-pairs.json",
                           root / "sm120.kernel-pairs.json", root / "sm120.math-pairs.json")
    raise ValueError(f"unknown schedule mode: {mode!r}")


def retain_sites(kernel: Kernel, sites) -> Kernel:
    """Prevent copy elision and rematerialization at locked issue sites."""
    if not sites:
        return kernel
    blocks = tuple(replace(block, instructions=tuple(
        replace(i, copy=False, remat=False, word_copies=()) if i.id in sites else i
        for i in block.instructions)) for block in kernel.blocks)
    return replace(kernel, blocks=blocks)


def compile_kernel(kernel: Kernel, *, pins=None, reserved=None, max_regs=254, schedule_mode="default",
                   bank_aware=True, reuse=True, rematerialize=False, spill=False, spill_predicates=True,
                   required_reuse=None, writeback_aware=False) -> Compiled:
    """Preserve the given instruction order. Call ordering.order separately."""
    policy, profile = timing_options(schedule_mode)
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
    physical = None
    if required:
        options["required_reuse"] = required
    elif bank_aware:
        physical = lru_cache(maxsize=2)(assembler.import_sass)
        options["_import_physical"] = physical
    kernel = retain_sites(kernel, {site for site, _ in required})
    a = allocate(kernel, pins=pins, reserved=reserved, max_regs=max_regs, **options)
    source, ids = render(a.kernel, a.bindings, frame_size=a.frame_size)
    occupied = {i.id for i in kernel.instructions} | {i.id for i in a.kernel.instructions}
    try:
        initial = physical(source) if physical is not None else None
        if physical is not None:
            physical.cache_clear()
        source, ids, machine, padding = schedule(
            source, ids, occupied, required, reuse=reuse_policy, policy=policy, profile=profile,
            initial=initial)
        # Group boundaries can invalidate a prospective cache hit even
        # when no instruction padding was needed.
        if a.banks is not None:
            from .allocation_banks import evaluate_banks
            a = replace(a, banks=evaluate_banks(machine))
        if writeback_aware:
            from .allocation_writeback import evaluate_writeback
            a = replace(a, writeback=evaluate_writeback(machine, banks=a.banks))
        sass = attach_controls(source, machine)
        image = assembler.assemble_kernel(sass, arch="sm120", strict_deps=True)
        if image.encoded != machine.encode():
            raise ValueError("machine IR and rendered SASS encode differently")
    except (SyntaxError, assembler.MatchError, EncodeError) as error:
        raise ValueError(str(error)) from error
    return Compiled(a, machine, ids, sass, image.code, schedule_mode, profile, padding)

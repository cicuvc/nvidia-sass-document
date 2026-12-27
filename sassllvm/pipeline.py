"""Compile selected virtual instructions into an independently checked cubin."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import assembler
from assembler.machine_ir import MachineFunction
from assembler.sass_encoder import EncodeError

from .allocation import Allocation, allocate
from .model import Kernel
from .render import attach_controls, render


@dataclass
class Compiled:
    allocation: Allocation
    machine: MachineFunction
    ids: tuple[str, ...]
    sass: str
    cubin: bytes
    schedule_mode: str = "default"
    latency_profile: tuple[Path, ...] | None = None


def timing_options(mode):
    if mode == "default":
        return "conservative", None
    if mode == "tuned":
        root = Path(__file__).resolve().parents[1] / "assembler/latencies"
        return "grouped", (root / "sm120.raw-gap-rules.json", root / "sm120.scalar-pairs.json",
                           root / "sm120.kernel-pairs.json")
    raise ValueError(f"unknown schedule mode: {mode!r}")


def compile_kernel(kernel: Kernel, *, pins=None, reserved=None, max_regs=254, schedule_mode="default",
                   bank_aware=True, reuse=True, rematerialize=False, spill=False) -> Compiled:
    """Preserve the given instruction order. Call ordering.order separately."""
    policy, profile = timing_options(schedule_mode)
    reuse_policy = "balanced" if reuse and schedule_mode == "tuned" else reuse
    options = {"bank_aware": bank_aware, "reuse": reuse_policy}
    if rematerialize:
        options["rematerialize"] = True
    if spill:
        options["spill"] = True
    a = allocate(kernel, pins=pins, reserved=reserved, max_regs=max_regs, **options)
    source, ids = render(a.kernel, a.bindings, frame_size=a.frame_size)
    try:
        raw = assembler.import_sass(source)
        if len(raw.instructions) != len(ids):
            raise ValueError("instruction count changed during SASS import")
        machine = raw.schedule(reuse=reuse_policy, cfg_scoreboards=policy,
                               latency_profile=profile)
        machine.verify_schedule(latency_profile=profile)
        sass = attach_controls(source, machine)
        image = assembler.assemble_kernel(sass, arch="sm120", strict_deps=True)
        if image.encoded != machine.encode():
            raise ValueError("machine IR and rendered SASS encode differently")
    except (SyntaxError, assembler.MatchError, EncodeError) as error:
        raise ValueError(str(error)) from error
    return Compiled(a, machine, ids, sass, image.code, schedule_mode, profile)

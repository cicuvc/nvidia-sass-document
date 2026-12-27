"""Physical register assignment for sm_120 selected machine instructions."""

from __future__ import annotations

from dataclasses import dataclass, field
from heapq import heapify, heappop, heappush

from .allocation_analysis import LIMITS, AllocationError, Interference, LiveConflict, analyze
from .allocation_banks import BankReport
from .model import Kernel


@dataclass
class Allocation:
    kernel: Kernel
    bindings: dict[str, int]  # vreg -> first physical word
    pressure: dict[str, int]  # maximum number of simultaneously required words
    peak_at: dict[str, str]  # one witness per nonempty register file
    usage: dict[str, int]  # highest physical number + 1, before ELF rounding
    frame_size: int = 0
    spills: dict[str, int] = field(default_factory=dict)
    rematerialized: tuple[str, ...] = ()
    banks: BankReport | None = None
    initial_banks: BankReport | None = None


class RegisterPressureError(AllocationError):
    """Allocation failed in a particular register file."""

    def __init__(self, file: str, values: tuple[str, ...], message: str):
        self.file = file
        self.values = values
        super().__init__(message)


def _span(base, width):
    return ((1 << width) - 1) << base


def _blocked(occupied, width):
    """Turn an occupied-word mask into the bases it excludes for a tuple."""
    result = occupied
    for k in range(1, width):
        result |= occupied >> k
    return result


def _resources(pins, reserved, max_regs):
    if type(max_regs) is not int or not 1 <= max_regs <= LIMITS["R"]:
        raise AllocationError(f"max_regs must be in [1, {LIMITS['R']}]")
    limits = dict(LIMITS, R=max_regs)
    forbidden = dict.fromkeys(limits, 0)
    for file, words in reserved.items():
        if file not in limits:
            raise AllocationError(f"cannot reserve unknown register file {file}")
        for word in words:
            if type(word) is not int or not 0 <= word < LIMITS[file]:
                raise AllocationError(f"invalid reservation {file}{word}")
            forbidden[file] |= 1 << word
    for v, base in pins.items():
        if type(base) is not int or base < 0:
            raise AllocationError(f"{v}: invalid pin {base!r}")
    return limits, forbidden


def _domains(graph, limits, forbidden):
    """Each set bit is an allowed first register, with natural alignment."""
    domains = {}
    for v, reg in graph.regs.items():
        file, width = reg.file, reg.width
        limit = limits[file]
        if v in graph.pins:
            base = graph.pins[v]
            if base % width or base + width > limit:
                raise AllocationError(
                    f"{v}: {file}{base} requires {width} aligned words below {file}{limit}")
            if _span(base, width) & forbidden[file]:
                raise AllocationError(f"{v}: pinned group at {file}{base} overlaps a reservation")
            domains[v] = 1 << base
        else:
            starts = range(0, limit - width + 1, width)
            domains[v] = sum(1 << b for b in starts) & ~_blocked(forbidden[file], width)
    for file, peak in graph.pressure.items():
        available = limits[file] - (forbidden[file] & _span(0, limits[file])).bit_count()
        if peak > available:
            site = graph.peak_at[file]
            raise RegisterPressureError(
                file, graph.peak_live[file],
                f"{site}: {file} pressure requires {peak} words, only {available} available")
    return domains


def _color(graph: Interference, domains: dict[str, int]) -> dict[str, int]:
    """Prioritize scarce groups, then high-degree vertices, then the name."""
    degree = {v: sum(graph.regs[n].width for n in adj) for v, adj in graph.edges.items()}
    queue = [(mask.bit_count(), -degree[v], v) for v, mask in domains.items()]
    heapify(queue)
    assigned = {}
    while queue:
        count, _, v = heappop(queue)
        if v in assigned or domains[v].bit_count() != count:
            continue  # stale priority
        reg = graph.regs[v]
        if not count:
            neighbors = sorted(graph.edges[v] & assigned.keys())
            raise RegisterPressureError(
                reg.file, (v, *neighbors),
                f"{v}: no available aligned {reg.file} group of {reg.width} words "
                f"after assigning {len(neighbors)} interfering values")
        base = (domains[v] & -domains[v]).bit_length() - 1
        assigned[v] = base
        taken = _span(base, reg.width)
        for n in graph.edges[v]:
            if n in assigned:
                continue
            reduced = domains[n] & ~_blocked(taken, graph.regs[n].width)
            if domains[n] != reduced:
                domains[n] = reduced
                heappush(queue, (reduced.bit_count(), -degree[n], n))
    return assigned


def _check_coloring(graph, domains, assigned):
    """Check all hard constraints independently of the coloring heuristics."""
    for v, base in assigned.items():
        if not domains[v] & (1 << base):
            raise AllocationError(f"internal error: {v} assigned invalid base {base}")
        end = base + graph.regs[v].width
        for n in graph.edges[v]:
            if assigned[n] < end and assigned[n] + graph.regs[n].width > base:
                raise AllocationError(f"internal error: overlapping assignments for {v} and {n}")


def allocate(kernel: Kernel, *, pins: dict[str, int] | None = None,
             reserved: dict[str, tuple[int, ...]] | None = None,
             max_regs: int = 254, bank_aware: bool = True, reuse: bool = True) -> Allocation:
    """Bind every vreg and its uses. R numbers must be below max_regs.

    A pin fixes the base of one value's group. A reservation removes individual
    words from a file throughout the kernel. Neither overrides the other.
    """
    pins = pins or {}
    limits, forbidden = _resources(pins, reserved or {}, max_regs)
    graph = analyze(kernel, pins)
    domains = _domains(graph, limits, forbidden)
    assigned = _color(graph, domains.copy())
    initial = final = None
    if bank_aware and any(i.text.strip() for i in kernel.instructions):
        from .allocation_balance import balance
        assigned, initial, final = balance(kernel, graph, assigned, domains, reuse)
    _check_coloring(graph, domains, assigned)
    bindings = {v: assigned[root] for v, root in graph.root.items()}
    usage = dict.fromkeys(LIMITS, 0)
    for v, base in assigned.items():
        reg = graph.regs[v]
        usage[reg.file] = max(usage[reg.file], base + reg.width)
    return Allocation(kernel, bindings, graph.pressure, graph.peak_at, usage,
                      banks=final, initial_banks=initial)

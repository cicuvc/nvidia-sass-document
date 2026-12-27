"""LLVM-authored constraints survive all editing and allocation attempts."""
from __future__ import annotations

import re

from .model import Kernel

_WORD = re.compile(r"(UR|P|R)([0-9]+)")


def word(text: str):
    m = _WORD.fullmatch(text)
    if not m:
        raise ValueError(f"expected a physical word such as R8, UR0 or P1, got {text!r}")
    return m[1], int(m[2])


def merge_constraints(kernel: Kernel, pins=None, reserved=None):
    """Merge mandatory LLVM constraints with those requested by a caller."""
    combined = dict(pins or {})
    for v, base in kernel.pins:
        if v in combined and combined[v] != base:
            raise ValueError(f"{v}: conflicts with LLVM binding {kernel.regs[v].file}{base}")
        combined[v] = base
    blocked = {f: set(words) for f, words in (reserved or {}).items()}
    for f, n in kernel.reserved:
        blocked.setdefault(f, set()).add(n)
    return combined, {f: tuple(sorted(words)) for f, words in blocked.items()}


def source_constraints(data, regs):
    pins, aliases, reserved = {}, {}, []
    for entry in data.get("bindings", []):
        v = entry["reg"]
        file, base = word(entry["physical"])
        if v not in regs or regs[v].file != file:
            raise ValueError(f"{v}: LLVM binding uses wrong register file {file}")
        if pins.setdefault(v, base) != base:
            raise ValueError(f"{v}: conflicting LLVM bindings")
        if entry.get("name"):
            aliases[v] = entry["name"]
    for text in data.get("reserved", "").split(","):
        if text.strip():
            reserved.append(word(text.strip()))
    return tuple(pins.items()), tuple(reserved), tuple(aliases.items())

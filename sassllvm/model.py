"""Selected sm_120 machine code before physical assignment."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Reg:
    file: str = "R"  # R, P, UR
    width: int = 1   # aligned register words


@dataclass(frozen=True)
class Inst:
    id: str
    text: str  # SASS without final semicolon, $0.. index defs then uses, ${0:1} = word 1
    defs: tuple[str, ...] = ()
    uses: tuple[str, ...] = ()
    effect: str = "pure"  # pure/load/store/fence/branch/inline
    alternatives: tuple[str, ...] = ()  # equivalent templates, same operand contract
    ties: tuple[tuple[int, int], ...] = ()  # (def index, use index), use index from 0
    early: bool = False  # all outputs conflict with inputs (except ties)
    remat: bool = False  # immutable, no inputs
    origin: str = ""
    flags: int = 0  # original LLVM MachineInstr flags, including fast math
    literal: int | None = None  # MOV32I or MOV64I bit pattern
    copy: bool = False  # full-width identity copy, removable after coalescing
    # One entry per MOV in a pure word-copy template, in issue order.
    # Indices are (def, def word, use, use word), with uses numbered from 0.
    word_copies: tuple[tuple[int, int, int, int], ...] = ()


@dataclass(frozen=True)
class Block:
    id: str
    instructions: tuple[Inst, ...]
    successors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Kernel:
    name: str
    params: tuple[tuple[str, int], ...]
    regs: dict[str, Reg]
    blocks: tuple[Block, ...]
    shared: int = 0
    pins: tuple[tuple[str, int], ...] = ()  # LLVM value → physical base
    reserved: tuple[tuple[str, int], ...] = ()  # file → word, whole entry
    aliases: tuple[tuple[str, str], ...] = ()  # LLVM names for diagnostics

    # None if the input had no pointer metadata. Indices distinguish i64
    # scalar launch parameters from pointers with the same packed width.
    pointer_params: tuple[int, ...] | None = None
    # Per-module read-only bytes in increasing address order, hex encoded.
    constant3: str = ""
    # Fixed per-thread objects below the ABI frame top, before spill slots.
    private_bytes: int = 0

    @property
    def instructions(self) -> tuple[Inst, ...]:
        return tuple(i for b in self.blocks for i in b.instructions)

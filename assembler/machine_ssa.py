"""Demand-driven block arguments for physical register words in imported SASS."""
from collections import defaultdict, deque
from dataclasses import dataclass, field

from .machine_ir import MachineFunction, MachineInst, Word


@dataclass(frozen=True)
class Value:
    kind: str               # live_in, def, merge, argument
    site: int | None        # instruction for def/merge, block for argument
    word: Word


@dataclass
class RegisterSSA:
    reachable_blocks: set[int] = field(default_factory=set)
    reads: dict[tuple[int, Word], Value] = field(default_factory=dict)
    definitions: dict[tuple[int, Word], Value] = field(default_factory=dict)
    # The fresh definition and the value preserved on a partial write.
    merges: dict[Value, tuple[Value, Value]] = field(default_factory=dict)
    # Predecessor block -> incoming value. None denotes function entry.
    incoming: dict[Value, dict[int | None, Value]] = field(default_factory=dict)

    def exec_value(self, inst: MachineInst) -> Value | None:
        """Value read before the instruction's writes and before guard inversion."""
        word = inst.exec.read_word
        return self.reads[inst.id, word] if word is not None else None

    def origins(self, value: Value) -> set[Value]:
        """Concrete machine definitions or entry live-ins, including backedges."""
        pending = [value]
        seen, result = set(), set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            if current.kind == "argument":
                pending.extend(self.incoming[current].values())
            elif current.kind == "merge":
                pending.extend(self.merges[current])
            else:
                result.add(current)
        return result


def build_register_ssa(function: MachineFunction) -> RegisterSSA:
    ssa = RegisterSSA()
    if not function.blocks:
        return ssa
    by_id = {block.id: block for block in function.blocks}
    by_inst = {inst.id: inst for inst in function.instructions}
    entry = function.blocks[0].id
    reachable = ssa.reachable_blocks
    predecessors = defaultdict(set)
    pending = [entry]
    while pending:
        start = pending.pop()
        if start in reachable:
            continue
        reachable.add(start)
        block = by_id[start]
        for i in block.instructions:
            if by_inst[i].missing:
                raise ValueError(f'i{i}: register SSA requires {", ".join(by_inst[i].missing)}')
        for edge in block.edges:
            if edge.target is not None:
                predecessors[edge.target].add(start)
                pending.append(edge.target)

    # Create one block parameter per requested (block, word). Populate incoming
    # values after scanning local instructions, so loop and irreducible backedges
    # can refer to the same parameter without recursion or unrolling.
    parameters = deque()

    def parameter(block, word):
        value = Value("argument", block, word)
        if value not in ssa.incoming:
            ssa.incoming[value] = {}
            parameters.append(value)
        return value

    outputs = {}
    for block in function.blocks:
        if block.id not in reachable:
            continue
        state = {}
        for i in block.instructions:
            inst = by_inst[i]
            for word in inst.reads:
                if word not in state:
                    state[word] = parameter(block.id, word)
                ssa.reads[i, word] = state[word]
            for word in inst.writes:
                new = Value("def", i, word)
                ssa.definitions[i, word] = new
                if word in inst.partial:
                    old = state.get(word) or parameter(block.id, word)
                    merged = Value("merge", i, word)
                    ssa.merges[merged] = new, old
                    state[word] = merged
                else:
                    state[word] = new
        outputs[block.id] = state

    while parameters:
        param = parameters.popleft()
        incoming = ssa.incoming[param]
        if param.site == entry:
            incoming[None] = Value("live_in", None, param.word)
        for pred in sorted(predecessors[param.site]):
            incoming[pred] = outputs[pred].get(param.word) or parameter(pred, param.word)
    return ssa

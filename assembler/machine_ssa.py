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

    def scan_block(self, instructions, entry, *, exec_only=False):
        """Build local def/use/merge values; the caller supplies the value at entry."""
        state = {}
        for inst in instructions:
            i = inst.id
            if exec_only:
                reads = (inst.exec.read_word,) if inst.exec.read_word is not None else ()
            else:
                reads = inst.reads
            for word in reads:
                if word not in state:
                    state[word] = entry(word)
                self.reads[i, word] = state[word]
            for word in inst.writes:
                if exec_only and word[0] not in ("PRED", "UPRED"):
                    continue
                new = Value("def", i, word)
                self.definitions[i, word] = new
                if word in inst.partial:
                    old = state.get(word) or entry(word)
                    merged = Value("merge", i, word)
                    self.merges[merged] = new, old
                    state[word] = merged
                else:
                    state[word] = new
        return state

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
        outputs[block.id] = ssa.scan_block(
            (by_inst[i] for i in block.instructions), lambda word: parameter(block.id, word))

    while parameters:
        param = parameters.popleft()
        incoming = ssa.incoming[param]
        if param.site == entry:
            incoming[None] = Value("live_in", None, param.word)
        for pred in sorted(predecessors[param.site]):
            incoming[pred] = outputs[pred].get(param.word) or parameter(pred, param.word)
    return ssa


def execution_wait_users(function, blocks, boundaries):
    """Local SSA proof for a wait on the predicate used to select issuing lanes.

    A block argument, even one with a single static origin, is insufficient to
    prove dynamic lane coverage. Likewise only the newly written side of a
    partial definition is covered. Forget local proofs after mask changes.
    """
    users = defaultdict(set)
    for block in blocks:
        ssa = RegisterSSA()
        ssa.scan_block((function.instructions[i] for i in block),
                       lambda word: Value("live_in", None, word), exec_only=True)
        first = block.start
        for i in block:
            value = ssa.exec_value(function.instructions[i])
            if value is not None and value.kind in ("def", "merge") and value.site >= first:
                users[value.site].add(i)
            if i in boundaries:
                first = i + 1
    return {i: frozenset(pcs) for i, pcs in users.items()}

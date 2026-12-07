"""Logical claim counters consumed by explicit threshold-wait operands in Machine IR."""
from dataclasses import dataclass, replace

from .scheduling_profile import PROFILE


@dataclass(frozen=True)
class ScoreboardStream:
    """Each execution of a claim site contributes to the same dynamic counter."""
    name: str
    claims: tuple[tuple[int, str], ...]  # (MachineInst.id, wr_sb or rd_sb)
    waits: tuple[int, ...]               # threshold and guard belong to the instruction


_FIELDS = {'wr_sb': 'dst_wr_sb', 'rd_sb': 'src_rel_sb'}


def threshold_operand(inst):
    for event in inst.description['events']:
        if event['kind'] == 'scoreboard.threshold_wait':
            return event['args']['board']['slot']
    return None


def check_streams(function):
    by_id = {inst.id: inst for inst in function.instructions}
    names, claims, waits = set(), set(), set()
    for stream in function.scoreboard_streams:
        if not stream.name or stream.name in names or not stream.claims or not stream.waits:
            raise ValueError(f'invalid or duplicate scoreboard stream {stream.name!r}')
        names.add(stream.name)
        for key in stream.claims:
            pc, field = key
            if pc not in by_id or key in claims or field not in _FIELDS:
                raise ValueError(f'{stream.name}: invalid or duplicate claim {key}')
            spec = by_id[pc].description['controls']['claims'][_FIELDS[field]]
            if 'domain' not in spec:
                raise ValueError(f'{stream.name}: i{pc}.{field} cannot claim a scoreboard')
            claims.add(key)
        for pc in stream.waits:
            if pc not in by_id or pc in waits or not threshold_operand(by_id[pc]):
                raise ValueError(f'{stream.name}: i{pc} must be a unique threshold wait')
            waits.add(pc)


def native_copy_streams(function):
    """Lift copy credits only when the imported claim fields identify an exclusive board."""
    insts = function.instructions
    streams = []
    if any(any(e.kind in {'call', 'return', 'indirect'} for e in i.edges)
           or 'external target' in i.missing for i in insts):
        return ()
    for group in PROFILE.async_groups:
        sites = tuple((i.id, 'wr_sb') for i in insts if i.mnemonic in group.commit)
        if not sites:
            continue
        boards = {insts[pc].controls.get(field) for pc, field in sites}
        if len(boards) != 1 or not boards <= set(PROFILE.boards):
            continue
        board, = boards
        claims = set(sites)
        if any(i.controls.get(field) in (None, board)
               for i in insts for field, slot in _FIELDS.items()
               if (i.id, field) not in claims and 'domain' in i.description['controls']['claims'][slot]):
            continue
        waits = tuple(i.id for i in insts if (slot := threshold_operand(i)) and i.slots[slot] == board)
        if waits:
            # A wait reachable from entry before any commit can observe a live-in
            # counter. A loop backedge with a claim does not rule that out.
            pending, before_commit = [0], set()
            while pending:
                pc = pending.pop()
                if pc in before_commit:
                    continue
                before_commit.add(pc)
                inst = insts[pc]
                if (pc, 'wr_sb') not in claims or (inst.exec.consulted and inst.exec.literal is not True):
                    pending.extend(edge.target for edge in inst.edges if edge.target is not None)
            if before_commit.intersection(waits):
                continue
            streams.append(ScoreboardStream(group.name, sites, waits))
    return tuple(streams)


def bindings(function):
    """Yield physical snapshots with the stream equalities imposed before gap solving."""
    check_streams(function)
    insts = function.instructions
    for inst in insts:
        inst.check_scheduling_binding()
    domains = []
    # Explicit DEPBAR list operands keep their physical meaning. Preserve
    # membership of each threshold counter in every such list on recoloring.
    masks = {i.slots['scoreboard_list'] for i in insts if i.slots.get('scoreboard_list')}
    for stream in function.scoreboard_streams:
        hints = [insts[i].slots[threshold_operand(insts[i])] for i in stream.waits]
        allowed = {sb for sb in PROFILE.boards if all(
            bool(mask & (1 << sb)) == bool(mask & (1 << hint)) for hint in hints for mask in masks)}
        domain = [sb for sb in dict.fromkeys([*hints, *PROFILE.order]) if sb in allowed]
        if not domain:
            raise ValueError(f'{stream.name}: no dedicated scoreboard satisfies its claims')
        domains.append(domain)

    def choose(index, boards):
        if index < len(domains):
            for sb in domains[index]:
                if sb not in boards:
                    yield from choose(index + 1, (*boards, sb))
            return
        bound = list(insts)
        owners = {}
        for stream, sb in zip(function.scoreboard_streams, boards, strict=True):
            owners[sb] = frozenset(stream.claims)
            for pc in stream.waits:
                inst = bound[pc]
                slot = threshold_operand(inst)
                if inst.slots[slot] != sb:
                    # Only the scoreboard selector changes. RF effects, CFG and threshold stay valid.
                    bound[pc] = replace(inst, slots={**inst.slots, slot: sb}, _analyzed_binding=None)
        yield replace(function, instructions=tuple(bound)), owners

    yield from choose(0, ())


def check_owners(controls, owners):
    for i, control in enumerate(controls):
        for field in _FIELDS:
            sb = getattr(control, field)
            if sb in owners and (i, field) not in owners[sb]:
                raise ValueError(f'i{i}.{field} reuses dedicated scoreboard SB{sb}')


def verify_bindings(function):
    if not function.scoreboard_streams:
        return
    check_streams(function)
    owners = {}
    for stream in function.scoreboard_streams:
        boards = {function.instructions[i].controls.get(field) for i, field in stream.claims}
        boards.update(function.instructions[i].slots[threshold_operand(function.instructions[i])]
                      for i in stream.waits)
        if len(boards) != 1 or not boards <= set(PROFILE.boards) or boards & owners.keys():
            raise ValueError(f'{stream.name}: threshold operand and producer claims need one dedicated scoreboard')
        sb, = boards
        owners[sb] = frozenset(stream.claims)
    check_owners((i.complete_controls() for i in function.instructions), owners)

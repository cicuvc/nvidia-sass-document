"""Logical claim counters and their threshold and full waits in Machine IR."""
from dataclasses import dataclass, replace

from .scheduling_profile import PROFILE
from .sass_cfg import opaque_islands


@dataclass(frozen=True)
class ScoreboardStream:
    """Each execution of a claim site contributes to the same dynamic counter."""
    name: str
    claims: tuple[tuple[int, str], ...]  # (MachineInst.id, wr_sb or rd_sb)
    waits: tuple[int, ...]               # DEPBAR threshold operand sites
    full_waits: tuple[int, ...] = ()     # ordinary req sites, including waits on a commit
    list_waits: tuple[int, ...] = ()     # fixed DEPBAR list operands containing this counter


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
        if not stream.name or stream.name in names or not stream.claims:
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
        if len(set(stream.full_waits)) != len(stream.full_waits) or any(
                pc not in by_id for pc in stream.full_waits):
            raise ValueError(f'{stream.name}: invalid or duplicate full wait')
        if len(set(stream.list_waits)) != len(stream.list_waits) or any(
                pc not in by_id or not by_id[pc].slots.get('scoreboard_list') for pc in stream.list_waits):
            raise ValueError(f'{stream.name}: invalid or duplicate list wait')


def _has_incoming_wait(function, claims, consumers):
    from .sass_cfg import machine_control_flow
    cfg = machine_control_flow(function, "require")
    claim_sites = {pc for pc, _ in claims}
    pending, seen = [0], set()
    while pending:
        pc = pending.pop()
        if pc in consumers:
            return True
        if pc in seen:
            continue
        seen.add(pc)
        inst = function.instructions[pc]
        if pc not in claim_sites or (inst.exec.consulted and inst.exec.literal is not True):
            pending.extend(cfg.successors[pc])
    return False


def native_copy_streams(function):
    """Lift the counter protocol before discarding the observed controls.

    All native claims on a copy counter contribute, even claims of another
    opcode. For bare code only a single unambiguous commit stream is implicit.
    """
    outside = opaque_islands(function)
    insts = [i for i in function.instructions if i.id not in outside]
    thresholds = {i.id: i.slots[slot] for i in insts if (slot := threshold_operand(i))}
    lists = {i.id: i.slots['scoreboard_list'] for i in insts if i.id not in outside and i.slots.get('scoreboard_list')}
    streams = []
    for group in PROFILE.async_groups:
        commits = [i for i in insts if i.mnemonic in group.commit]
        if not commits:
            continue
        if any(({'indirect_targets', 'external target'} & set(i.missing))
               and not any(e.kind == 'call' for e in i.edges) for i in insts):
            continue
        observed = {i.controls['wr_sb'] for i in commits if i.controls} - {PROFILE.none}
        bare = {i.id for i in commits if not i.controls}
        if bare:
            named = observed | set(thresholds.values())
            if not named:
                # ALL constrains every color equally. A partial list can name
                # the stream when it has exactly one possible member.
                selective = set(lists.values()) - {(1 << len(PROFILE.boards)) - 1}
                named = {sb for sb in PROFILE.boards if any(mask & (1 << sb) for mask in selective)}
                if not named and any(i.controls.get('req_bits') for i in insts):
                    raise ValueError('bare copy commit with unidentified native waits: supply scoreboard_streams')
            if len(named) > 1:
                raise ValueError('ambiguous bare copy commits: supply scoreboard_streams')
            board = next(iter(named), PROFILE.group_preferences[group.name])
            observed.add(board)
        for sb in sorted(observed):
            claims = tuple((i.id, field) for i in insts for field in _FIELDS
                           if i.controls.get(field) == sb or (i.id in bare and field == 'wr_sb'))
            waits = tuple(pc for pc, target in thresholds.items() if target == sb)
            full = tuple(i.id for i in insts if sb in i.controls.get('req_bits', ()))
            listed = tuple(pc for pc, mask in lists.items() if mask & (1 << sb))
            if not function.name and _has_incoming_wait(function, claims, set(waits + full + listed)):
                continue
            name = group.name if len(observed) == 1 else f'{group.name}.{sb}'
            streams.append(ScoreboardStream(name, claims, waits, full, listed))
    return tuple(streams)


def bindings(function, *, physical_operands=False):
    """Yield physical snapshots with the stream equalities imposed before gap solving."""
    check_streams(function)
    insts = function.instructions
    for inst in insts:
        inst.check_scheduling_binding()
    domains = []
    # Explicit DEPBAR list operands keep their physical meaning. Preserve
    # membership of each threshold counter in every such list on recoloring.
    outside = opaque_islands(function)
    masks = {i.id: i.slots['scoreboard_list'] for i in insts if i.id not in outside and i.slots.get('scoreboard_list')}
    bound_waits = {pc for stream in function.scoreboard_streams for pc in stream.waits}
    physical = {i.slots[slot] for i in insts if i.id not in outside and i.id not in bound_waits and (slot := threshold_operand(i))}
    for stream in function.scoreboard_streams:
        hints = [insts[i].slots[threshold_operand(insts[i])] for i in stream.waits]
        allowed = set(PROFILE.boards) - physical
        for pc, mask in masks.items():
            # A literal list still names physical bits. A stream's threshold
            # selectors must all agree on membership, including after erasure.
            members = {bool(mask & (1 << hint)) for hint in hints}
            if pc in stream.list_waits or not hints:
                members.add(pc in stream.list_waits)
            allowed = {sb for sb in allowed if members == {bool(mask & (1 << sb))}}
        if physical_operands and stream.waits:
            allowed.intersection_update(hints if len(set(hints)) == 1 else ())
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


def check_owners(controls, owners, region=None):
    for i, control in enumerate(controls):
        if region is not None and i not in region:
            continue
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
        for pc in stream.list_waits:
            if not function.instructions[pc].slots['scoreboard_list'] & (1 << sb):
                raise ValueError(f'{stream.name}: i{pc} requires a list wait on SB{sb}')
        for pc in stream.full_waits:
            if sb not in function.instructions[pc].controls.get('req_bits', ()):
                raise ValueError(f'{stream.name}: i{pc} requires a full wait on SB{sb}')
        owners[sb] = frozenset(stream.claims)
    outside = opaque_islands(function)
    check_owners((i.complete_controls() for i in function.instructions), owners,
                 set(range(len(function.instructions))) - outside if outside else None)

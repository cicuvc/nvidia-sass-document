"""Inspect ordinary NVIDIA cp.async groups in a complete Triton kernel.

The TTGIR view describes SSA token origins. The lowered LLVM and SASS views
project the CFG onto issue/commit/threshold events. Binding is restricted to
one stream and checked independently against the observed cubin protocol.
"""
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from assembler import ScoreboardStream, import_sass
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source


def ttgir_tokens(path, symbol):
    from triton._C.libtriton import ir, nvidia

    ctx = ir.context()
    ir.load_dialects(ctx)
    nvidia.load_dialects(ctx)
    module = ir.parse_mlir_module(str(path), ctx)
    if module.get_entry_func_name() != symbol:
        raise ValueError("TTGIR entry symbol mismatch")
    # Triton's Python visitor traverses nested regions in post-order.
    events, aliases, bodies, yields, functions = [], {}, {}, {}, []
    origins = {}

    def visit(op):
        name = op.get_name()
        if name == 'builtin.module':
            return
        block = op.get_block()
        region = block.get_parent().id()
        bodies[region] = block
        operands = [op.get_operand(i) for i in range(op.get_num_operands())]
        results = [op.get_result(i) for i in range(op.get_num_results())]
        if name == 'tt.func':
            functions.append(op.get_str_attr('sym_name'))
        elif name == 'scf.yield':
            yields[region] = operands
        elif name in ('scf.for', 'scf.if'):
            for j, result in enumerate(results):
                if str(result.get_type()) != '!ttg.async.token':
                    continue
                regions = [op.get_region(i).id() for i in range(op.get_num_regions())]
                incoming = {yields[r][j].id() for r in regions}
                if name == 'scf.for':
                    incoming.add(operands[3 + j].id())
                    aliases[bodies[regions[0]].get_argument(1 + j).id()] = incoming
                aliases[result.id()] = incoming
        elif name in ('ttg.async_copy_global_to_local', 'ttg.async_commit_group', 'ttg.async_wait'):
            index = len(events)
            dependencies = [v.id() for v in operands if str(v.get_type()) == '!ttg.async.token']
            events.append((name, dependencies, op.get_int_attr('num') if name == 'ttg.async_wait' else None))
            for value in results:
                origins[value.id()] = {index}
        elif 'async' in name or 'barrier' in name and name.startswith('ttng.'):
            raise ValueError(f'unsupported TTGIR protocol {name}')

    module.walk(visit)
    if functions != [symbol]:
        raise ValueError("expected one inlined TTGIR kernel")

    def resolve(values):
        pending, seen, sites = list(values), set(), set()
        while pending:
            value = pending.pop()
            if value in seen:
                continue
            seen.add(value)
            if value in origins:
                sites.update(origins[value])
            elif value in aliases:
                pending.extend(aliases[value])
            else:
                raise ValueError("unsupported TTGIR token origin")
        return sorted(sites)

    return [dict(site=i, op=name, token_origins=resolve(deps), **({'threshold': n} if n is not None else {}))
            for i, (name, deps, n) in enumerate(events)]


# The two synthetic nodes denote entry and normal exit.
ENTRY, EXIT = -1, -2


@dataclass
class EventGraph:
    labels: dict
    successors: dict


def _project(events, edges):
    """Remove non-protocol instructions, keeping branches, joins and backedges."""
    labels = {ENTRY: 'entry', EXIT: 'exit', **events}
    successors = {EXIT: ()}
    pending = [ENTRY]
    while pending:
        site = pending.pop()
        if site in successors:
            continue
        frontier = list(edges[site])
        seen, targets = set(), set()
        while frontier:
            pc = frontier.pop()
            if pc in labels:
                targets.add(pc)
            elif pc not in seen:
                seen.add(pc)
                frontier.extend(edges[pc])
        successors[site] = tuple(sorted(targets))
        pending.extend(targets - successors.keys())
    if events.keys() - successors.keys():
        raise ValueError("unreachable copy sites require explicit binding")
    return EventGraph({pc: labels[pc] for pc in successors}, successors)


def _llvm_event(inst):
    args = list(inst.operands)
    callee = args[-1]
    stem = 'llvm.nvvm.cp.async.'
    if callee.name == stem + 'commit.group':
        return 'commit'
    if callee.name == stem + 'wait.group' and args[0].is_constant:
        return f'wait {args[0].get_constant_value()}'
    if callee.value_kind.name == 'inline_asm':
        asm = str(callee)
        if 'cp.async' in asm:
            if not re.search(r'"cp\.async\.(?:ca|cg)\.shared\.global\s+[^";]+;"', asm):
                raise ValueError(f'unsupported inline copy protocol: {asm}')
            return 'issue'
        if re.search(r'\b(?:bra|call|ret|mbarrier)\b', asm):
            raise ValueError("opaque inline control flow or barrier")
    elif not callee.name.startswith('llvm.') or 'cp.async' in callee.name or 'mbarrier' in callee.name:
        raise ValueError(f'unsupported call in LLVM copy region: {callee.name}')
    return None


def llvm_events(path, symbol):
    from llvmlite import binding as llvm

    with llvm.parse_assembly(Path(path).read_text()) as module:
        module.verify()
        fn = module.get_function(symbol)
        if fn.is_declaration:
            raise ValueError(f'{symbol} has no LLVM body')
        blocks = [list(b.instructions) for b in fn.blocks]
        first, pc = {}, 0
        for block, instructions in zip(fn.blocks, blocks, strict=True):
            first[block] = pc
            pc += len(instructions)
        events, edges = {}, {ENTRY: (0,)}
        pc = 0
        for instructions in blocks:
            for inst in instructions:
                if inst.opcode == 'call' and (event := _llvm_event(inst)):
                    events[pc] = event
                edges[pc] = (pc + 1,)
                pc += 1
            if inst.opcode in ('br', 'switch'):
                edges[pc - 1] = tuple(first[b] for b in inst.operands if b.value_kind.name == 'basic_block')
            elif inst.opcode == 'ret':
                edges[pc - 1] = (EXIT,)
            else:
                raise ValueError(f'unsupported LLVM terminator {inst.opcode}')
        return _project(events, edges)


def sass_events(function):
    events, edges = {}, {ENTRY: (0,)}
    for inst in function.instructions:
        targets = []
        for edge in inst.edges:
            if edge.kind == 'exit':
                targets.append(EXIT)
            elif edge.kind in ('next', 'branch') and edge.target is not None:
                targets.append(edge.target)
            else:
                raise ValueError(f'i{inst.id}: unsupported CFG edge {edge.kind}')
        edges[inst.id] = targets
        if inst.mnemonic == 'LDGSTS':
            events[inst.id] = 'issue'
        elif inst.mnemonic == 'LDGDEPBAR':
            events[inst.id] = 'commit'
        elif inst.mnemonic == 'DEPBAR':
            if inst.opcode != 'DEPBAR.LE' or 'cnt' not in inst.slots or inst.slots.get('scoreboard_list'):
                raise ValueError(f'i{inst.id}: requires explicit threshold/list binding')
            events[inst.id] = f"wait {inst.slots['cnt']}"
        elif inst.mnemonic.startswith(('UTMA', 'SYNCS', 'ARRIVES', 'UBLKCP')):
            raise ValueError(f'i{inst.id}: additional protocol {inst.opcode}')
    return _project(events, edges)


def counter_graph(graph):
    events = {pc: label for pc, label in graph.labels.items()
              if pc >= 0 and label != 'issue'}
    return _project(events, graph.successors)


def commit_inputs(graph):
    """Static may-issue sites since the last dynamic commit on each CFG path."""
    groups = {pc: set() for pc, label in graph.labels.items() if label == 'commit'}
    for pc, label in graph.labels.items():
        if label != 'issue':
            continue
        seen, pending = set(), list(graph.successors[pc])
        while pending:
            site = pending.pop()
            if site in groups:
                groups[site].add(pc)
            elif site not in seen:
                seen.add(site)
                pending.extend(graph.successors[site])
    return {pc: sorted(sites) for pc, sites in groups.items()}


def compare_graphs(left, right):
    """Compare possible next event classes up to bisimulation, ignoring branch predicates."""
    graphs = (left, right)
    colors = {(n, pc): label for n, g in enumerate(graphs) for pc, label in g.labels.items()}
    while True:
        classes, refined = {}, {}
        for (n, pc), color in colors.items():
            followers = frozenset(colors[n, j] for j in graphs[n].successors[pc])
            signature = (color, followers)
            refined[n, pc] = classes.setdefault(signature, len(classes))
        if refined[0, ENTRY] != refined[1, ENTRY]:
            raise ValueError('LLVM and SASS copy-event CFGs disagree')
        if len(classes) == len(set(colors.values())):
            return
        colors = refined


def extract_protocol(ttgir, llir, cubin, symbol, *, output=None):
    functions = [f for f in dump_cubin(str(cubin)) if f.name == symbol]
    if len(functions) != 1:
        raise ValueError(f'expected one cubin entry named {symbol}')
    tokens = ttgir_tokens(ttgir, symbol)
    if not any(e['op'] == 'ttg.async_copy_global_to_local' for e in tokens):
        raise ValueError('no ordinary async copy in TTGIR')
    lowered = llvm_events(llir, symbol)
    source_thresholds = {e['threshold'] for e in tokens if 'threshold' in e}
    lowered_thresholds = {int(label.split()[1]) for label in lowered.labels.values() if label.startswith('wait ')}
    if source_thresholds != lowered_thresholds:
        raise ValueError('TTGIR and LLVM wait thresholds disagree')
    native = import_sass(normalize_source(lift_function(functions[0])))
    bare = replace(native, instructions=tuple(replace(i, controls={}) for i in native.instructions),
                   scoreboard_streams=())
    final = sass_events(bare)
    # Copy instructions enqueue work; only commits increment the counter.
    # If-conversion may turn alternative copies into guarded sequential issues.
    compare_graphs(counter_graph(lowered), counter_graph(final))
    claims = tuple((pc, 'wr_sb') for pc in sorted(final.labels) if final.labels[pc] == 'commit')
    waits = tuple(pc for pc in sorted(final.labels) if final.labels[pc].startswith('wait '))
    if not claims or not waits or 'issue' not in final.labels.values():
        raise ValueError('expected copy, commit and threshold wait')
    stream = ScoreboardStream('copy-group', claims, waits)
    # LLVM cannot rule out extra req/list waits or claims sharing the native
    # counter. Keep the observed schedule as an independent acceptance check.
    if native.scoreboard_streams != (stream,):
        raise ValueError(f'native counter membership or waits differ: {native.scoreboard_streams}')
    scheduled = replace(bare, scoreboard_streams=(stream,)).schedule()
    scheduled.verify_schedule()
    if output is not None:
        from .schedule import CONTROL, _replace_words
        section = load_kernel(str(cubin), symbol)
        words = scheduled.encode()
        for (lo, hi), (old_lo, old_hi) in zip(words, section.words, strict=True):
            if lo != old_lo or (hi ^ old_hi) & ~CONTROL:
                raise ValueError('replacement changed non-control bits')
        if Path(output).resolve() == Path(cubin).resolve():
            raise ValueError('output would overwrite native cubin')
        Path(output).write_bytes(_replace_words(Path(cubin).read_bytes(), section, words))
    return dict(symbol=symbol, ttgir=tokens, llvm=asdict(lowered), sass=asdict(final),
                llvm_commit_inputs=commit_inputs(lowered), sass_commit_inputs=commit_inputs(final),
                stream=asdict(stream), verified=True)

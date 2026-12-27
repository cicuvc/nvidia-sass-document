"""A final instruction layout and its selected variants, shared by all frontends."""
from dataclasses import dataclass, field, replace

from .operand import KernelDecl, OperandKind
from .sass_builtins import expand_builtins
from .sass_cfg import instruction_layout
from .sass_parser import Lexer, Parser


def _import_match(matcher, inst, cache):
    """Reuse catalog selection for identical physical inputs within one import."""
    # Use a cheap index for common register and memory operands. Check every
    # operand field on a hit, including group widths, suffixes and raw FP bits.
    key = (inst.mnemonic, tuple(inst.modifiers), inst.pred, inst.pred_not, inst.pred_uniform,
           tuple((op.value, op.offset, op.addr_reg) for op in inst.operands))
    hit = cache.get(key)
    if hit is not None and hit[0] == inst.operands:
        match = hit[1]
        # Catalog records are shared as in a fresh match. Keep per-PC inputs
        # and bindings independent. Controls and line numbers live on inst.
        return replace(match, slot_map=match.slot_map.copy(), inputs=match.inputs.copy(),
                       warnings=match.warnings.copy(), op_sizes=match.op_sizes.copy(),
                       operand_groups=[group.copy() for group in match.operand_groups])
    match = matcher.match(inst)
    if len(cache) >= 256:
        cache.clear()
    cache[key] = inst.operands, match
    return match


@dataclass
class BoundProgram:
    kernel: KernelDecl
    declared: bool
    instructions: list
    matches: list
    labels: dict
    sites: dict
    rows: list
    replacements: list = field(default_factory=list)
    coop_offsets: list = field(default_factory=list)
    coop_masks: list = field(default_factory=list)
    expansions: list = field(default_factory=list)
    label_operands: dict = field(default_factory=dict)

    @classmethod
    def parse(cls, source, matcher, *, unscheduled=False, name="", import_ir=False):
        tokens = Lexer(source).tokenize()
        parser = Parser(tokens, unscheduled=unscheduled)
        declared = any(t.type == 'FN_DIRECTIVE' for t in tokens)
        kernel = parser.parse_kernel() if declared else KernelDecl(name=name, instructions=parser.parse())
        if any(t.type != 'NEWLINE' for t in tokens[parser.pos:]):
            raise ValueError('expected exactly one kernel')
        sites = {}
        if unscheduled:
            original = (i for i in kernel.instructions if not i.mnemonic.startswith('_'))
            sites = {id(inst): site for inst, site in zip(original, parser.control_sites, strict=True)}
        attributes = kernel.attributes.copy()
        expansions = []
        expand_builtins(kernel, expansions=expansions, reschedule=unscheduled and not import_ir)
        expansions = list(zip(parser.builtin_sites, expansions, strict=True))
        replacements = []
        if declared and expansions:
            pragmas = [f'#pragma {key}({v})' for key, v in kernel.attributes.items()
                       if attributes.get(key) != v]
            pos = next(t.col + 1 for t in tokens if t.type == 'LBRACE')
            if pragmas:
                replacements.append(((pos, pos), '\n' + '\n'.join(pragmas) + '\n'))
        label_operands = {}
        if import_ir:
            for inst in kernel.instructions:
                for n, operand in enumerate(inst.operands):
                    if operand.kind == OperandKind.LABEL:
                        label_operands[id(inst), n] = operand.value
        instructions, labels = instruction_layout(kernel.instructions)
        cache = None
        if import_ir:
            from .catalog_v2 import CatalogMatcher
            if type(matcher) is CatalogMatcher:
                cache = {}
        matches = []
        for pc, inst in enumerate(instructions):
            try:
                match = matcher.match(inst) if cache is None else _import_match(matcher, inst, cache)
                matches.append(match)
            except Exception as exc:
                raise type(exc)(f'inst {pc}: {exc}') from exc
        program = cls(kernel, declared, instructions, matches, labels, sites, [], replacements,
                      expansions=expansions, label_operands=label_operands)
        pc = 0
        for inst in kernel.instructions:
            if inst.mnemonic == '_coop_group_':
                if pc == len(instructions):
                    raise ValueError('#coop_group must be followed by a real instruction')
                if program.coop_offsets[-1:] == [pc * 16]:
                    raise ValueError(f'duplicate #coop_group annotation at offset {pc * 16:#x}')
                program.coop_offsets.append(pc * 16)
                program.coop_masks.append(int(inst.label))
            elif inst.mnemonic == '_label_':
                program.rows.append((inst, None, pc * 16))
            else:
                program.rows.append((inst, matches[pc], pc * 16))
                pc += 1
        return program

    def encode(self, encoder):
        words = []
        for i, (inst, match) in enumerate(zip(self.instructions, self.matches, strict=True)):
            try:
                words.append(encoder.encode(match, inst.sched))
            except Exception as exc:
                raise type(exc)(f'inst {i}: {exc}') from exc
        return words

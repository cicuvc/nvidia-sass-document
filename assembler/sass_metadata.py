"""Collect cubin metadata from selected operands at their final PCs."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import struct

from .sass_cond import ConditionEvaluator
from .sass_effects import physical_effects
from .sass_latencies import model_for


RULES = json.loads((Path(__file__).with_name('targets') / 'cubin_metadata.json').read_text())


@dataclass
class CodeMetadata:
    max_gpr: int = 0
    barriers: int = 0
    reg_reconfiguration: bool = False
    exits: list = field(default_factory=list)
    warp_wide: list = field(default_factory=list)
    mbarriers: list = field(default_factory=list)

    @classmethod
    def collect(cls, program, db):
        meta = cls()
        for pc, (inst, match) in enumerate(zip(program.instructions, program.matches, strict=True)):
            variant, slots = match.variant, match.slot_map
            mnemonic = variant['mnemonic']
            offset = pc * 16
            if "record" in variant:
                from .catalog_v2 import bound_metadata, v2_metadata_for_instruction
                record = variant["record"]
                facts = bound_metadata(record, match.inputs, db["profile"])
                resolved = v2_metadata_for_instruction(dict(record, metadata=facts), slots, db["profile"],
                                                       db, variant, offset)
                meta.exits.extend(resolved["exits"])
                meta.warp_wide.extend(resolved["warp_wide"])
                meta.reg_reconfiguration |= resolved["reg_reconfiguration"]
                meta.barriers = max(meta.barriers, resolved["barriers"])
                meta.mbarriers.extend(resolved["mbarriers"])
                reads, writes, *_ = physical_effects(inst, match, db, model_for(db), strict=False)
                high = max((i for file, i in reads.keys() | writes.keys() if file == "GPR"), default=0)
                meta.max_gpr = max(meta.max_gpr, high)
                continue
            if mnemonic in RULES['exit']:
                meta.exits.append(offset)
            if mnemonic in RULES['warp_wide']:
                meta.warp_wide.append(offset)
            if mnemonic in RULES['register_reconfiguration']:
                meta.reg_reconfiguration = True
            if mnemonic == 'BAR':
                bar = next((f['rhs'] for f in variant['encoding'] if f['name'] == 'barname'), None)
                if bar is None:
                    meta.barriers = 16
                elif bar in ('Sb', '*0'):
                    meta.barriers = max(meta.barriers, slots.get(bar, 0) + 1)
            rule = RULES['mbarriers'].get(variant['class'])
            if rule:
                for conditions, flags in rule['cases']:
                    if all(slots.get(key) == value for key, value in conditions.items()):
                        uniform_only = rule['address'] == 'URa'
                        flags |= slots[rule['address']] << 16
                        base = 255 if uniform_only else slots['Ra']
                        disp = slots['URa_offset' if uniform_only else 'Ra_offset']
                        meta.mbarriers.append(struct.pack('<4I', offset, base, disp & 0xffffffff, flags))
                        break
            # A register group may be explicit in the text, or its width may
            # depend on a modifier of the selected form (including address pairs).
            if match.physical_operands is not None:
                reads, writes, *_ = physical_effects(inst, match, db, model_for(db), strict=False)
                high = max((word for file, word in reads.keys() | writes.keys() if file == 'GPR'), default=0)
                meta.max_gpr = max(meta.max_gpr, high)
            else:
                evaluator = ConditionEvaluator(db, slots)
                predicates = variant['predicates']
                for slot in variant['format']['slots']:
                    if slot['type'] not in ('Register', 'NonZeroRegister'):
                        continue
                    role = slot['name']
                    base = slots.get(role, 255)
                    if base == 255:
                        continue
                    keys = [f'ILABEL_{role}_SIZE']
                    if role in ('Rd', 'Rd2'):
                        keys.append('IDEST_SIZE' if role == 'Rd' else 'IDEST2_SIZE')
                    elif role in ('Ra', 'Rb', 'Rc', 'Re'):
                        keys.append(f'ISRC_{role[1].upper()}_SIZE')
                    bits = max((evaluator.eval_int(predicates[k]) or 32 for k in keys if k in predicates),
                               default=32)
                    meta.max_gpr = max(meta.max_gpr, base + max(1, (bits + 31) // 32) - 1)
            for op in inst.operands:
                if op.kind.name == 'REG' and op.regs:
                    meta.max_gpr = max(meta.max_gpr, max((r for r in op.regs if r != 255), default=0))
        return meta

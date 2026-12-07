"""Evaluate expanded sm120 catalog expressions and encode bound instructions."""
from __future__ import annotations

import json
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any

from .operand import Sched
from .sass_cond import ConditionEvaluator
from .sass_encoder import EncodeError, SassEncoder
from .sass_matcher import SassMatcher
from .sass_latencies import LatencyModel

MASK64 = (1 << 64) - 1


class CheckFailure(ValueError):
    pass


class NeedsInput(RuntimeError):
    pass


def eval_float_conversion(
    slot_name: str,
    spec: str,
    slots: dict,
    db: dict,
    raw_field: dict | None,
) -> int:
    raw32 = slots.get(f"{slot_name}_raw32")
    if raw32 is not None and raw_field is not None:
        return (
            (int(raw32) >> 16) & 0xFFFF
            if raw_field["targets"][0][0] >= 48
            else int(raw32) & 0xFFFF
        )
    value = slots[slot_name]
    f32 = (
        float(value)
        if isinstance(value, float)
        else struct.unpack(">f", struct.pack(">I", int(value) & 0xFFFFFFFF))[0]
    )
    choices = [part.strip() for part in spec.split(",")]
    evaluator = ConditionEvaluator(db, slots)
    fmt = choices[-1]
    for condition, candidate in zip(choices[:-1:2], choices[1:-1:2], strict=True):
        take = evaluator.eval_int(condition)
        if take is None:
            raise NeedsInput(f"cannot evaluate float format condition {condition}")
        if take:
            fmt = candidate
            break
    if fmt == "F16Imm":
        return struct.unpack(">H", struct.pack(">e", f32))[0]
    if fmt == "E8M7Imm":
        return struct.unpack(">I", struct.pack(">f", f32))[0] >> 16
    if fmt == "F32Imm":
        return struct.unpack(">I", struct.pack(">f", f32))[0]
    if fmt == "F64Imm" and raw_field is not None and raw_field.get("width") == 32:
        return struct.unpack(">II", struct.pack(">d", f32))[0]
    raise CheckFailure(f"unsupported v2 float conversion {fmt}")


def eval_expr(
    expr: Any,
    slots: dict,
    profile: dict,
    db: dict,
    raw_variant: dict | None = None,
    raw_field: dict | None = None,
) -> Any:
    if isinstance(expr, (int, bool)):
        return expr
    if not isinstance(expr, dict):
        raise NeedsInput(f"non-expression {expr!r}")
    if "slot" in expr:
        if expr["slot"] not in slots:
            raise NeedsInput(f"unbound slot {expr['slot']}")
        return slots[expr["slot"]]
    if "control" in expr:
        if expr["control"] not in slots:
            raise NeedsInput(f"unbound control {expr['control']}")
        return slots[expr["control"]]
    if "symbol" in expr:
        symbol = profile["symbols"][expr["symbol"]]
        if symbol["kind"] == "constant":
            return symbol["value"]
        if symbol["kind"] == "isa_literal":
            return symbol["value"]
        if symbol["kind"] in {
            "memory_space", "memory_identity", "memory_order", "memory_scope",
        }:
            return symbol["value"]
        raise NeedsInput(f"symbol {expr['symbol']} needs a runtime environment")
    op, args = expr["op"], expr["args"]
    if op == "flow.may_skip":
        # Any lane predicate can suppress transfer, including a negated PT.
        # For forms with lane modes retain both paths for explicit modifiers.
        return ((args[0] and slots["_written_modifiers"]) or
                any(slots[a["slot"]] != 7 or slots.get(a["slot"] + "_not", 0) for a in args[1:]))
    if op == "field.slot":
        symbol = profile["symbols"][args[0]["symbol"]]
        return int(slots[symbol["name"] if "name" in symbol else args[0]["symbol"].removeprefix("slot.")]) // int(args[1])
    if op == "field.default":
        name = args[0]["symbol"].removeprefix("slot.")
        return int(slots.get(name, eval_expr(args[1], slots, profile, db, raw_variant, raw_field)))
    if op == "field.scaled_product":
        name = args[0]["symbol"].removeprefix("slot.")
        return int(slots[name]) * int(args[1]) // int(args[2])
    if op == "field.scaled_slot":
        name = args[0]["symbol"].removeprefix("slot.")
        return (int(slots[name]) // int(args[1])) & int(args[2])
    if op == "field.attribute":
        if "slot" not in args[0]:
            raise NeedsInput("attribute base is not a direct slot")
        name = args[0]["slot"]
        attr_symbol = profile["symbols"][args[1]["symbol"]]
        attr = attr_symbol["name"]
        return int(slots.get(f"{name}_{attr}", 0))
    if op == "field.table":
        table_name = args[0]["symbol"].removeprefix("table.")
        table = profile["symbols"]["table." + table_name]
        values = []
        for arg in args[1:]:
            value = eval_expr(arg, slots, profile, db, raw_variant, raw_field)
            values.append(str(value))
        expected = tuple(values)
        if "catalog_tables" in db:
            try:
                return db["catalog_tables"][table_name][expected]
            except KeyError as exc:
                raise CheckFailure(f"{table_name}: no row for {expected}") from exc
        for row in table["rows"]:
            if tuple(map(str, row["in"])) == expected:
                return int(str(row["out"]), 0)
        raise CheckFailure(f"{table_name}: no row for {expected}")
    if op == "field.varlat":
        name = args[0]["symbol"].removeprefix("slot.")
        return min(int(slots[name]), 7)
    if op == "field.identical":
        names = [arg["symbol"].removeprefix("slot.") for arg in args]
        values = {int(slots[name]) for name in names}
        if len(values) != 1:
            raise CheckFailure(f"IDENTICAL operands differ: {names}")
        return values.pop()
    if op == "field.float":
        slot_name = args[0]["symbol"].removeprefix("slot.")
        spec = profile["symbols"][args[1]["symbol"]]["value"]
        return eval_float_conversion(slot_name, spec, slots, db, raw_field)
    if op == "width.words":
        symbol = profile["symbols"][args[0]["symbol"]]
        bits = ConditionEvaluator(db, slots).eval_int(symbol["expression"])
        if bits is None:
            raise NeedsInput(f"cannot evaluate width {args[0]['symbol']}")
        return max(1, (int(bits) + 31) // 32)
    if op == "memory.bytes":
        symbol = profile["symbols"][args[0]["symbol"]]
        bits = ConditionEvaluator(db, slots).eval_int(symbol["expression"])
        if bits is None:
            raise NeedsInput(f"cannot evaluate memory width {args[0]['symbol']}")
        return max(1, (int(bits) + 7) // 8)
    if op == "memory.size":
        value = int(eval_expr(args[0], slots, profile, db, raw_variant, raw_field))
        symbol = profile["symbols"][args[1]["symbol"]]
        mapping = symbol["bytes_by_value"]
        if str(value) in mapping:
            return int(mapping[str(value)])
        if "*" in mapping:
            return int(mapping["*"])
        raise CheckFailure(
            f"memory size {args[1]['symbol']} has no mapping for value {value}"
        )
    if op == "input.value":
        raise NeedsInput(f"runtime input {args[0]['symbol']}")
    if op == "isa.condition":
        symbol = profile["symbols"][args[0]["symbol"]]
        return ConditionEvaluator(db, slots).evaluate(symbol["expression"])
    if op == "select":
        cond = eval_expr(args[0], slots, profile, db, raw_variant, raw_field)
        return eval_expr(args[1] if cond else args[2], slots, profile, db, raw_variant, raw_field)
    if op == "not":
        return not bool(eval_expr(args[0], slots, profile, db, raw_variant, raw_field))
    left = eval_expr(args[0], slots, profile, db, raw_variant, raw_field)
    right = eval_expr(args[1], slots, profile, db, raw_variant, raw_field)
    if op == "eq":
        return left == right
    if op == "ne":
        return left != right
    if op == "and":
        return bool(left) and bool(right)
    if op == "or":
        return bool(left) or bool(right)
    if op == "add":
        return int(left) + int(right)
    if op == "bit.member":
        return bool(int(left) & (1 << int(right)))
    if op == "bit.mask":
        return int(left) << int(right)
    if op == "bit.and":
        return int(left) & int(right)
    raise NeedsInput(f"cannot evaluate op {op}")


def set_bits(lo: int, hi: int, targets: list[list[int]], width: int, value: int) -> tuple[int, int]:
    word = (hi << 64) | lo
    for high, low in targets:
        span = high - low + 1
        width -= span
        mask = (1 << span) - 1
        word = (word & ~(mask << low)) | (((value >> width) & mask) << low)
    return word & MASK64, word >> 64


def encode_record(record: dict, slots: dict, profile: dict, db: dict) -> tuple[int, int]:
    for check in record["encoding"]["checks"]:
        active = eval_expr(check["when"], slots, profile, db)
        if active and eval_expr(check["require"], slots, profile, db) is not True:
            raise CheckFailure(f"{record['id']}: {check.get('error', check['id'])}: {check.get('message', 'encoding condition failed')}")
    lo = hi = 0
    for field in record["encoding"]["fields"]:
        source = {"targets": field["to"], "width": sum(hi - lo + 1 for hi, lo in field["to"])}
        try:
            value = eval_expr(field["value"], slots, profile, db, raw_field=source)
        except (NeedsInput, ValueError, KeyError, TypeError, IndexError) as exc:
            raise CheckFailure(f"{record['id']}.{field['id']}: {exc}") from exc
        lo, hi = set_bits(lo, hi, field["to"], int(source["width"]), int(value))
    return lo, hi


class CatalogMatcher(SassMatcher):
    """Use the shared operand parser with catalog-declared selection rules."""
    def _try_match(self, variant, inst):
        return self.bind_pattern(variant, inst, variant["_op_groups"])

    @staticmethod
    def _encoded_names(variant):
        return variant["record"]["syntax"]["encoded_modifiers"]

    def _fill_encoding_defaults(self, variant, slots):
        for name, value in variant["record"]["syntax"]["binding_defaults"].items():
            slots.setdefault(name, value)


class CatalogEncoder:
    def __init__(self, profile, db):
        self.profile = profile
        self.db = db

    def encode(self, match, sched=None):
        slots = match.slot_map.copy()
        SassEncoder._apply_sched(slots, sched or Sched.default())
        try:
            return encode_record(match.variant["record"], slots, self.profile, self.db)
        except (CheckFailure, NeedsInput, KeyError, TypeError, ValueError) as exc:
            raise EncodeError(str(exc)) from exc


def _binding_form(record, profile):
    syntax = record["syntax"]
    modifiers = syntax["modifiers"]
    slots = []
    for name in dict.fromkeys([*modifiers, *record["slots"]]):
        slot = record["slots"][name]
        default = slot.get("default")
        if isinstance(default, dict):
            default = profile["symbols"][default["symbol"]]["value"]
        slots.append({"name": name, "accept": slot.get("accept", ()), "type": slot["type"], "modifier": name in modifiers,
                      "default": str(default) if default is not None else None})
    indices = {s["name"]: i for i, s in enumerate(slots)}
    groups = [[indices[operand["bind"][part["binder"]]]
               for part in profile["syntaxPatterns"][operand["pattern"]]["parts"]]
              for operand in syntax["operands"]]
    conditions = []
    for check in record["encoding"]["checks"]:
        expression = check["require"]
        if isinstance(expression, dict) and expression.get("op") == "isa.condition":
            symbol = expression["args"][0]["symbol"]
            conditions.append(dict(predicate=profile["symbols"][symbol]["expression"],
                                   error=check["error"], message=check["message"]))
    timing = record["timing"]
    properties = dict(INSTRUCTION_TYPE=timing["instruction_type"], MIN_WAIT_NEEDED=timing["issue_min"],
                      BRANCH_TYPE=timing["branch_type"], MEM_SCBD_TYPE=timing["mem_scbd_type"])
    return {
        "record": record, "class": record["id"], "mnemonic": record["mnemonic"],
        "properties": properties, "is_alternate": syntax["alternate"],
        "format": {"slots": slots}, "operand_groups": groups,
        "conditions": conditions, "predicates": syntax["operand_widths"],
    }


@lru_cache
def sm120_backend():
    root = Path(__file__).with_name("targets") / "sm120" / "v2" / "generated"
    profile = json.loads((root / "profile.json").read_text())
    catalog = json.loads((root / "catalog.json").read_text())
    return catalog_backend(profile, catalog)


def catalog_backend(profile, catalog):
    if catalog["schema_version"] != 2 or catalog["profile"] != profile["id"]:
        raise ValueError("incompatible sm120 variant catalog or profile")
    order = profile["selection_order"]
    if len(order) != len(catalog["variants"]) or set(order) != catalog["variants"].keys():
        raise ValueError("selection_order must contain every catalog form exactly once")
    env = profile["condition_environment"].copy()
    env["enums"] = {**env["enums"], **{name: t["enum"] for name, t in
                                      profile["types"].items() if "enum" in t}}
    env["catalog_tables"] = {symbol["name"]: {tuple(map(str, row["in"])): int(str(row["out"]), 0)
                                              for row in symbol["rows"]}
                             for symbol in profile["symbols"].values() if symbol["kind"] == "isa_table"}
    env["latency_model"] = LatencyModel({
        "version": 1, "connectors": profile["connectors"], "groups": profile["latencyGroups"],
        "endpoints": profile["latencyEndpoints"], "conditions": profile["latencyConditions"],
        "range_properties": profile["latencyRangeProperties"], "tables": profile["latencyTables"],
        "defaults": profile["latencyDefaults"],
    })
    env["profile"] = profile
    env["variants"] = [_binding_form(catalog["variants"][key], profile)
                       for key in order]
    return CatalogMatcher(env), CatalogEncoder(profile, env)


def bound_flow(record, slots, modifiers, profile, db):
    bindings = dict(slots, _written_modifiers=bool(modifiers))
    return [e for e in record["flow"] if eval_expr(e["when"], bindings, profile, db)]


def require(condition, message):
    if not condition:
        raise CheckFailure(message)


def resolve_effect_roles(
    record: dict,
    slots: dict,
    profile: dict,
    db: dict,
    raw: dict,
    ranges: dict | None = None,
    guarded: bool | None = None,
    strict=True,
) -> tuple[set, set, set, dict, dict]:
    reads, writes, partial = set(), set(), set()
    read_roles, write_roles = {}, {}
    for effect in record["effects"]:
        try:
            enabled = eval_expr(effect["when"], slots, profile, db, raw, None)
        except NeedsInput:
            enabled = True
        if not enabled:
            continue
        place = effect["place"]
        file_name = place["file"]
        keys = set()
        if place["kind"] == "range":
            base = int(eval_expr(place["base"], slots, profile, db, raw, None))
            count = int(eval_expr(place["count"], slots, profile, db, raw, None))
            keys = {(file_name, index) for index in range(base, base + count)}
        elif place["kind"] == "members":
            mask = int(eval_expr(place["mask"], slots, profile, db, raw, None))
            keys = {(file_name, index) for index in range(mask.bit_length()) if mask & (1 << index)}
        elif place["kind"] == "indexed":
            if ranges is None:
                if strict:
                    raise ValueError(f"{record['mnemonic']}: indexed register footprint is dynamic")
                continue
            width = eval_expr(place["count"], slots, profile, db, raw, None)
            keys = {(file_name, i) for i in indexed_resources(effect, ranges, width)}
        if effect["access"] in {"read", "read_write"}:
            reads.update(keys)
            for key in keys:
                read_roles.setdefault(key, set()).update(effect["connectors"])
        if effect["access"] in {"write", "read_write"}:
            writes.update(keys)
            for key in keys:
                write_roles.setdefault(key, set()).update(effect["connectors"])
        if effect["coverage"] == "partial" and (guarded is not False or place["kind"] == "indexed"
                or "Pnz" in effect["connectors"] or slots.get("PixMaskU04", 15) != 15
                or effect["id"] == "implicit.predicate_write"):
            partial.update(keys)
    return reads, writes, partial, read_roles, write_roles


def bound_metadata(record, inputs, profile):
    facts = list(record["metadata"])
    if "warp_wide_site" in inputs:
        require(type(inputs["warp_wide_site"]) is bool, "warp_wide_site must be boolean")
        return [dict(f, when=True) if f["kind"] == "elf.warp_wide_site" else f
                for f in facts if f["kind"] != "elf.warp_wide_site" or inputs["warp_wide_site"]]
    if "mbarrier_source" not in inputs:
        return facts
    source = inputs["mbarrier_source"]
    rule = profile["mbarrier_source"][record["id"]]
    if source == "none":
        return [f for f in facts if f["kind"] != "elf.mbarrier"]
    if "phase_modes" in rule:
        require(isinstance(source, str) and source in rule["phase_modes"], "expected state, parity or none")
        return [dict(f, args=dict(f["args"], flags=f["args"]["flags"] + rule["phase_modes"][source]))
                if f["kind"] == "elf.mbarrier" else f for f in facts]
    require(isinstance(source, dict) and set(source) == {"pending_count_ur"}, "expected pending_count_ur or none")
    ur = source["pending_count_ur"]
    require(type(ur) is int and (0 <= ur < 63 or ur == 255), "invalid pending-count address UR")
    facts.append({"id": "metadata.pending_count", "kind": "elf.mbarrier", "when": True,
                  "args": {"pc": {"op": "input.value", "args": [{"symbol": "input.pc"}]},
                           "address": ur, "gpr": 255, "displacement": 0, "flags": rule["pending_count_kind"]}})
    return facts


def indexed_resources(effect, ranges, width):
    """Caller ranges are inclusive possible base indices, in architectural GPRs."""
    selector = effect["place"]["index_effect"].split(".", 1)[1]
    if ranges is None or selector not in ranges:
        raise NeedsInput(f"dynamic_register_range.{selector}")
    interval = ranges[selector]
    require(isinstance(interval, list) and len(interval) == 2
            and all(type(i) is int for i in interval), f"invalid base range for {selector}")
    low, high = interval
    require(0 <= low <= high and high + width <= 255, f"{selector} range exceeds R0..R254")
    return range(low, high + width)



def eval_metadata_expr(
    expr: Any,
    slots: dict,
    profile: dict,
    db: dict,
    raw: dict,
    pc: int,
) -> Any:
    if (
        isinstance(expr, dict)
        and expr.get("op") == "input.value"
        and expr.get("args") == [{"symbol": "input.pc"}]
    ):
        return pc
    return eval_expr(expr, slots, profile, db, raw, None)


def v2_metadata_for_instruction(
    record: dict,
    slots: dict,
    profile: dict,
    db: dict,
    raw: dict,
    pc: int,
) -> dict:
    result = {
        "exits": [],
        "warp_wide": [],
        "reg_reconfiguration": False,
        "barriers": 0,
        "mbarriers": [],
    }
    mbarrier_reported = False
    for fact in record["metadata"]:
        if fact["kind"] == "elf.mbarrier" and mbarrier_reported:
            continue
        try:
            enabled = eval_metadata_expr(fact["when"], slots, profile, db, raw, pc)
        except NeedsInput:
            if fact["kind"] != "elf.warp_wide_site":
                raise
            enabled = record["mnemonic"] in profile["warp_wide_defaults"]
        if not enabled:
            continue
        args = {
            name: eval_metadata_expr(value, slots, profile, db, raw, pc)
            for name, value in fact["args"].items()
        }
        if fact["kind"] == "elf.exit_site":
            result["exits"].append(int(args["pc"]))
        elif fact["kind"] == "elf.warp_wide_site":
            result["warp_wide"].append(int(args["pc"]))
        elif fact["kind"] == "elf.reg_reconfiguration":
            result["reg_reconfiguration"] = True
        elif fact["kind"] == "elf.named_barrier_count":
            result["barriers"] = max(result["barriers"], int(args["count"]))
        elif fact["kind"] == "elf.mbarrier":
            flags = int(args["flags"]) | int(args["address"]) << 16
            result["mbarriers"].append(struct.pack("<4I", int(args["pc"]), args["gpr"], args["displacement"] & 0xffffffff, flags))
            mbarrier_reported = True
    return result


def attach_inputs(program, by_site, db):
    """Bind caller facts by final instruction index or label after expansion."""
    profile = db["profile"]
    if not isinstance(by_site, dict):
        raise ValueError("instruction_inputs must map instruction indices or labels to inputs")
    seen = set()
    for site, inputs in by_site.items():
        pc = program.labels.get(site) if isinstance(site, str) else site
        if type(pc) is not int or not 0 <= pc < len(program.matches) or pc in seen:
            raise ValueError(f"invalid or duplicate instruction input site {site!r}")
        seen.add(pc)
        match = program.matches[pc]
        record = match.variant["record"]
        allowed = {key for cap in ("effects", "metadata") for status in record["support"][cap]
                   for key in status["needs"]}
        if not isinstance(inputs, dict) or inputs.keys() - allowed:
            raise ValueError(f"instruction {pc}: invalid inputs for {record['id']}")
        for key in ("memory_alias", "tma_object"):
            if key in inputs and not (isinstance(inputs[key], str) and inputs[key].strip()):
                raise ValueError(f"instruction {pc}: invalid {key}")
        if "memory_bytes" in inputs and (type(inputs["memory_bytes"]) is not int or inputs["memory_bytes"] <= 0):
            raise ValueError(f"instruction {pc}: invalid memory_bytes")
        if "dynamic_register_range" in inputs:
            ranges = inputs["dynamic_register_range"]
            selectors = {e["place"]["index_effect"].split(".", 1)[1] for e in record["effects"]
                         if e["place"]["kind"] == "indexed"}
            if not isinstance(ranges, dict) or set(ranges) != selectors:
                raise ValueError(f"instruction {pc}: expected base ranges for {sorted(selectors)}")
            resolve_effect_roles(record, match.slot_map, profile, db, match.variant, ranges)
        bound_metadata(record, inputs, profile)
        match.inputs = inputs.copy()

"""Build the sm120 expanded SASS variant catalog v2.

The ISA dump is the mechanical source for selection, slots and bit writes.  The
author files under assembler/targets/sm120/v2/author carry facts that cannot be
derived safely from that dump: physical effects, protocol events, CFG edges,
ELF facts and measured limitations.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assembler.sass_isa import RULES
from assembler.sass_matcher import SassMatcher
from assembler.sass_cond import ConditionEvaluator
from assembler.sass_latencies import sm120_model
from tools.import_sass_variants import controls as expand_controls

TARGET = ROOT / "assembler" / "targets" / "sm120"
ISA_PATH = TARGET / "isa.json.gz"
REVIEWED_PATH = TARGET / "reviewed.json"
SCHEDULING_PATH = TARGET / "scheduling.json"
DEPENDENCIES_PATH = ROOT / "assembler" / "latencies" / "sm120.dependencies.json"
V2 = TARGET / "v2"
AUTHOR = V2 / "author"
GENERATED = V2 / "generated"
PROFILE_FRAGMENTS = AUTHOR / "profile-fragments"

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:/-]*$")
HEX64 = (1 << 64) - 1

DESTINATIONS = {
    "Rd", "Rd2", "URd", "URd2", "Pu", "Pv", "Pd", "nPd", "UPu", "UPv",
}
GUARD_SLOTS = ("UPg", "Pg")
CONTROL_SLOTS = {
    "req", "req_bit_set", "src_rel_sb", "dst_wr_sb", "usched_info",
    "batch_t", "pm_pred", "wr", "rd",
}
MEMORY_ACTIONS = {
    "LDG": ("load", "global"),
    "LDGMC": ("load", "global"),
    "LDS": ("load", "shared"),
    "LDSM": ("load", "shared"),
    "LD": ("load", "local"),
    "LDL": ("load", "local"),
    "LDC": ("load", "constant"),
    "LDCU": ("load", "constant"),
    "ULDC": ("load", "constant"),
    "STG": ("store", "global"),
    "STS": ("store", "shared"),
    "STSM": ("store", "shared"),
    "ST": ("store", "local"),
    "STL": ("store", "local"),
    "ATOM": ("rmw", "global"),
    "ATOMG": ("rmw", "global"),
    "ATOMS": ("rmw", "shared"),
    "RED": ("rmw", "global"),
    "REDG": ("rmw", "global"),
    "REDS": ("rmw", "shared"),
    "LDGSTS": ("async_copy", "global_to_shared"),
    "UTMAPF": ("prefetch", "tensor"),
    "UBLKCP": ("async_copy", "memory"),
    "UTMALDG": ("async_copy", "tensor_to_shared"),
    "UTMASTG": ("async_copy", "shared_to_tensor"),
    "CCTL": ("invalidate", "cache"),
    "CCTLT": ("invalidate", "cache"),
    "CCTLL": ("invalidate", "cache"),
    "MEMBAR": ("fence", "memory"),
    "FENCE": ("fence", "memory"),
}

TRAP_LIKE = {"BRKPT", "BPT", "KILL", "RTT"}
RETURN_LIKE = {"RET"}
CALL_LIKE = {"CALL"}
INDIRECT_LIKE = {"BRX", "BRXU", "JMX", "JMXU", "JMP"}
EXIT_LIKE = {"EXIT"}
RECONVERGENCE_ARM = {"BSSY"}
RECONVERGENCE_JOIN = {"BSYNC"}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def read_isa() -> dict:
    with gzip.open(ISA_PATH, "rt") as f:
        return json.load(f)


def stable_id(prefix: str, value: str, length: int = 16) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]
    return f"{prefix}.{digest}"


def sort_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: sort_json(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [sort_json(item) for item in value]
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(sort_json(value), indent=2, ensure_ascii=False) + "\n"
    )


def deep_merge(base: Any, patch: Any) -> Any:
    """Merge objects recursively.  Arrays are semantic values and replace."""
    if isinstance(base, dict) and isinstance(patch, dict):
        result = copy.deepcopy(base)
        for key, value in patch.items():
            result[key] = deep_merge(result.get(key), value)
        return result
    return copy.deepcopy(patch)


def merge_definition(base: dict, patch: dict, path: str) -> dict:
    """Merge profile definitions without silently resolving a conflict."""
    result = copy.deepcopy(base)
    for key, value in patch.items():
        child = f"{path}/{key}"
        if key not in result:
            result[key] = copy.deepcopy(value)
            continue
        old = result[key]
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = merge_definition(old, value, child)
        elif old != value:
            raise ValueError(f"conflicting profile definition {child}: {old!r} != {value!r}")
    return result


def load_profile_fragments() -> dict[str, Any]:
    """Load independent profile additions, rejecting cross-author conflicts."""
    components: dict[str, Any] = {}
    for path in sorted(PROFILE_FRAGMENTS.glob("*.json")):
        data = read_json(path)
        if data.get("schema_version") != 1:
            raise ValueError(f"{path}: unsupported profile-fragment schema")
        if data.get("target") != "sm120":
            raise ValueError(f"{path}: target must be sm120")
        additions = data.get("components")
        if not isinstance(additions, dict):
            raise ValueError(f"{path}: components must be an object")
        for name, value in additions.items():
            if name in {"schema_version", "target", "id", "revision"}:
                raise ValueError(f"{path}: {name!r} is not a mergeable profile component")
            if not isinstance(value, dict):
                raise ValueError(f"{path}: component {name!r} must be an object")
            components[name] = merge_definition(
                components.get(name, {}), value, f"{path}:/components/{name}"
            )
    return components


ID_ARRAY_COMPONENTS = ("effects", "memory", "events", "metadata")


def apply_named_array_operations(record: dict, spec: dict) -> dict:
    """Apply ID-addressed array operations without using positional identity."""
    result = copy.deepcopy(record)
    for operation in ("upsert", "append", "remove"):
        groups = spec.get(operation, {})
        if not isinstance(groups, dict):
            raise ValueError(f"{result['id']}: {operation} must be an object")
        for component, values in groups.items():
            if component not in ID_ARRAY_COMPONENTS:
                raise ValueError(
                    f"{result['id']}: {operation}.{component} has no ID-addressed merge contract"
                )
            existing = result.setdefault(component, [])
            if operation == "remove":
                if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
                    raise ValueError(f"{result['id']}: remove.{component} must be an ID array")
                remove = set(values)
                if len(remove) != len(values):
                    raise ValueError(f"{result['id']}: duplicate remove ID in {component}")
                result[component] = [item for item in existing if item.get("id") not in remove]
                continue
            if not isinstance(values, list):
                raise ValueError(f"{result['id']}: {operation}.{component} must be an array")
            by_id = {item.get("id"): index for index, item in enumerate(existing)}
            if None in by_id or len(by_id) != len(existing):
                raise ValueError(f"{result['id']}: {component} needs unique element IDs")
            for item in values:
                if not isinstance(item, dict) or "id" not in item:
                    raise ValueError(f"{result['id']}: {operation}.{component} element needs an id")
                item_id = item["id"]
                if operation == "append":
                    if item_id in by_id:
                        raise ValueError(f"{result['id']}: append duplicates {component}.{item_id}")
                    by_id[item_id] = len(existing)
                    existing.append(copy.deepcopy(item))
                elif item_id in by_id:
                    existing[by_id[item_id]] = copy.deepcopy(item)
                else:
                    by_id[item_id] = len(existing)
                    existing.append(copy.deepcopy(item))
    return result


def apply_author_patch(record: dict, spec: dict) -> dict:
    """Apply object fields by path and arrays only through stable element IDs."""
    special = {"patch", "upsert", "append", "remove"}
    if special & set(spec):
        unknown = set(spec) - special
        if unknown:
            raise ValueError(f"{record['id']}: patch spec has mixed keys {sorted(unknown)}")
        result = deep_merge(record, spec.get("patch", {}))
        return apply_named_array_operations(result, spec)
    return deep_merge(record, spec)


def family_sources() -> tuple[list[dict], dict[str, dict], list[dict]]:
    family_files = sorted((AUTHOR / "families").glob("*.json"))
    sources, variants, evidence = [], defaultdict(dict), []
    family_ids = set()
    for path in family_files:
        data = read_json(path)
        if data.get("schema_version") != 1:
            raise ValueError(f"{path}: unsupported author schema")
        for family in data.get("families", []):
            family_id = family.get("id")
            if not isinstance(family_id, str) or family_id in family_ids:
                raise ValueError(f"{path}: missing or duplicate family id {family_id!r}")
            family_ids.add(family_id)
            sources.append(family)
        for key, value in data.get("variants", {}).items():
            variants[key] = deep_merge(variants.get(key, {}), value)
        evidence.extend(data.get("evidence", []))
    return sources, variants, evidence


def as_expr_default(value: Any, profile: "ProfileBuilder") -> Any | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    text = str(value)
    if re.fullmatch(r"-?(?:0x[0-9A-Fa-f]+|\d+)", text):
        return int(text, 0)
    ident = stable_id("literal", text, 20)
    profile.symbol(
        ident,
        {"kind": "isa_literal", "value": text},
    )
    return {"symbol": ident}


class ProfileBuilder:
    def __init__(self, db: dict, reviewed: dict, scheduling: dict, dependencies: dict):
        self.db = db
        self.reviewed = reviewed
        self.scheduling = scheduling
        self.dependencies = dependencies
        self.model = sm120_model()
        self.profile = read_json(AUTHOR / "profile.json")
        fragments = load_profile_fragments()
        for component in (
            "types", "symbols", "syntaxPatterns", "evidence",
            "latencyOperations", "guards", "ops", "event_kinds",
            "metadata_kinds", "inputs", "files", "connectors",
        ):
            self.profile.setdefault(component, {})
            self.profile[component] = merge_definition(
                self.profile[component],
                fragments.get(component, {}),
                f"{AUTHOR / 'profile.json'}:/{component}",
            )
        unknown = set(fragments) - {
            "types", "symbols", "syntaxPatterns", "evidence",
            "latencyOperations", "guards", "ops", "event_kinds",
            "metadata_kinds", "inputs", "files", "connectors",
        }
        if unknown:
            raise ValueError(f"unsupported profile fragment components: {sorted(unknown)}")
        self.profile["connectors"] = copy.deepcopy(dependencies["connectors"])
        self.profile["connectors"].update({
            "PR_PRED": "PRED",
            "PR_UPRED": "UPRED",
        })
        self.profile["latencyGroups"] = dependencies["groups"]
        self.profile["latencyEndpoints"] = copy.deepcopy(dependencies["endpoints"])
        self.profile["latencyConditions"] = copy.deepcopy(dependencies["conditions"])
        self.profile["latencyRangeProperties"] = copy.deepcopy(dependencies["range_properties"])
        self.profile["latencyDefaults"] = copy.deepcopy(dependencies["defaults"])
        self.profile["latencyTables"] = copy.deepcopy(dependencies["tables"])
        self.profile["schedule"] = {
            key: copy.deepcopy(scheduling[key])
            for key in (
                "scoreboard_count", "claim_capacity", "ordinary_wait_gap",
                "operand_wait_gap", "stall_max", "control_layout",
                "supported", "instruction_types", "mio_issue_overrides", "protocols",
                "implicit_issue_edges", "resource_gaps", "no_claim", "execution_boundaries",
                "scoreboard_effects", "async_groups",
            )
            if key in scheduling
        }
        self._base_symbols()
        self._base_types()
        self.profile["condition_environment"] = {
            key: db[key] for key in ("parameters", "constants", "tables")
        }
        self.profile["condition_environment"]["enums"] = {
            key: values for key, values in db["enums"].items()
            if key not in self.profile["types"] or "enum" not in self.profile["types"][key]
        }
        self.profile["warp_wide_defaults"] = read_json(TARGET.parent / "cubin_metadata.json")["warp_wide"]
        self.profile["selection_order"] = [v["class"] for v in db["variants"]]
        self.binding_primitives = SassMatcher(dict(db, variants=[], meta={}))

    def _base_symbols(self) -> None:
        constants = {
            "pred.zero": {"kind": "constant", "type": "PRED", "value": 7},
            "upred.zero": {"kind": "constant", "type": "UPRED", "value": 7},
            "reg.zero.GPR": {"kind": "constant", "type": "GPR", "value": 255},
            "reg.zero.UGPR": {"kind": "constant", "type": "UGPR", "value": 255},
            "scoreboard.none": {"kind": "constant", "type": "SCOREBOARD", "value": 7},
            "scoreboard.all": {"kind": "constant", "type": "SCOREBOARD_MASK", "value": 63},
            "space.global": {"kind": "memory_space", "value": "global"},
            "space.shared": {"kind": "memory_space", "value": "shared"},
            "space.local": {"kind": "memory_space", "value": "local"},
            "space.constant": {"kind": "memory_space", "value": "constant"},
            "space.cache": {"kind": "memory_space", "value": "cache"},
            "space.memory": {"kind": "memory_space", "value": "memory"},
            "space.tensor": {"kind": "memory_space", "value": "tensor"},
            "memory.order.weak": {"kind": "memory_order", "value": "weak"},
            "memory.scope.invoke": {"kind": "memory_scope", "value": "invoke"},
            "memory.global_load": {"kind": "memory_identity", "value": "global_load"},
            "memory.global_store": {"kind": "memory_identity", "value": "global_store"},
            "memory.global_atomic": {"kind": "memory_identity", "value": "global_atomic"},
            "memory.shared_load": {"kind": "memory_identity", "value": "shared_load"},
            "memory.shared_store": {"kind": "memory_identity", "value": "shared_store"},
            "memory.shared_atomic": {"kind": "memory_identity", "value": "shared_atomic"},
            "memory.local_load": {"kind": "memory_identity", "value": "local_load"},
            "memory.local_store": {"kind": "memory_identity", "value": "local_store"},
            "memory.constant_load": {"kind": "memory_identity", "value": "constant_load"},
            "memory.async_copy": {"kind": "memory_identity", "value": "async_copy"},
            "memory.cache_invalidate": {"kind": "memory_identity", "value": "cache_invalidate"},
            "memory.fence": {"kind": "memory_identity", "value": "fence"},
            "input.warp_wide_site": {"kind": "input", "name": "warp_wide_site"},
            "input.pc": {"kind": "input", "name": "pc"},
            "input.issue_spacing": {"kind": "input", "name": "issue_spacing"},
            "input.memory_bytes": {"kind": "input", "name": "memory_bytes"},
            "input.encoding": {"kind": "input", "name": "encoding_operand"},
        }
        for key, value in constants.items():
            self.symbol(key, value)

    def _base_types(self) -> None:
        type_names = {slot["type"] for variant in self.db["variants"] for slot in variant["format"]["slots"]}
        reverse = {}
        for category, names in self.profile["type_classes"].items():
            for name in names:
                reverse[name] = category
        for name in sorted(type_names):
            category = reverse.get(name)
            if category is None:
                if name.startswith("Uniform"):
                    category = "UGPR"
                elif "Predicate" in name:
                    category = "UPRED" if name.startswith("Uniform") else "PRED"
                elif name in self.db["enums"]:
                    category = "ATTRIBUTE"
                else:
                    category = "ATTRIBUTE"
            entry = {"kind": category}
            if name in self.db["enums"]:
                entry["enum"] = copy.deepcopy(self.db["enums"][name])
            self.profile["types"].setdefault(name, entry)

    def symbol(self, ident: str, definition: dict) -> None:
        old = self.profile["symbols"].get(ident)
        value = sort_json(definition)
        if old is not None and old != value:
            raise ValueError(f"conflicting profile symbol {ident}: {old!r} != {value!r}")
        self.profile["symbols"][ident] = value

    def evidence(self, ident: str, definition: dict) -> None:
        if not ID_RE.fullmatch(ident):
            raise ValueError(f"invalid evidence id {ident!r}")
        old = self.profile["evidence"].get(ident)
        value = sort_json(definition)
        if old is not None and old != value:
            raise ValueError(f"conflicting evidence {ident}: {old!r} != {value!r}")
        self.profile["evidence"][ident] = value

    def type_definition(self, type_name: str) -> dict:
        return self.profile["types"][type_name]

    def register_pattern(self, parts: list[dict]) -> str:
        signature = [
            (
                part["name"],
                part["type"],
                bool(part.get("modifier")),
                part.get("default") is None,
            )
            for part in parts
        ]
        ident = stable_id("operand", json.dumps(signature, separators=(",", ":")))
        definition = {
            "parts": [
                {
                    "binder": part["name"],
                    "type": part["type"],
                    "modifier": bool(part.get("modifier")),
                    "required": part.get("default") is None,
                }
                for part in parts
            ]
        }
        old = self.profile["syntaxPatterns"].get(ident)
        value = sort_json(definition)
        if old is not None and old != value:
            raise ValueError(f"conflicting syntax pattern {ident}")
        self.profile["syntaxPatterns"][ident] = value
        return ident

    def width_symbol(self, variant: dict, key: str) -> str:
        ident = "width." + variant["class"] + "." + key
        self.symbol(
            ident,
            {
                "kind": "isa_width",
                "class": variant["class"],
                "predicate": key,
                "expression": variant["predicates"][key],
            },
        )
        return ident

    def memory_bytes_symbol(self, variant: dict, key: str) -> str:
        ident = "memory.bytes." + variant["class"] + "." + key
        self.symbol(
            ident,
            {
                "kind": "isa_memory_bytes",
                "class": variant["class"],
                "predicate": key,
                "expression": variant["predicates"][key],
            },
        )
        return ident

    def memory_size_symbol(self, variant: dict, slot_name: str) -> str:
        slot = next(slot for slot in variant["format"]["slots"] if slot["name"] == slot_name)
        mapping = {}
        units = {
            "U8": 1, "S8": 1, "_8": 1, "8": 1,
            "U16": 2, "S16": 2, "_16": 2, "16": 2,
            "U32": 4, "S32": 4, "_32": 4, "32": 4,
            "U64": 8, "S64": 8, "_64": 8, "64": 8,
            "_128": 16, "128": 16,
        }
        for name, value in self.db.get("enums", {}).get(slot["type"], {}).items():
            if value is None:
                continue
            if "INVALID" in name.upper():
                continue
            if name in units:
                mapping[str(value)] = units[name]
        if not mapping and slot["type"] == "ONLY256":
            mapping["*"] = 32
        ident = f"memory.size.{variant['class']}.{slot_name}"
        self.symbol(
            ident,
            {
                "kind": "isa_memory_size_map",
                "class": variant["class"],
                "slot": slot_name,
                "type": slot["type"],
                "bytes_by_value": mapping,
            },
        )
        return ident

    def condition_symbol(self, predicate: str) -> str:
        ident = stable_id("condition", predicate, 24)
        self.symbol(ident, {"kind": "isa_condition", "expression": predicate})
        return ident

    def literal_symbol(self, text: str, kind: str = "isa_literal") -> str:
        ident = stable_id("literal", f"{kind}:{text}", 20)
        self.symbol(ident, {"kind": kind, "value": text})
        return ident

    def latency_operation(self, mnemonic: str) -> str:
        ident = "latency." + mnemonic
        if ident not in self.profile["latencyOperations"]:
            role_endpoints = {
                role: sorted(self.model.selectors(
                    mnemonic,
                    role,
                    frozenset(self.profile["latencyConditions"]),
                ))
                for role in self.profile["connectors"]
            }
            role_endpoints = {
                role: endpoints for role, endpoints in role_endpoints.items() if endpoints
            }
            self.profile["latencyOperations"][ident] = {
                "mnemonic": mnemonic,
                "source": "assembler/latencies/sm120.dependencies.json",
                "role_endpoints": role_endpoints,
                "conditions": sorted(self.profile["latencyConditions"]),
            }
        return ident


def physical_file(type_name: str, profile: ProfileBuilder) -> str | None:
    definition = profile.type_definition(type_name)
    if definition["kind"] in {"GPR", "UGPR", "PRED", "UPRED"}:
        return definition["kind"]
    if type_name in {"SpecialRegister", "CBU_STATE", "CBU_STATE_NONBAR", "ATEXIT_PCONLY"}:
        return "SPECIAL"
    return None


def zero_symbol(file_name: str, profile: ProfileBuilder) -> str:
    if file_name == "GPR":
        return "reg.zero.GPR"
    if file_name == "UGPR":
        return "reg.zero.UGPR"
    if file_name == "PRED":
        return "pred.zero"
    if file_name == "UPRED":
        return "upred.zero"
    raise ValueError(f"no zero symbol for {file_name}")


def nonzero_expr(role: str, file_name: str, profile: ProfileBuilder) -> dict:
    return {
        "op": "ne",
        "args": [{"slot": role}, {"symbol": zero_symbol(file_name, profile)}],
    }


def literal_width(expression: str) -> int | None:
    text = str(expression).strip()
    if re.fullmatch(r"0x[0-9A-Fa-f]+|\d+", text):
        return int(text, 0)
    return None


def width_for_role(
    variant: dict,
    role: str,
    file_name: str,
    profile: ProfileBuilder,
) -> tuple[Any, str | None]:
    predicates = variant.get("predicates", {})
    keys = [f"ILABEL_{role}_SIZE"]
    if file_name in {"GPR", "UGPR"} and role in {"Rd", "URd", "Rd2", "URd2"}:
        keys.append("IDEST2_SIZE" if role.endswith("2") else "IDEST_SIZE")
    if file_name in {"GPR", "UGPR"} and role in {"Ra", "Rb", "Rc", "Re", "Rh", "URa", "URb", "URc", "URe", "URh", "URi"}:
        keys.append(f"ISRC_{role[-1].upper()}_SIZE")
    for endpoint_id in sorted(profile.model.selectors(variant["mnemonic"], role, frozenset())):
        range_name = profile.model.config["endpoints"][endpoint_id]["roles"].get(role)
        if range_name:
            keys.append(profile.model.config["range_properties"][range_name])
    seen = []
    for key in keys:
        if key in seen:
            continue
        seen.append(key)
        if key in predicates:
            bits = literal_width(predicates[key])
            if bits is not None:
                unit = 32 if file_name in {"GPR", "UGPR"} else 1
                return max(1, (bits + unit - 1) // unit), key
            return {
                "op": "width.words",
                "args": [{"symbol": profile.width_symbol(variant, key)}],
            }, key
    return 1, None


def encoding_expr(field: dict, variant: dict, profile: ProfileBuilder) -> Any:
    operation = field.get("operation")
    if not operation:
        return {"op": "input.value", "args": [{"symbol": "input.encoding"}]}
    kind, *args = operation
    if kind == "literal":
        return int(args[0])
    if kind == "slot":
        if "slot." + args[0] not in profile.profile["symbols"]:
            profile.symbol(
                "slot." + args[0],
                {"kind": "slot_ref", "name": args[0]},
            )
        return {
            "op": "field.slot",
            "args": [{"symbol": "slot." + args[0]}, int(args[1])],
        }
    if kind == "default_slot":
        if "slot." + args[0] not in profile.profile["symbols"]:
            profile.symbol(
                "slot." + args[0],
                {"kind": "derived_slot", "name": args[0]},
            )
        slot = next((s for s in variant["format"]["slots"] if s["name"] == args[0]), None)
        default = as_expr_default(slot.get("default") if slot else 0, profile)
        if default is None:
            default = 0
        return {
            "op": "field.default",
            "args": [{"symbol": "slot." + args[0]}, default],
        }
    if kind == "scaled_product":
        return {
            "op": "field.scaled_product",
            "args": [{"symbol": "slot." + args[0]}, int(args[1]), int(args[2])],
        }
    if kind == "scaled_slot":
        return {
            "op": "field.scaled_slot",
            "args": [{"symbol": "slot." + args[0]}, int(args[1]), int(args[2])],
        }
    if kind == "table":
        table, *inputs = args
        values = []
        slot_names = {slot["name"] for slot in variant["format"]["slots"]}
        for item in inputs:
            if "@" in item:
                slot, attr = item.split("@", 1)
                values.append({
                    "op": "field.attribute",
                    "args": [{"slot": slot}, {"symbol": "attribute." + attr}],
                })
                profile.symbol("attribute." + attr, {"kind": "slot_attribute", "name": attr})
            elif item in slot_names:
                values.append({"slot": item})
            else:
                values.append({"symbol": profile.literal_symbol(item)})
        return {
            "op": "field.table",
            "args": [{"symbol": "table." + table}, *values],
        }
    if kind == "VarLatOperandEnc":
        return {"op": "field.varlat", "args": [{"symbol": "slot." + args[0]}]}
    if kind == "IDENTICAL":
        return {
            "op": "field.identical",
            "args": [{"symbol": "slot." + name} for name in args],
        }
    if kind == "float":
        return {
            "op": "field.float",
            "args": [
                {"symbol": "slot." + args[0]},
                {"symbol": profile.literal_symbol(args[1], "float_conversion")},
            ],
        }
    ident = profile.literal_symbol(repr(operation), "encoding_operation")
    return {"op": "input.value", "args": [{"symbol": ident}]}


def make_slots(variant: dict, profile: ProfileBuilder) -> dict:
    result = {}
    for slot in variant["format"]["slots"]:
        entry = {"type": slot["type"]}
        spellings = RULES["slot_spellings"].get(variant["class"], {})
        if slot["name"] in spellings:
            entry["accept"] = spellings[slot["name"]]
        profile.symbol(
            "slot." + slot["name"],
            {"kind": "slot_ref", "name": slot["name"]},
        )
        if slot["name"] in GUARD_SLOTS:
            profile.profile["guards"].setdefault(
                slot["name"],
                f"Instruction guard slot {slot['name']}; a false lane predicate suppresses the guarded operation.",
            )
        default = as_expr_default(slot.get("default"), profile)
        if default is not None:
            entry["default"] = default
        result[slot["name"]] = entry
    return result


def make_syntax(variant: dict, profile: ProfileBuilder) -> dict:
    slots = variant["format"]["slots"]
    guard = next((name for name in GUARD_SLOTS if any(s["name"] == name for s in slots)), None)
    operands = []
    for group in variant.get("operand_groups", []):
        parts = [slots[index] for index in group]
        pattern = profile.register_pattern(parts)
        operands.append({
            "pattern": pattern,
            "bind": {part["name"]: part["name"] for part in parts},
        })
    defaults = {}
    profile.binding_primitives._fill_encoding_defaults(variant, defaults)
    encoded_names = {name for f in variant["encoding"] for name in
                     re.findall(r"\b[A-Za-z_][A-Za-z0-9_.]*\b", f.get("rhs", ""))}
    return {
        "alternate": variant["is_alternate"],
        "binding_defaults": defaults,
        "encoded_modifiers": [s["name"] for s in slots if s["modifier"] and s["name"] in encoded_names],
        "operand_widths": {k: v for k, v in variant["predicates"].items() if "SIZE" in k},
        "guard": guard,
        "modifiers": [slot["name"] for slot in slots if slot.get("modifier")],
        "operands": operands,
        "selection": profile.profile["syntax"]["selection"],
    }


def make_encoding(variant: dict, profile: ProfileBuilder) -> tuple[dict, bool]:
    fields = []
    unresolved = False
    for index, field in enumerate(variant.get("encoding", [])):
        if not field["targets"]:
            continue
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", field["name"])
        value = encoding_expr(field, variant, profile)
        operation = field.get("operation") or []
        if operation and operation[0] == "unresolved":
            unresolved = True
        fields.append({
            "id": f"f{index:03d}.{name}",
            "to": copy.deepcopy(field["targets"]),
            "value": value,
        })
        if operation and operation[0] == "table":
            profile.symbol(
                "table." + operation[1],
                {
                    "kind": "isa_table",
                    "name": operation[1],
                    "rows": profile.db["tables"][operation[1]]["rows"],
                },
            )
    checks = []
    for index, condition in enumerate(variant.get("conditions", [])):
        checks.append({
            "id": f"c{index:03d}",
            "error": condition["error"],
            "message": condition.get("message", ""),
            "when": True,
            "require": {
                "op": "isa.condition",
                "args": [{"symbol": profile.condition_symbol(condition["predicate"])}],
            },
        })
    encoding = {"fields": fields, "checks": checks}
    placeholders = [f["name"] for f in variant["encoding"] if not f["targets"]]
    if placeholders:
        encoding["zero_width_slots"] = placeholders
    return encoding, unresolved


def make_controls(
    variant: dict,
    profile: ProfileBuilder,
) -> tuple[dict, str, bool]:
    fields = {field["name"]: field for field in variant.get("encoding", [])}
    claims = {}
    programmable = False
    for name in ("src_rel_sb", "dst_wr_sb"):
        field = fields.get(name)
        if field is None:
            claims[name] = {"fixed": {"symbol": "scoreboard.none"}}
        elif "VarLat" in field.get("rhs", ""):
            event_id = "claim_source" if name == "src_rel_sb" else "claim_write"
            claims[name] = {"domain": "sm120.scoreboard", "event": event_id}
            programmable = True
        else:
            rhs = field.get("rhs", "7").strip().lstrip("*")
            try:
                claims[name] = {"fixed": int(rhs, 0)}
            except ValueError:
                claims[name] = {"fixed": {"symbol": "scoreboard.none"}}
    domain = []
    complete = True
    try:
        opex = fields["opex"]
        expanded = expand_controls(profile.db, variant, opex)
        for case in expanded["cases"]:
            reuse = case["reuse"]
            if isinstance(reuse, str):
                reuse = [reuse]
            domain.append({
                "when": True,
                "mode": case["mode"],
                "stall": [copy.deepcopy(case["stall_range"])],
                "batch": [int(case["batch"])],
                "reuse": [sorted(reuse)],
            })
    except Exception:
        complete = False
    return {
        "claims": claims,
        "req_domain": profile.profile["controls"]["req_domain"],
        "domain": domain,
        "checks": [],
        "codec": profile.profile["controls"]["codec"],
    }, ("known" if complete else "unknown"), programmable


def field_effect_id(access: str, role: str) -> str:
    return f"{access}.{role}"


def make_effects(
    variant: dict,
    profile: ProfileBuilder,
) -> tuple[list[dict], dict[str, str], list[str]]:
    slots = {slot["name"]: slot for slot in variant["format"]["slots"]}
    guard = next((name for name in GUARD_SLOTS if name in slots), None)
    effects = []
    by_role = {}
    unknown = []
    has_pixel_mask = "PixMaskU04" in slots
    for role, slot in slots.items():
        if role in CONTROL_SLOTS:
            continue
        file_name = physical_file(slot["type"], profile)
        if slot["type"] == "RF":
            unknown.append("dynamic_register_range")
            continue
        if file_name is None:
            continue
        selector = "index" + role in slots
        access = "write" if role in DESTINATIONS and not selector else "read"
        if role == "Pnz" and variant["mnemonic"] != "LDGSTS":
            access = "read_write"
        if file_name == "SPECIAL":
            effect_id = field_effect_id(access, role)
            effects.append({
                "id": effect_id,
                "when": True,
                "guard": "instruction_guard" if role != guard and guard is not None else "unconditional",
                "access": access,
                "place": {
                    "kind": "members",
                    "file": "SPECIAL",
                    "mask": {"op": "bit.mask", "args": [1, {"slot": role}]},
                },
                "coverage": "full",
                "connectors": [],
            })
            by_role[role] = effect_id
            continue
        count, _ = width_for_role(variant, role, file_name, profile)
        if selector:
            count = 1
        guarded = guard is not None and role != guard
        coverage = "partial" if (
            role == "Pnz"
            or ("write" in access and (guarded or has_pixel_mask))
        ) else "full"
        effect_id = field_effect_id(access, role)
        connectors = [role] if role in profile.dependencies["connectors"] else []
        effects.append({
            "id": effect_id,
            "when": nonzero_expr(role, file_name, profile),
            "guard": "instruction_guard" if guarded else "unconditional",
            "access": access,
            "place": {
                "kind": "range",
                "file": file_name,
                "base": {"slot": role},
                "count": count,
            },
            "coverage": coverage,
            "connectors": connectors,
        })
        by_role[role] = effect_id
        if selector:
            operand = "R" + role[-1]
            direction = "write" if operand == "Rd" else "read"
            size_key = "IDEST_INDEX_RF_SIZE" if operand == "Rd" else f"ISRC_{operand[-1].upper()}_INDEX_RF_SIZE"
            effects.append({
                "id": f"{direction}.index{role}", "when": True,
                "guard": "instruction_guard", "access": direction,
                "coverage": "partial" if direction == "write" else "full",
                "connectors": [operand],
                "place": {"kind": "indexed", "file": "GPR", "index_effect": effect_id,
                          "count": {"op": "width.words", "args": [{"symbol": profile.width_symbol(variant, size_key)}]}},
            })

    mnemonic = variant["mnemonic"]
    if mnemonic in {"P2R", "R2P", "UP2UR", "UR2UP"}:
        file_name = "UPRED" if mnemonic in {"UP2UR", "UR2UP"} else "PRED"
        role = "UPR_UPRED" if file_name == "UPRED" else "PR_PRED"
        mask_slot = "Sb" if "Sb" in slots else None
        mask_expr = {"slot": mask_slot} if mask_slot else 127
        selected = {"kind": "members", "file": file_name,
                    "mask": {"op": "bit.and", "args": [mask_expr, 127]}}
        read_place = {"kind": "range", "file": file_name, "base": 0, "count": 7}
        if mnemonic == "P2R" and mask_slot:
            read_place = selected
        effects.append({
            "id": "implicit.predicate_old",
            "when": True,
            "guard": "instruction_guard",
            "access": "read",
            "place": read_place,
            "coverage": "full",
            "connectors": [role],
        })
        if mnemonic in {"R2P", "UR2UP"}:
            effects.append({
                "id": "implicit.predicate_write",
                "when": True,
                "guard": "instruction_guard",
                "access": "write",
                "place": selected,
                "coverage": "partial",
                "connectors": [role],
            })

    if mnemonic in profile.model.groups.get("BRU_OPS", set()):
        effects.append({
            "id": "implicit.control",
            "when": True,
            "guard": "issue_group",
            "access": "write",
            "place": {"kind": "range", "file": "CONTROL", "base": 0, "count": 1},
            "coverage": "partial" if guard is not None else "full",
            "connectors": ["Ctl"],
        })
    if mnemonic in profile.model.groups.get("CGABAR_READERS", set()):
        effects.append({
            "id": "implicit.cgabarrier_read",
            "when": True,
            "guard": "issue_group",
            "access": "read",
            "place": {"kind": "range", "file": "CGABARRIER", "base": 0, "count": 1},
            "coverage": "full",
            "connectors": ["CgaBar"],
        })
    if mnemonic in profile.model.groups.get("CGABAR_WRITERS", set()):
        effects.append({
            "id": "implicit.cgabarrier_write",
            "when": True,
            "guard": "issue_group",
            "access": "write",
            "place": {"kind": "range", "file": "CGABARRIER", "base": 0, "count": 1},
            "coverage": "partial" if guard is not None else "full",
            "connectors": ["CgaBar"],
        })
    if mnemonic == "RPCMOV":
        names = set(slots)
        reads = "Rd" in names
        if "RpcN" in slots:
            half_places = [{"slot": "RpcN"}]
        else:
            half_places = [0, 1]
        for index, half in enumerate(half_places):
            effects.append({
                "id": (
                    f"implicit.rpc_{'read' if reads else 'write'}.bound"
                    if "RpcN" in slots
                    else f"implicit.rpc_{'read' if reads else 'write'}.{half}"
                ),
                "when": True,
                "guard": "issue_group",
                "access": "read" if reads else "write",
                "place": {"kind": "range", "file": "RPC", "base": half, "count": 1},
                "coverage": "full" if reads or guard is None else "partial",
                "connectors": ["Rpc"],
            })
    if mnemonic in {"CALL", "RET"}:
        # The timing table lists both transfers as writers for a subsequent RPCMOV.
        for half in (0, 1):
            effects.append({
                "id": f"implicit.rpc_write.{half}",
                "when": True,
                "guard": "issue_group",
                "access": "write",
                "place": {"kind": "range", "file": "RPC", "base": half, "count": 1},
                "coverage": "full" if guard is None else "partial",
                "connectors": ["Rpc"],
            })
    return effects, by_role, sorted(set(unknown))


def memory_identity(action: str, space: str, profile: ProfileBuilder) -> str:
    if action == "async_copy":
        return "memory.async_copy"
    if action == "invalidate":
        return "memory.cache_invalidate"
    if action == "fence":
        return "memory.fence"
    suffix = "atomic" if action == "rmw" else action
    ident = f"memory.{space}_{suffix}"
    profile.symbol(ident, {"kind": "memory_identity", "value": f"{space}_{suffix}"})
    return ident


def make_memory(
    variant: dict,
    effects: list[dict],
    profile: ProfileBuilder,
) -> tuple[list[dict], str]:
    mnemonic = variant["mnemonic"]
    rule = MEMORY_ACTIONS.get(mnemonic)
    if rule is None:
        return [], "known"
    action, space = rule
    address_roles = []
    for effect in effects:
        role = effect["id"].split(".", 1)[1]
        if effect["access"] not in {"read", "read_write"}:
            continue
        is_address = role in {
            "Ra", "URa", "Ra_URb", "Ra_URc", "Ra_URd", "Rb_URc",
        }
        if mnemonic.startswith(("UTMA", "UBLK")) and role in {"URb", "URc"}:
            is_address = True
        if is_address:
            address_roles.append(effect["id"])
    address_roles = sorted(set(address_roles))
    raw_slots = {slot["name"]: slot for slot in variant["format"]["slots"]}
    predicates = variant.get("predicates", {})
    size_slot = next((name for name in ("sz", "size") if name in raw_slots), None)
    size_key = next((
        key for key in ("IDEST_SIZE", "ISRC_B_SIZE", "ISRC_A_SIZE")
        if key in predicates
    ), None)
    state = "known"
    if mnemonic in {"UTMALDG", "UTMASTG", "UTMAPF", "UBLKCP"}:
        byte_expr = {"op": "input.value", "args": [{"symbol": "input.memory_bytes"}]}
        state = "requires_input"
    elif action in {"invalidate", "fence"}:
        byte_expr: Any = 0
    elif size_slot is not None and (
        raw_slots[size_slot]["type"] in profile.db.get("enums", {})
        or raw_slots[size_slot]["type"] == "ONLY256"
    ):
        byte_expr = {
            "op": "memory.size",
            "args": [
                {"slot": size_slot},
                {"symbol": profile.memory_size_symbol(variant, size_slot)},
            ],
        }
    elif size_key:
        bits = literal_width(predicates[size_key])
        if bits is not None:
            byte_expr = max(1, (bits + 7) // 8)
        else:
            byte_expr = {
                "op": "memory.bytes",
                "args": [{"symbol": profile.memory_bytes_symbol(variant, size_key)}],
            }
    else:
        byte_expr = {"op": "input.value", "args": [{"symbol": "input.memory_bytes"}]}
        state = "requires_input"
    if "sem" in raw_slots:
        order = {"slot": "sem"}
    elif "order" in raw_slots:
        order = {"slot": "order"}
    else:
        order = {"symbol": "memory.order.weak"}
    scope = {"slot": "sco"} if "sco" in raw_slots else {"symbol": "memory.scope.invoke"}
    if space not in {"global", "shared", "local", "constant"}:
        profile.symbol("space." + space, {"kind": "memory_space", "value": space})
        space_expr = {"symbol": "space." + space}
    else:
        space_expr = {"symbol": "space." + space}
    if mnemonic == "UBLKCP":
        profile.symbol("space.shared_to_global", {"kind": "memory_space", "value": "shared_to_global"})
        profile.symbol("space.global_to_shared", {"kind": "memory_space", "value": "global_to_shared"})
        space_expr = {"op": "select", "args": [{"slot": "dst"}, {"symbol": "space.global_to_shared"},
                                                 {"symbol": "space.shared_to_global"}]}
    return [{
        "id": "access",
        "when": True,
        "guard": "active_lanes",
        "space": space_expr,
        "action": action,
        "address": address_roles,
        "bytes": byte_expr,
        "order": order,
        "scope": scope,
    }], state


def make_events(
    variant: dict,
    effects: list[dict],
    memory: list[dict],
    controls: dict,
    profile: ProfileBuilder,
) -> list[dict]:
    events = []
    mnemonic = variant["mnemonic"]
    slot_names = {slot["name"] for slot in variant["format"]["slots"]}
    req_slots = {"req", "req_bit_set"} & {slot["name"] for slot in variant["format"]["slots"]}
    if req_slots:
        events.append({
            "id": "req",
            "kind": "scoreboard.ordinary_wait",
            "when": True,
            "guard": "issue_group",
            "effects": [],
            "args": {"mask": {"slot": "req_bit_set"}},
        })
    readable = [effect["id"] for effect in effects if "read" in effect["access"]]
    writable = [effect["id"] for effect in effects if "write" in effect["access"]]
    if mnemonic not in {"DEPBAR"}:
        if isinstance(controls["claims"]["dst_wr_sb"], dict) and "domain" in controls["claims"]["dst_wr_sb"]:
            events.append({
                "id": "claim_write",
                "kind": "scoreboard.write_claim",
                "when": {"op": "ne", "args": [{"slot": "dst_wr_sb"}, {"symbol": "scoreboard.none"}]},
                "guard": "issue_group",
                "effects": writable,
                "args": {"board": {"slot": "dst_wr_sb"}},
            })
        if isinstance(controls["claims"]["src_rel_sb"], dict) and "domain" in controls["claims"]["src_rel_sb"]:
            events.append({
                "id": "claim_source",
                "kind": "scoreboard.source_release",
                "when": {"op": "ne", "args": [{"slot": "src_rel_sb"}, {"symbol": "scoreboard.none"}]},
                "guard": "issue_group",
                "effects": readable,
                "args": {"board": {"slot": "src_rel_sb"}},
            })
    for item in memory:
        action = item["action"]
        space_expr = item["space"]
        if "symbol" in space_expr:
            space_value = str(profile.profile["symbols"][space_expr["symbol"]].get("value", ""))
        else:
            space_value = ""
        kind = {
            "load": "memory.load_complete",
            "store": "memory.store_complete",
            "rmw": "memory.atomic_complete",
            "async_copy": "memory.async_issue",
            "invalidate": "cache.invalidate",
        }.get(action)
        if kind:
            event_args = (
                {"space": item["space"]}
                if action == "invalidate"
                else {"memory": {"symbol": memory_identity(action, space_value, profile)}}
            )
            events.append({
                "id": "memory." + action,
                "kind": kind,
                "when": True,
                "guard": item["guard"],
                "effects": [eid for eid in writable if eid.startswith("write.")],
                "args": event_args,
            })
    if mnemonic == "RPCMOV":
        half_mask = (
            {"op": "bit.mask", "args": [1, {"slot": "RpcN"}]}
            if "RpcN" in slot_names
            else 3
        )
        events.append({
            "id": "rpc",
            "kind": "rpc.read" if any(e["id"].startswith("implicit.rpc_read") for e in effects) else "rpc.write",
            "when": True,
            "guard": "issue_group",
            "effects": [e["id"] for e in effects if e["id"].startswith("implicit.rpc_")],
            "args": {"halves": half_mask},
        })
    elif mnemonic in {"CALL", "RET"}:
        events.append({
            "id": "rpc",
            "kind": "rpc.write",
            "when": True,
            "guard": "issue_group",
            "effects": [effect["id"] for effect in effects if effect["id"].startswith("implicit.rpc_write")],
            "args": {"halves": 3},
        })
    if mnemonic in {"HMMA", "QMMA", "MXQMMA", "OMMA"}:
        destinations = [
            effect["id"] for effect in effects
            if "write" in effect["access"]
            and effect["place"]["file"] in {"GPR", "UGPR"}
        ]
        events.append({
            "id": "tensor_result",
            "kind": "tensor.unscoreboarded_result",
            "when": True,
            "guard": "active_lanes",
            "effects": destinations,
            "args": {"min_nops": 16},
        })
    if mnemonic == "BSSY":
        events.append({
            "id": "arm",
            "kind": "reconvergence.arm",
            "when": True,
            "guard": "active_lanes",
            "effects": [],
            "args": {"barrier": {"slot": "barReg"}, "target": {"slot": "Sa"}},
        })
    elif mnemonic == "BSYNC":
        events.append({
            "id": "join",
            "kind": "reconvergence.join",
            "when": True,
            "guard": "active_lanes",
            "effects": [],
            "args": {"barrier": {"slot": "barReg"}},
        })
    elif mnemonic == "DEPBAR":
        if {"sbidx", "cnt"} <= slot_names:
            events.append({
                "id": "threshold",
                "kind": "scoreboard.threshold_wait",
                "when": True,
                "guard": "issue_group",
                "effects": [],
                "args": {"board": {"slot": "sbidx"}, "threshold": {"slot": "cnt"}},
            })
        elif "sbidx" in slot_names and "URb" in slot_names:
            events.append({
                "id": "threshold",
                "kind": "scoreboard.threshold_wait",
                "when": True,
                "guard": "issue_group",
                "effects": [],
                "args": {"board": {"slot": "sbidx"}, "threshold": {"slot": "URb"}},
            })
        if "scoreboard_list" in slot_names:
            events.append({
                "id": "drain",
                "kind": "scoreboard.list_drain",
                "when": True,
                "guard": "issue_group",
                "effects": [],
                "args": {"mask": {"slot": "scoreboard_list"}},
            })
        else:
            events.append({
                "id": "drain_all",
                "kind": "scoreboard.list_drain",
                "when": True,
                "guard": "issue_group",
                "effects": [],
                "args": {"mask": {"symbol": "scoreboard.all"}},
            })
    return events


def make_flow(variant: dict, profile: ProfileBuilder) -> tuple[list[dict], str, list[str]]:
    mnemonic = variant["mnemonic"]
    slots = {slot["name"]: slot for slot in variant["format"]["slots"]}
    next_edge = {"kind": "next", "when": True, "guard": "unconditional"}
    lane_modes = mnemonic in RULES["lane_selected_transfers"]
    predicates = [{"slot": n} for n, s in slots.items() if s["type"] in ("Predicate", "UniformPredicate")]
    skip = True if lane_modes and "URb" in slots else {"op": "flow.may_skip", "args": [lane_modes, *predicates]}
    conditional_next = {"kind": "next", "when": skip, "guard": "guard_false"}
    needs = []
    if mnemonic == "BRA":
        target = "sImm" if "sImm" in slots else next(iter({"Sa", "Sb"} & set(slots)), None)
        flow = []
        if target:
            flow.append({
                "kind": "branch", "when": True, "guard": "instruction_guard",
                "target": {"kind": "relative", "base": "next_pc", "bytes": {"slot": target}},
            })
        else:
            needs.append("indirect_targets")
        flow.append(conditional_next)
        return flow, ("requires_input" if needs else "known"), needs
    if mnemonic == "JMP" and "Sa" in slots:
        relative = "rel" in slots
        flow = [{
            "kind": "branch",
            "when": True,
            "guard": "instruction_guard",
            "target": (
                {"kind": "relative", "base": "next_pc", "bytes": {"slot": "Sa"}}
                if relative
                else {"kind": "absolute", "bytes": {"slot": "Sa"}}
            ),
        }]
        flow.append(conditional_next)
        return flow, "known", []
    if mnemonic == "CALL" and "Sa" in slots and not ({"Ra", "URa"} & set(slots)):
        relative = "rel" in slots
        flow = [{
            "kind": "call",
            "when": True,
            "guard": "instruction_guard",
            "target": (
                {"kind": "relative", "base": "next_pc", "bytes": {"slot": "Sa"}}
                if relative
                else {"kind": "absolute", "bytes": {"slot": "Sa"}}
            ),
        }, {
            "kind": "next",
            "when": True,
            "guard": "surviving_lanes",
        }]
        return flow, "known", []
    if mnemonic in INDIRECT_LIKE:
        operands = sorted(set(slots) & {"sImm", "sImm58", "Sa", "Sa_offset", "Ra", "URb", "URa"})
        target = {"kind": "dynamic", "operands": operands, "resolution": "caller"}
        flow = [{"kind": "indirect", "when": True, "guard": "instruction_guard", "target": target}]
        if any(name in slots for name in GUARD_SLOTS):
            flow.append(conditional_next)
        return flow, "requires_input", ["indirect_targets"]
    if mnemonic in CALL_LIKE:
        operands = sorted(set(slots) & {"sImm", "sImm58", "Sa", "Ra", "URb", "URa"})
        target = {"kind": "dynamic", "operands": operands, "resolution": "caller"}
        return [
            {"kind": "call", "when": True, "guard": "instruction_guard", "target": target},
            {"kind": "next", "when": True, "guard": "surviving_lanes"},
        ], "requires_input", ["indirect_targets"]
    if mnemonic in RETURN_LIKE:
        return [{
            "kind": "return", "when": True, "guard": "instruction_guard",
            "target": {"kind": "dynamic", "operands": sorted(set(slots) & {"Ra", "URa", "Sa", "sImm"}),
                       "resolution": "caller"},
        }, conditional_next], "known", []
    if mnemonic in EXIT_LIKE:
        return [{"kind": "exit", "when": True, "guard": "instruction_guard"},
                conditional_next], "known", []
    if mnemonic in TRAP_LIKE:
        return [{"kind": "trap", "when": True, "guard": "instruction_guard"},
                conditional_next], "known", []
    if mnemonic in RECONVERGENCE_ARM | RECONVERGENCE_JOIN:
        return [next_edge], "known", []
    return [next_edge], "known", []


def make_metadata(variant: dict, profile: ProfileBuilder) -> list[dict]:
    rules = read_json(TARGET.parent / "cubin_metadata.json")
    mnemonic, klass = variant["mnemonic"], variant["class"]
    facts = []
    if mnemonic in rules["exit"]:
        facts.append({
            "id": "metadata.exit", "kind": "elf.exit_site", "when": True,
            "args": {"pc": {"op": "input.value", "args": [{"symbol": "input.pc"}]}},
        })
    if mnemonic in profile.profile["warp_wide_candidates"]:
        facts.append({
            "id": "metadata.warp_wide", "kind": "elf.warp_wide_site",
            "when": {"op": "input.value", "args": [{"symbol": "input.warp_wide_site"}]},
            "args": {"pc": {"op": "input.value", "args": [{"symbol": "input.pc"}]}},
        })
    if mnemonic in rules["register_reconfiguration"]:
        facts.append({
            "id": "metadata.reconfiguration", "kind": "elf.reg_reconfiguration", "when": True,
            "args": {},
        })
    if mnemonic == "BAR":
        bar_field = next(
            (field for field in variant.get("encoding", []) if field["name"] == "barname"),
            None,
        )
        if (
            bar_field
            and bar_field.get("rhs") in {"Sb", "*0"}
            and any(slot["name"] == "Sb" for slot in variant["format"]["slots"])
        ):
            facts.append({
                "id": "metadata.named_barrier",
                "kind": "elf.named_barrier_count",
                "when": True,
                "args": {
                    "count": {
                        "op": "add",
                        "args": [{"slot": "Sb"}, 1],
                    }
                },
            })
        elif bar_field is None or bar_field["rhs"] == "*0":
            facts.append({"id": "metadata.named_barrier", "kind": "elf.named_barrier_count",
                          "when": True, "args": {"count": 16 if bar_field is None else 1}})
    rule = rules["mbarriers"].get(klass)
    if rule:
        for index, (conditions, flags) in enumerate(rule["cases"]):
            when: Any = True
            for slot, value in conditions.items():
                condition = {"op": "eq", "args": [{"slot": slot}, int(value)]}
                when = condition if when is True else {"op": "and", "args": [when, condition]}
            facts.append({
                "id": f"metadata.mbarrier.{index}",
                "kind": "elf.mbarrier",
                "when": when,
                "args": {
                    "pc": {"op": "input.value", "args": [{"symbol": "input.pc"}]},
                    "address": {"slot": rule["address"]},
                    "gpr": {"slot": "Ra"} if "Ra" in {s["name"] for s in variant["format"]["slots"]} else 255,
                    "displacement": {"slot": "URa_offset" if rule["address"] == "URa" else "Ra_offset"},
                    "flags": int(flags),
                },
            })
    return facts


def support_status(state: str, needs: list[str], reason: str) -> list[dict]:
    return [{"state": state, "when": True, "needs": needs, "reason": reason}]


def make_support(
    variant: dict,
    profile: ProfileBuilder,
    unresolved_encoding: bool,
    controls_state: str,
    effect_needs: list[str],
    memory_state: str,
    flow_state: str,
    flow_needs: list[str],
    metadata: list[dict],
) -> dict:
    mnemonic = variant["mnemonic"]
    schedule_state = "known"
    schedule_reason = "Minimum issue spacing is imported from the variant's MIN_WAIT_NEEDED property using the existing max(1, value) target rule; cross-instruction gaps remain in the latency tables."
    if controls_state != "known" and any(field["name"] == "opex" for field in variant["encoding"]):
        schedule_state = "unknown"
        schedule_reason = "The variant has an opex field but its legal control tuple domain could not be fully decoded."
    effects_needs = list(effect_needs)
    if memory_state != "known" and "memory_bytes" not in effects_needs:
        effects_needs.append("memory_bytes")
    effects_state = "requires_input" if effects_needs else "known"
    effects_reason = (
        "Dynamic register-file access needs a caller-supplied checked range."
        if effects_needs else
        "Typed physical operands and known implicit resources are expanded into per-resource accesses."
    )
    if memory_state != "known":
        effects_state = "requires_input"
        effects_reason = "Memory byte width or object identity needs caller input."
    metadata_state = "known"
    metadata_needs = []
    if mnemonic in profile.profile["warp_wide_candidates"]:
        metadata_state = "requires_input"
        metadata_needs = ["warp_wide_site"]
    if variant["class"] in profile.profile["mbarrier_source"]:
        metadata_state = "requires_input"
        metadata_needs = ["mbarrier_source"]
    metadata_reason = "ELF facts are empty unless the class appears in the target metadata rules."
    return {
        "match": support_status("known", [], "Raw class selection and ordered slot bindings are imported from the sm120 ISA database."),
        "encode": support_status(
            "unknown" if unresolved_encoding else "known",
            [] if not unresolved_encoding else ["encoding_operand"],
            "Every field has an exact bit slice and executable value expression."
            if not unresolved_encoding else "At least one field retains an unsupported encoding operation.",
        ),
        "effects": support_status(effects_state, effects_needs, effects_reason),
        "flow": support_status(flow_state, flow_needs, "PC successor kinds and target sources are derived from the selected form."),
        "schedule": support_status(schedule_state, ["issue_spacing"] if schedule_state == "requires_input" else [], schedule_reason),
        "metadata": support_status(metadata_state, metadata_needs, "Exact ELF sites require a source operation annotation." if metadata_needs else metadata_reason),
    }


def apply_family_and_variant_overrides(
    variants: dict[str, dict],
    families: list[dict],
    specific: dict[str, dict],
) -> None:
    selected_by: dict[str, str] = {}
    for family in families:
        mnemonics = set(family.get("mnemonics", []))
        classes = set(family.get("classes", []))
        if not mnemonics and not classes:
            raise ValueError(f"family {family.get('id')} has no selector")
        patch = family.get("patch", {})
        for key, record in variants.items():
            if record["mnemonic"] in mnemonics or key in classes:
                previous = selected_by.get(key)
                if previous is not None and previous != family["id"]:
                    raise ValueError(
                        f"class {key} is selected by both {previous} and {family['id']}"
                    )
                selected_by[key] = family["id"]
                spec = dict(patch)
                for operation in ("upsert", "append", "remove"):
                    if operation in family:
                        spec[operation] = family[operation]
                variants[key] = apply_author_patch(record, spec)
    for key, patch in specific.items():
        if key in variants:
            variants[key] = apply_author_patch(variants[key], patch)
        else:
            raise ValueError(f"override refers to unknown class {key}")


def add_root_origins(record: dict, profile: ProfileBuilder) -> None:
    evidence_id = "isa.sm120.class." + record["id"]
    index = next(
        index for index, variant in enumerate(profile.db["variants"])
        if variant["class"] == record["id"]
    )
    profile.evidence(evidence_id, {
        "kind": "isa-class",
        "path": "assembler/targets/sm120/isa.json.gz",
        "pointer": f"/variants/{index}",
        "scope": f"Raw sm120 CLASS {record['id']}.",
    })
    origins = record.setdefault("origins", {})
    origins[""] = [evidence_id]
    origins["/encoding"] = [evidence_id]
    origins["/slots"] = [evidence_id]
    origins["/syntax"] = [evidence_id]
    origins["/effects"] = ["source.sm120.effects"]
    origins["/memory"] = ["source.sm120.effects"]
    origins["/events"] = ["source.sm120.events"]
    origins["/flow"] = ["source.sm120.cfg"]
    origins["/metadata"] = ["source.sm120.metadata"]
    origins["/controls"] = [evidence_id, "source.sm120.opex"]
    origins["/timing"] = ["source.sm120.scheduling", "source.sm120.min-wait"]


def build_catalog() -> tuple[dict, dict, dict]:
    db = read_isa()
    reviewed = read_json(REVIEWED_PATH)
    scheduling = read_json(SCHEDULING_PATH)
    dependencies = read_json(DEPENDENCIES_PATH)
    profile = ProfileBuilder(db, reviewed, scheduling, dependencies)
    for ident, definition in {
        "source.sm120.effects": {
            "kind": "implementation-oracle",
            "path": "assembler/sass_effects.py",
            "scope": "Current sm120 typed operand, partial-write, RPC and special-resource effects.",
        },
        "source.sm120.cfg": {
            "kind": "implementation-oracle",
            "path": "assembler/sass_cfg.py",
            "scope": "Current sm120 possible-successor and reconvergence model.",
        },
        "source.sm120.events": {
            "kind": "implementation-oracle",
            "path": "assembler/sass_effects.py",
            "scope": "Current sm120 implicit RPC/CGABARRIER accesses, branch-control writes, scoreboard claims and protocol event selection.",
        },
        "source.sm120.tensor": {
            "kind": "instruction-note",
            "path": "notes/sm120/instr/hmma.md",
            "scope": "sm120 HMMA/QMMA-family result readiness: tensor outputs are not scoreboarded and require the evidenced padding.",
        },
        "source.sm120.tensor.qmma": {
            "kind": "instruction-note",
            "path": "notes/sm120/instr/qmma.md",
            "scope": "sm120 QMMA result readiness and packed-precision operand/output semantics.",
        },
        "source.sm120.metadata": {
            "kind": "implementation-oracle",
            "path": "assembler/sass_metadata.py",
            "scope": "Current sm120 cubin ELF fact collection.",
        },
        "source.sm120.opex": {
            "kind": "isa-table",
            "path": "assembler/targets/sm120/isa.json.gz",
            "scope": "Exhaustive opex tuple legality and packing imported from sm120 tables.",
        },
        "source.sm120.scheduling": {
            "kind": "target-scheduling",
            "path": "assembler/latencies/sm120.dependencies.json",
            "scope": "Target connector, dependency and control-wait protocol definitions.",
        },
        "source.sm120.min-wait": {
            "kind": "isa-property",
            "path": "assembler/targets/sm120/isa.json.gz",
            "scope": "Per-variant MIN_WAIT_NEEDED imported with the existing max(1, value) issue-spacing rule.",
        },
    }.items():
        profile.evidence(ident, definition)

    families, specific, author_evidence = family_sources()
    pilot = read_json(AUTHOR / "pilot-overrides.json")
    for entry in author_evidence + pilot.get("evidence", []):
        profile.evidence(entry["id"], {key: value for key, value in entry.items() if key != "id"})

    variants = {}
    for variant in sorted(db["variants"], key=lambda item: item["class"]):
        class_id = variant["class"]
        slots = make_slots(variant, profile)
        syntax = make_syntax(variant, profile)
        encoding, unresolved_encoding = make_encoding(variant, profile)
        effects, by_role, effect_needs = make_effects(variant, profile)
        memory, memory_state = make_memory(variant, effects, profile)
        controls, controls_state, _ = make_controls(variant, profile)
        flow, flow_state, flow_needs = make_flow(variant, profile)
        events = make_events(variant, effects, memory, controls, profile)
        metadata = make_metadata(variant, profile)
        support = make_support(
            variant, profile, unresolved_encoding, controls_state,
            effect_needs, memory_state, flow_state, flow_needs, metadata,
        )
        timing_operation = profile.latency_operation(variant["mnemonic"])
        issue_min = max(1, int(variant["properties"]["MIN_WAIT_NEEDED"]))
        record = {
            "id": class_id,
            "mnemonic": variant["mnemonic"],
            "source_classes": [class_id],
            "slots": slots,
            "syntax": syntax,
            "encoding": encoding,
            "effects": effects,
            "memory": memory,
            "controls": controls,
            "timing": {
                "instruction_type": variant["properties"]["INSTRUCTION_TYPE"],
                "branch_type": variant["properties"].get("BRANCH_TYPE", ""),
                "mem_scbd_type": variant["properties"].get("MEM_SCBD_TYPE", "BARRIER_INST"),
                "operation": timing_operation,
                "issue_min": issue_min,
                "conditions": {},
            },
            "flow": flow,
            "events": events,
            "metadata": metadata,
            "support": support,
            "origins": {},
        }
        add_root_origins(record, profile)
        for event_index, event in enumerate(events):
            if event["kind"] == "tensor.unscoreboarded_result":
                record["origins"][f"/events/{event_index}"] = [
                    "source.sm120.tensor",
                    "source.sm120.tensor.qmma",
                ]
        variants[class_id] = record

    apply_family_and_variant_overrides(variants, families, specific)
    apply_family_and_variant_overrides(variants, [], pilot.get("variants", {}))

    catalog = {
        "schema_version": 2,
        "target": "sm120",
        "profile": profile.profile["id"],
        "variants": variants,
    }
    return profile.profile, catalog, db


def build_scope_report(db: dict, catalog: dict, profile: dict) -> dict:
    variants = catalog["variants"]
    classes = [variant["class"] for variant in db["variants"]]
    expected = set(classes)
    generated = set(variants)
    duplicate_classes = [key for key, count in Counter(classes).items() if count > 1]
    mnemonic_opcode = defaultdict(list)
    for variant in db["variants"]:
        mnemonic_opcode[(variant["mnemonic"], variant["opcode"])].append(variant["class"])
    alias_groups = [sorted(group) for group in mnemonic_opcode.values() if len(group) > 1]
    structural = defaultdict(list)
    selection = defaultdict(list)
    for variant in db["variants"]:
        structural_key = json.dumps(
            {
                "mnemonic": variant["mnemonic"],
                "opcode": variant["opcode"],
                "format": variant["format"],
                "operand_groups": variant.get("operand_groups", []),
                "conditions": variant.get("conditions", []),
                "properties": variant.get("properties", {}),
                "predicates": variant.get("predicates", {}),
                "encoding": variant.get("encoding", []),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        selection_key = json.dumps(
            {
                "mnemonic": variant["mnemonic"],
                "format": variant["format"],
                "operand_groups": variant.get("operand_groups", []),
                "conditions": variant.get("conditions", []),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        structural[structural_key].append(variant["class"])
        selection[selection_key].append(variant["class"])
    structural_alias_groups = [
        sorted(group) for group in structural.values() if len(group) > 1
    ]
    selection_collision_groups = [
        {
            "classes": sorted(group),
            "distinct_encodings": sum(
                1 for value in structural.values() if set(value) & set(group)
            ),
        }
        for key, group in selection.items()
        if len(group) > 1
    ]
    mnemonic_opcode_detail = []
    for (mnemonic, opcode), group in sorted(mnemonic_opcode.items()):
        if len(group) < 2:
            continue
        mnemonic_opcode_detail.append({
            "mnemonic": mnemonic,
            "opcode": opcode,
            "classes": sorted(group),
            "distinct_structural_signatures": len({
                structural_key
                for structural_key, members in structural.items()
                if set(members) & set(group)
            }),
        })
    family_coverage = []
    for path in sorted((AUTHOR / "families").glob("*.json")):
        data = read_json(path)
        families = data.get("families", [])
        mnemonics = {
            mnemonic for family in families for mnemonic in family.get("mnemonics", [])
        }
        explicit_classes = {
            class_id for family in families for class_id in family.get("classes", [])
        }
        selected_classes = {
            variant["class"]
            for variant in db["variants"]
            if variant["mnemonic"] in mnemonics or variant["class"] in explicit_classes
        }
        family_coverage.append({
            "file": path.name,
            "families": [family["id"] for family in families],
            "mnemonics": sorted(mnemonics),
            "selected_classes": len(selected_classes),
            "specific_variants": len(data.get("variants", {})),
        })
    capabilities = ("match", "encode", "effects", "flow", "schedule", "metadata")
    summaries = {}
    gaps = []
    for capability in capabilities:
        states = Counter()
        for key, record in variants.items():
            for status in record["support"][capability]:
                states[status["state"]] += 1
                if status["state"] != "known":
                    gaps.append({
                        "variant": key,
                        "mnemonic": record["mnemonic"],
                        "capability": capability,
                        "state": status["state"],
                        "needs": status["needs"],
                        "reason": status["reason"],
                    })
        summaries[capability] = dict(sorted(states.items()))
    return {
        "schema_version": 1,
        "target": "sm120",
        "baseline": "1b4c847176ae32366f186cf7d5774becf9799d3a",
        "expected_variants": len(classes),
        "expected_unique_classes": len(expected),
        "generated_variants": len(variants),
        "missing": sorted(expected - generated),
        "unexpected": sorted(generated - expected),
        "duplicate_source_classes": duplicate_classes,
        "source_alias_candidates": alias_groups,
        "source_alias_group_count": len(alias_groups),
        "source_same_mnemonic_opcode_groups": mnemonic_opcode_detail,
        "exact_structural_alias_candidates": structural_alias_groups,
        "selection_collision_candidates": selection_collision_groups,
        "author_family_coverage": family_coverage,
        "schema_limitations": profile.get("schema_limitations", []),
        "capability_states": summaries,
        "gaps": gaps,
        "mnemonics": dict(sorted(Counter(v["mnemonic"] for v in db["variants"]).items())),
    }


def generate_all() -> tuple[dict, dict, dict, dict]:
    profile, catalog, db = build_catalog()
    scope = build_scope_report(db, catalog, profile)
    write_json(GENERATED / "profile.json", profile)
    write_json(GENERATED / "catalog.json", catalog)
    write_json(GENERATED / "scope.json", scope)
    write_coverage(GENERATED / "coverage.md", scope)
    return profile, catalog, scope, db


def write_coverage(path: Path, scope: dict) -> None:
    lines = [
        "# sm120 v2 coverage",
        "",
        f"Baseline: `{scope['baseline']}`",
        "",
        f"- Expected source classes: **{scope['expected_variants']}**",
        f"- Generated variant records: **{scope['generated_variants']}**",
        f"- Missing: **{len(scope['missing'])}**",
        f"- Unexpected: **{len(scope['unexpected'])}**",
        f"- Duplicate source classes: **{len(scope['duplicate_source_classes'])}**",
        f"- Equal mnemonic+opcode alias groups retained as distinct classes: **{scope['source_alias_group_count']}**",
        f"- Exact structural alias-candidate groups retained unmerged: **{len(scope['exact_structural_alias_candidates'])}**",
        f"- Same-syntax/different-encoding selection candidates: **{len(scope['selection_collision_candidates'])}**",
        "",
        "## Capability states",
        "",
        "| Capability | known | requires_input | unknown |",
        "|---|---:|---:|---:|",
    ]
    for capability, states in scope["capability_states"].items():
        lines.append(
            f"| {capability} | {states.get('known', 0)} | "
            f"{states.get('requires_input', 0)} | {states.get('unknown', 0)} |"
        )
    lines.extend([
        "",
        "## Author-family coverage",
        "",
        "| File | Families | Selected classes | Specific variants |",
        "|---|---:|---:|---:|",
    ])
    for item in scope["author_family_coverage"]:
        lines.append(
            f"| {item['file']} | {len(item['families'])} | "
            f"{item['selected_classes']} | {item['specific_variants']} |"
        )
    lines.extend([
        "",
        "Every non-known row is itemized with variant, mnemonic, capability, needs and reason in `scope.json#/gaps`.",
        "",
        "Alias candidates are evidence leads, not merge decisions.  Equal mnemonic or opcode",
        "alone never merges a class; every source class remains independently addressable.",
        "",
        "## Schema limitations",
        "",
    ])
    if scope["schema_limitations"]:
        for item in scope["schema_limitations"]:
            lines.append(
                f"- `{item['class']}` field `{item['field']}`: {item['reason']} "
                f"Suggested change: {item['suggested_change']}"
            )
    else:
        lines.append("None.")
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", metavar="CLASS", help="print one expanded v2 record")
    parser.add_argument("--scope", action="store_true", help="print the coverage summary")
    args = parser.parse_args()
    if args.show and not args.scope:
        catalog = read_json(GENERATED / "catalog.json")
        try:
            record = catalog["variants"][args.show]
        except KeyError:
            parser.error(f"unknown class {args.show}")
        print(json.dumps(record, indent=2, ensure_ascii=False))
    else:
        _, catalog, scope, _ = generate_all()
        if args.scope:
            print(json.dumps(scope, indent=2, ensure_ascii=False))
        else:
            print(
                f"generated {len(catalog['variants'])} variants; "
                f"expected {scope['expected_variants']}; "
                f"missing {len(scope['missing'])}"
            )

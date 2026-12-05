"""Validate the expanded sm120 SASS variant catalog v2.

This is intentionally independent of the v1 assembler's runtime consumer.  It
checks the published JSON against the schema, resolves profile references,
re-enumerates every control domain, re-encodes native pilot words through the
v2 expressions, and can walk a native cubin corpus instruction by instruction.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import struct
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assembler import assemble_flat, parse_sass
from assembler.catalog_v2 import (CheckFailure, NeedsInput, bound_metadata, catalog_backend,
                                  encode_record, eval_expr, indexed_resources, resolve_effect_roles,
                                  v2_metadata_for_instruction)
from assembler.sass_effects import physical_effects
from assembler.sass_encoder import SassEncoder
from assembler.sass_latencies import sm120_model
from assembler.sass_matcher import SassMatcher, create_matcher
from assembler.sass_metadata import CodeMetadata
from sassdbg.lift import decode_bracket, dump_cubin, lift_function, normalize_source
from tools.import_sass_variants import controls as expand_controls
from tools.cubin_reader import read_cubin

TARGET = ROOT / "assembler" / "targets" / "sm120"
V2 = TARGET / "v2" / "generated"
AUTHOR = TARGET / "v2" / "author"
SCHEMA = ROOT / "assembler" / "schema" / "variant-catalog-v2.schema.json"
ISA_PATH = TARGET / "isa.json.gz"

JSON_TYPE = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "boolean": bool,
    "null": type(None),
    "number": (int, float),
}
ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:/-]*$")
TRAP_LIKE = {"BRKPT", "BPT", "KILL", "RTT"}
RETURN_LIKE = {"RET"}
CALL_LIKE = {"CALL"}
INDIRECT_LIKE = {"BRX", "BRXU", "JMX", "JMXU", "JMP"}
EXIT_LIKE = {"EXIT"}
PHYSICAL_FILE_KINDS = {"GPR", "UGPR", "PRED", "UPRED"}
DESTINATIONS = {
    "Rd", "Rd2", "URd", "URd2", "Pu", "Pv", "Pd", "nPd", "UPu", "UPv",
}
GUARD_SLOTS = {"Pg", "UPg"}
CONTROL_SLOTS = {
    "req", "req_bit_set", "src_rel_sb", "dst_wr_sb", "usched_info",
    "batch_t", "pm_pred", "wr", "rd",
}
CLAIM_EVENTS = {
    "dst_wr_sb": "scoreboard.write_claim",
    "src_rel_sb": "scoreboard.source_release",
}
MEMORY_EVENT_KINDS = {
    "load": "memory.load_complete",
    "store": "memory.store_complete",
    "rmw": "memory.atomic_complete",
    "async_copy": "memory.async_issue",
    "invalidate": "cache.invalidate",
}





def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def read_isa() -> dict:
    with gzip.open(ISA_PATH, "rt") as f:
        return json.load(f)


def json_type_matches(value: Any, expected: str) -> bool:
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, JSON_TYPE[expected])


def schema_errors(schema: dict, value: Any, root: dict, path: str = "$") -> list[str]:
    """Small draft-2020-12 interpreter covering every keyword in this schema."""
    if "$ref" in schema:
        target: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        return schema_errors(target, value, root, path)
    if "oneOf" in schema:
        branches = [schema_errors(branch, value, root, path) for branch in schema["oneOf"]]
        matches = sum(not errors for errors in branches)
        if matches != 1:
            return [f"{path}: oneOf matched {matches} branches; expected exactly one"]
    if "const" in schema and value != schema["const"]:
        return [f"{path}: expected const {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: value {value!r} not in enum"]
    if "type" in schema:
        expected = schema["type"]
        types = expected if isinstance(expected, list) else [expected]
        if not any(json_type_matches(value, item) for item in types):
            return [f"{path}: expected type {expected}, got {type(value).__name__}"]
    errors = []
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: value {value!r} does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} < minimum {schema['minimum']}")
    if isinstance(value, list):
        prefix = schema.get("prefixItems", [])
        for index, sub in enumerate(prefix):
            if index < len(value):
                errors.extend(schema_errors(sub, value[index], root, f"{path}/{index}"))
        items = schema.get("items")
        if items is False and len(value) > len(prefix):
            errors.append(f"{path}: extra array items are forbidden")
        elif isinstance(items, dict):
            for index in range(len(prefix), len(value)):
                errors.extend(schema_errors(items, value[index], root, f"{path}/{index}"))
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
    if isinstance(value, dict):
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                errors.append(f"{path}: missing required property {key!r}")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            child = f"{path}/{key}"
            if "propertyNames" in schema:
                errors.extend(schema_errors(schema["propertyNames"], key, root, child))
            if key in properties:
                errors.extend(schema_errors(properties[key], item, root, child))
            elif additional is False:
                errors.append(f"{child}: additional property is forbidden")
            elif isinstance(additional, dict):
                errors.extend(schema_errors(additional, item, root, child))
    return errors


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def pointer_get(document: Any, pointer: str) -> Any:
    if pointer == "":
        return document
    require(pointer.startswith("/"), f"invalid JSON pointer {pointer!r}")
    value = document
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            value = value[int(token)]
        else:
            require(token in value, f"origin pointer {pointer!r} does not exist")
            value = value[token]
    return value


def walk_expr(expr: Any, record: dict):
    if isinstance(expr, list):
        for item in expr:
            yield from walk_expr(item, record)
    elif isinstance(expr, dict):
        keys = set(expr)
        if (
            keys in ({"op", "args"}, {"slot"}, {"control"}, {"symbol"})
            or ("op" in keys and "args" in keys and set(expr) == {"op", "args"})
        ):
            yield expr
        for value in expr.values():
            yield from walk_expr(value, record)


def walk_expr_paths(expr: Any, pointer: str = ""):
    if isinstance(expr, list):
        for index, item in enumerate(expr):
            yield from walk_expr_paths(item, f"{pointer}/{index}")
    elif isinstance(expr, dict):
        if ("op" in expr and "args" in expr and set(expr) == {"op", "args"}) or set(expr) in (
            {"slot"}, {"control"}, {"symbol"}
        ):
            yield pointer, expr
        for key, value in expr.items():
            yield from walk_expr_paths(value, f"{pointer}/{key}")


def slot_file(record: dict, profile: dict, slot_name: str) -> str | None:
    slot = record["slots"].get(slot_name)
    if slot is None:
        return None
    definition = profile["types"].get(slot["type"], {})
    kind = definition.get("kind")
    return kind if kind in PHYSICAL_FILE_KINDS else None


def expr_result_type(expr: Any, record: dict, profile: dict) -> str | None:
    if isinstance(expr, bool):
        return "boolean"
    if isinstance(expr, int):
        return "integer"
    if not isinstance(expr, dict):
        return None
    if "slot" in expr:
        slot = record["slots"].get(expr["slot"])
        return profile["types"].get(slot["type"], {}).get("kind") if slot else None
    if "control" in expr:
        return "control"
    if "symbol" in expr:
        return profile["symbols"].get(expr["symbol"], {}).get("type")
    if "op" in expr:
        return profile["ops"].get(expr["op"], {}).get("result")
    return None


class Entropy:
    def __init__(self, db: dict, profile: dict, catalog: dict, schema: dict):
        self.db = db
        self.profile = profile
        self.catalog = catalog
        self.schema = schema
        self.raw = {variant["class"]: variant for variant in db["variants"]}
        self.problems: list[str] = []

    def fail(self, message: str) -> None:
        self.problems.append(message)
        if len(self.problems) >= 100:
            raise CheckFailure("too many validation failures:\n" + "\n".join(self.problems))

    def check_schema(self) -> None:
        for error in schema_errors(self.schema, self.catalog, self.schema):
            self.fail(error)

    def check_profile(self) -> None:
        files = self.profile.get("files", {})
        for name, definition in files.items():
            if not isinstance(definition, dict) or not isinstance(definition.get("unit_bits"), int):
                self.fail(f"profile file {name} has no integer unit_bits")
            elif definition["unit_bits"] <= 0:
                self.fail(f"profile file {name} has non-positive unit_bits")
        base_types = {
            "integer", "boolean", "expression", "symbol", "scoreboard",
            "scoreboard-mask", "SCOREBOARD_MASK", "integer-mask", "memory-id",
            "barrier", "pc", "memory-space", "memory-order", "memory-scope", "gpr",
        }
        for name, definition in self.profile.get("types", {}).items():
            if not isinstance(definition, dict) or not isinstance(definition.get("kind"), str):
                self.fail(f"profile type {name} has no kind")
        known_types = (
            base_types
            | set(self.profile.get("types", {}))
            | set(self.profile.get("files", {}))
        )
        for name, definition in self.profile.get("ops", {}).items():
            if not isinstance(definition, dict):
                self.fail(f"profile op {name} is not an object")
                continue
            if definition.get("stage") not in {"encode", "bind", "runtime"}:
                self.fail(f"profile op {name} has invalid stage {definition.get('stage')!r}")
            args = definition.get("args")
            if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
                self.fail(f"profile op {name} has invalid args signature")
            result = definition.get("result")
            if not isinstance(result, str):
                self.fail(f"profile op {name} has no result type")
        for family in ("event_kinds", "metadata_kinds"):
            for name, definition in self.profile.get(family, {}).items():
                args = definition.get("args") if isinstance(definition, dict) else None
                if not isinstance(args, dict):
                    self.fail(f"profile {family}.{name} has no args signature")
                    continue
                for arg_name, arg_type in args.items():
                    if arg_type not in known_types:
                        self.fail(
                            f"profile {family}.{name}.{arg_name} has unknown type {arg_type!r}"
                        )
        for name, file_name in self.profile.get("connectors", {}).items():
            if file_name not in files:
                self.fail(f"profile connector {name} references unknown file {file_name}")
        for name, definition in self.profile.get("symbols", {}).items():
            declared = definition.get("type") if isinstance(definition, dict) else None
            if declared is not None and declared not in known_types:
                self.fail(f"profile symbol {name} has unknown type {declared!r}")
        endpoints = self.profile.get("latencyEndpoints")
        conditions = self.profile.get("latencyConditions", {})
        range_properties = self.profile.get("latencyRangeProperties", {})
        if not isinstance(endpoints, dict) or not endpoints:
            self.fail("profile has no latency endpoints")
            endpoints = {}
        for endpoint_id, endpoint in endpoints.items():
            if not isinstance(endpoint, dict):
                self.fail(f"latency endpoint {endpoint_id} is not an object")
                continue
            if not isinstance(endpoint.get("group"), str):
                self.fail(f"latency endpoint {endpoint_id} has no group")
            if endpoint.get("condition") not in {None, *conditions}:
                self.fail(f"latency endpoint {endpoint_id} has unknown condition")
            roles = endpoint.get("roles")
            if not isinstance(roles, dict):
                self.fail(f"latency endpoint {endpoint_id} has no roles")
                continue
            for role, range_name in roles.items():
                if role not in self.profile.get("connectors", {}):
                    self.fail(f"latency endpoint {endpoint_id} has unknown role {role}")
                if range_name is not None and range_name not in range_properties:
                    self.fail(
                        f"latency endpoint {endpoint_id} has unknown range {range_name!r}"
                    )
        for operation_name, operation in self.profile.get("latencyOperations", {}).items():
            for role, endpoint_ids in operation.get("role_endpoints", {}).items():
                if role not in self.profile.get("connectors", {}):
                    self.fail(f"latency operation {operation_name} has unknown role {role}")
                for endpoint_id in endpoint_ids:
                    if endpoint_id not in endpoints:
                        self.fail(
                            f"latency operation {operation_name} references missing endpoint "
                            f"{endpoint_id}"
                        )
        for name, definition in self.profile.get("evidence", {}).items():
            if not isinstance(definition, dict):
                self.fail(f"profile evidence {name} is not an object")
                continue
            if not isinstance(definition.get("kind"), str):
                self.fail(f"profile evidence {name} has no kind")
            if not isinstance(definition.get("scope"), str) or not definition["scope"]:
                self.fail(f"profile evidence {name} has no applicability scope")
            path = definition.get("path")
            if not isinstance(path, str) or not (ROOT / path).is_file():
                self.fail(f"profile evidence {name} path does not exist: {path!r}")

    def check_identity(self) -> None:
        require(self.catalog.get("target") == "sm120", "catalog target is not sm120")
        require(self.catalog.get("profile") == self.profile.get("id"), "catalog profile id mismatch")
        expected = set(self.raw)
        actual = set(self.catalog["variants"])
        for key in sorted(expected - actual):
            self.fail(f"missing variant {key}")
        for key in sorted(actual - expected):
            self.fail(f"unexpected variant {key}")
        for key, record in self.catalog["variants"].items():
            if key != record.get("id"):
                self.fail(f"{key}: object key does not match record id {record.get('id')!r}")
            if key not in record.get("source_classes", []):
                self.fail(f"{key}: source_classes does not contain selected class")
            if len(record.get("source_classes", [])) != len(set(record.get("source_classes", []))):
                self.fail(f"{key}: duplicate source class")

    def check_refs(self, record: dict) -> None:
        rid = record["id"]
        types = self.profile["types"]
        symbols = self.profile["symbols"]
        ops = self.profile["ops"]
        guards = self.profile["guards"]
        files = self.profile["files"]
        controls = {"req", "req_bit_set", "src_rel_sb", "dst_wr_sb", "usched_info", "batch_t", "pm_pred", "rd", "wr"}
        for name, slot in record["slots"].items():
            if slot["type"] not in types:
                self.fail(f"{rid}: slot {name} has unknown type {slot['type']}")
        for pointer, expr in walk_expr_paths(record, ""):
            if "slot" in expr and expr["slot"] not in record["slots"]:
                self.fail(f"{rid}: unknown slot ref {expr['slot']}")
            if "control" in expr and expr["control"] not in controls:
                self.fail(f"{rid}: unknown control ref {expr['control']}")
            if "symbol" in expr and expr["symbol"] not in symbols:
                self.fail(f"{rid}: unknown symbol ref {expr['symbol']}")
            if "op" in expr:
                if expr["op"] not in ops:
                    self.fail(f"{rid}: unknown expression op {expr['op']}")
                definition = ops.get(expr["op"])
                if definition:
                    params = definition.get("args", [])
                    variadic = bool(params) and params[-1].endswith("...")
                    minimum = len(params) - (1 if variadic else 0)
                    require("args" in expr, f"{rid}: op {expr['op']} has no args")
                    if len(expr["args"]) < minimum:
                        self.fail(f"{rid}: op {expr['op']} needs at least {minimum} args")
                    if not variadic and len(expr["args"]) != len(params):
                        self.fail(f"{rid}: op {expr['op']} needs exactly {len(params)} args")
                    if "/encoding/" in pointer:
                        if definition.get("stage") != "encode":
                            self.fail(
                                f"{rid}: encoding expression {pointer} uses non-encode op {expr['op']}"
                            )
                    elif definition.get("stage") == "encode":
                        self.fail(
                            f"{rid}: non-encoding expression {pointer} uses encode-only op {expr['op']}"
                        )
        syntax = record["syntax"]
        if syntax["guard"] is not None and syntax["guard"] not in guards:
            self.fail(f"{rid}: unknown syntax guard {syntax['guard']}")
        for operand in syntax["operands"]:
            pattern = self.profile["syntaxPatterns"].get(operand["pattern"])
            if pattern is None:
                self.fail(f"{rid}: unknown syntax pattern {operand['pattern']}")
                continue
            binders = {part["binder"] for part in pattern["parts"]}
            if set(operand["bind"]) != binders:
                self.fail(f"{rid}: bind keys {set(operand['bind'])} != pattern binders {binders}")
            for value in operand["bind"].values():
                if value not in record["slots"]:
                    self.fail(f"{rid}: bind target {value} is not a slot")
        effect_ids = set()
        for effect in record["effects"]:
            if effect["id"] in effect_ids:
                self.fail(f"{rid}: duplicate effect id {effect['id']}")
            effect_ids.add(effect["id"])
            if effect["guard"] not in guards:
                self.fail(f"{rid}: unknown effect guard {effect['guard']}")
            place = effect["place"]
            if place["file"] not in files:
                self.fail(f"{rid}: unknown physical file {place['file']}")
            if place["kind"] == "range":
                base = place["base"]
                if isinstance(base, dict) and "slot" in base:
                    declared = slot_file(record, self.profile, base["slot"])
                    if declared is not None and declared != place["file"]:
                        self.fail(
                            f"{rid}: effect {effect['id']} base slot {base['slot']} "
                            f"is {declared}, not {place['file']}"
                        )
                if isinstance(place["count"], int) and place["count"] <= 0:
                    self.fail(f"{rid}: effect {effect['id']} has non-positive count")
            elif place["kind"] == "indexed" and place["index_effect"] not in effect_ids:
                self.fail(
                    f"{rid}: effect {effect['id']} references unknown index effect "
                    f"{place['index_effect']}"
                )
            for connector in effect["connectors"]:
                if connector not in self.profile["connectors"]:
                    self.fail(f"{rid}: unknown connector {connector}")
                elif self.profile["connectors"][connector] != place["file"]:
                    self.fail(
                        f"{rid}: effect {effect['id']} connector {connector} is "
                        f"{self.profile['connectors'][connector]}, not {place['file']}"
                    )
        guard_slot = record["syntax"]["guard"]
        for effect in record["effects"]:
            if "write" in effect["access"] and effect["place"]["kind"] == "range":
                base = effect["place"]["base"]
                if (
                    guard_slot is not None
                    and isinstance(base, dict)
                    and "slot" in base
                    and base["slot"] in DESTINATIONS
                    and effect["coverage"] != "partial"
                ):
                    self.fail(
                        f"{rid}: guarded destination {base['slot']} must preserve old lanes"
                    )
            if effect["guard"] in record["slots"]:
                guarded_slot = effect["guard"]
                if slot_file(record, self.profile, guarded_slot) not in {"PRED", "UPRED"}:
                    self.fail(f"{rid}: effect guard {guarded_slot} is not a predicate slot")
                if not any(
                    "read" in candidate["access"]
                    and candidate["place"]["kind"] == "range"
                    and candidate["place"]["base"] == {"slot": guarded_slot}
                    for candidate in record["effects"]
                ):
                    self.fail(f"{rid}: guard slot {guarded_slot} has no explicit physical read")
        if guard_slot is not None:
            if slot_file(record, self.profile, guard_slot) not in {"PRED", "UPRED"}:
                self.fail(f"{rid}: syntax guard {guard_slot} is not a predicate slot")
            if not any(
                "read" in effect["access"]
                and effect["place"]["kind"] == "range"
                and effect["place"]["base"] == {"slot": guard_slot}
                for effect in record["effects"]
            ):
                self.fail(f"{rid}: syntax guard {guard_slot} has no explicit physical read")
        for memory in record["memory"]:
            for effect_id in memory["address"]:
                if effect_id not in effect_ids:
                    self.fail(f"{rid}: memory address references unknown effect {effect_id}")
                else:
                    address_effect = next(
                        effect for effect in record["effects"] if effect["id"] == effect_id
                    )
                    if "read" not in address_effect["access"]:
                        self.fail(f"{rid}: memory address effect {effect_id} is not readable")
            if memory["guard"] not in guards:
                self.fail(f"{rid}: unknown memory guard {memory['guard']}")
            expected_kind = MEMORY_EVENT_KINDS.get(memory["action"])
            if expected_kind and expected_kind not in {
                event["kind"] for event in record["events"]
            }:
                self.fail(f"{rid}: memory action {memory['action']} has no {expected_kind} event")
        event_ids = set()
        for event in record["events"]:
            if event["id"] in event_ids:
                self.fail(f"{rid}: duplicate event id {event['id']}")
            event_ids.add(event["id"])
            if event["kind"] not in self.profile["event_kinds"]:
                self.fail(f"{rid}: unknown event kind {event['kind']}")
            else:
                expected_args = set(self.profile["event_kinds"][event["kind"]]["args"])
                if set(event["args"]) != expected_args:
                    self.fail(
                        f"{rid}: event {event['id']} args {sorted(event['args'])} "
                        f"!= declared {sorted(expected_args)}"
                    )
                declared_args = self.profile["event_kinds"][event["kind"]]["args"]
                for arg_name, arg_expr in event["args"].items():
                    expected_type = declared_args.get(arg_name)
                    if expected_type == "memory-id" and "symbol" in arg_expr:
                        definition = symbols.get(arg_expr["symbol"], {})
                        if definition.get("kind") != "memory_identity":
                            self.fail(
                                f"{rid}: event {event['id']} arg {arg_name} is not a memory identity"
                            )
                    if expected_type == "memory-space":
                        actual = expr_result_type(arg_expr, record, self.profile)
                        if actual not in {None, "memory_space"}:
                            self.fail(
                                f"{rid}: event {event['id']} arg {arg_name} is {actual}, "
                                "not memory_space"
                            )
            if event["guard"] not in guards:
                self.fail(f"{rid}: unknown event guard {event['guard']}")
            for effect_id in event["effects"]:
                if effect_id not in effect_ids:
                    self.fail(f"{rid}: event references unknown effect {effect_id}")
            if event["kind"] in {"scoreboard.write_claim", "scoreboard.source_release"}:
                want = "write" if event["kind"].endswith("write_claim") else "read"
                for effect_id in event["effects"]:
                    effect = next(
                        (candidate for candidate in record["effects"] if candidate["id"] == effect_id),
                        None,
                    )
                    if effect is not None and want not in effect["access"]:
                        self.fail(
                            f"{rid}: event {event['id']} binds {effect_id} without a {want} access"
                        )
        for edge in record["flow"]:
            if edge["guard"] not in guards:
                self.fail(f"{rid}: unknown flow guard {edge['guard']}")
        for fact in record["metadata"]:
            if fact["kind"] not in self.profile["metadata_kinds"]:
                self.fail(f"{rid}: unknown metadata kind {fact['kind']}")
            else:
                expected_args = set(self.profile["metadata_kinds"][fact["kind"]]["args"])
                if set(fact["args"]) != expected_args:
                    self.fail(
                        f"{rid}: metadata {fact['id']} args {sorted(fact['args'])} "
                        f"!= declared {sorted(expected_args)}"
                    )
        for capability, statuses in record["support"].items():
            for status in statuses:
                for need in status["needs"]:
                    if need not in self.profile["inputs"]:
                        self.fail(f"{rid}: support.{capability} references unknown input {need}")
        for pointer, evidence_ids in record["origins"].items():
            try:
                pointer_get(record, pointer)
            except (CheckFailure, ValueError, IndexError, KeyError) as exc:
                self.fail(f"{rid}: bad origin pointer {pointer!r}: {exc}")
            for evidence_id in evidence_ids:
                if evidence_id not in self.profile["evidence"]:
                    self.fail(f"{rid}: unknown evidence id {evidence_id}")
        if "" not in record["origins"]:
            self.fail(f"{rid}: record has no root evidence origin")
        timing = record["timing"]
        if timing["operation"] not in self.profile["latencyOperations"]:
            self.fail(f"{rid}: unknown latency operation {timing['operation']}")
        else:
            operation = self.profile["latencyOperations"][timing["operation"]]
            if operation.get("mnemonic") != record["mnemonic"]:
                self.fail(
                    f"{rid}: timing operation belongs to {operation.get('mnemonic')!r}, "
                    f"not {record['mnemonic']!r}"
                )
        claim_events = {event["id"]: event for event in record["events"]}
        for claim_name, claim in record["controls"]["claims"].items():
            if "domain" in claim:
                event = claim_events.get(claim["event"])
                if event is None:
                    self.fail(f"{rid}: claim {claim_name} references missing event {claim['event']}")
                elif event["kind"] != CLAIM_EVENTS[claim_name]:
                    self.fail(
                        f"{rid}: claim {claim_name} references event {claim['event']} "
                        f"of kind {event['kind']}, expected {CLAIM_EVENTS[claim_name]}"
                    )
                elif event["args"].get("board") != {"slot": claim_name}:
                    self.fail(f"{rid}: claim {claim_name} event board does not bind the claim slot")
        if any(name in record["slots"] for name in ("req", "req_bit_set")):
            if not any(event["kind"] == "scoreboard.ordinary_wait" for event in record["events"]):
                self.fail(f"{rid}: request slot has no ordinary-wait event")

    def check_encoding_slices(self, record: dict) -> None:
        rid = record["id"]
        raw = self.raw[rid]
        fields = record["encoding"]["fields"]
        empty = [f for f in raw["encoding"] if not f["targets"]]
        if (record["encoding"].get("zero_width_slots", []) != [f["name"] for f in empty]
                or any(f["width"] != 0 or f["name"] not in record["slots"] for f in empty)):
            self.fail(f"{rid}: invalid zero-width slots")
        raw_fields = [field for field in raw["encoding"] if field.get("targets")]
        if len(fields) != len(raw_fields):
            self.fail(f"{rid}: v2 has {len(fields)} fields, raw has {len(raw_fields)} encoded fields")
            return
        used = set()
        field_ids = set()
        for index, (field, source) in enumerate(zip(fields, raw_fields, strict=True)):
            if field["id"] in field_ids:
                self.fail(f"{rid}: duplicate encoding field id {field['id']}")
            field_ids.add(field["id"])
            if field["to"] != source["targets"]:
                self.fail(f"{rid}: field {field['id']} slices differ from raw field {source['name']}")
            span = 0
            for hi, lo in field["to"]:
                if not (0 <= lo <= hi < self.profile["instruction_bits"]):
                    self.fail(f"{rid}: field {field['id']} has invalid slice [{hi},{lo}]")
                bits = set(range(lo, hi + 1))
                if used & bits:
                    self.fail(f"{rid}: field {field['id']} overlaps another field")
                used.update(bits)
                span += hi - lo + 1
            if source.get("width") is not None and span != source["width"]:
                self.fail(f"{rid}: field {field['id']} spans {span} bits, raw width {source['width']}")

    def check_control_domains(self) -> None:
        for rid, record in self.catalog["variants"].items():
            controls = record["controls"]
            if controls["req_domain"] != self.profile["controls"]["req_domain"]:
                self.fail(f"{rid}: control req domain differs from the target profile")
            if controls["codec"] != self.profile["controls"]["codec"]:
                self.fail(f"{rid}: control codec differs from the target profile")
            for claim_name, claim in controls["claims"].items():
                if "domain" in claim and claim["domain"] != self.profile["controls"]["claims_domain"]:
                    self.fail(f"{rid}: claim {claim_name} uses unknown domain {claim['domain']}")
                if "fixed" in claim:
                    fixed = claim["fixed"]
                    if isinstance(fixed, int) and fixed not in {0, 1, 2, 3, 4, 5, 7}:
                        self.fail(f"{rid}: claim {claim_name} has illegal fixed board {fixed}")
            for case in controls["domain"]:
                max_stall = (
                    self.profile["schedule"]["stall_max"].get("end_group", 15)
                    if case["mode"] == "end_group"
                    else self.profile["schedule"]["stall_max"].get("wait", 11)
                )
                if case["mode"] == "drain":
                    max_stall = 0
                for lo, hi in case["stall"]:
                    if not 0 <= lo <= hi <= max_stall:
                        self.fail(
                            f"{rid}: control {case['mode']} stall [{lo},{hi}] "
                            f"outside target range 0..{max_stall}"
                        )
            raw = self.raw[rid]
            fields = {field["name"]: field for field in raw["encoding"]}
            for claim_name, claim in record["controls"]["claims"].items():
                source = fields.get(claim_name)
                if source is None:
                    actual_kind, actual_value = "fixed", 7
                elif "VarLat" in source.get("rhs", ""):
                    actual_kind, actual_value = "programmable", None
                else:
                    actual_kind, actual_value = "fixed", int(
                        source.get("rhs", "7").strip().lstrip("*"), 0
                    )
                if actual_kind == "programmable":
                    if "domain" not in claim or claim.get("event") is None:
                        self.fail(
                            f"{rid}: {claim_name} is programmable in the raw encoding "
                            f"but v2 declares {claim}"
                        )
                else:
                    if "fixed" not in claim:
                        self.fail(
                            f"{rid}: {claim_name} is fixed {actual_value} in the raw "
                            f"encoding but v2 declares {claim}"
                        )
                    else:
                        fixed = claim["fixed"]
                        if isinstance(fixed, dict) and "symbol" in fixed:
                            symbol = self.profile["symbols"].get(fixed["symbol"], {})
                            fixed = symbol.get("value") if symbol.get("kind") == "constant" else None
                        if fixed != actual_value:
                            self.fail(
                                f"{rid}: {claim_name} fixed {fixed!r} differs from "
                                f"raw encoding {actual_value}"
                            )
            if "opex" not in fields:
                if record["controls"]["domain"]:
                    self.fail(f"{rid}: controls exist without a raw opex field")
                continue
            try:
                expected = expand_controls(self.db, raw, fields["opex"])
            except Exception as exc:
                if record["controls"]["domain"]:
                    self.fail(f"{rid}: raw control domain failed but v2 is nonempty: {exc}")
                continue
            expected_rows = set()
            for case in expected["cases"]:
                lo, hi = case["stall_range"]
                reuse = case["reuse"]
                if isinstance(reuse, str):
                    reuse = [reuse]
                for stall in range(lo, hi + 1):
                    expected_rows.add((
                        case["mode"], int(case["batch"]),
                        tuple(sorted(reuse)), stall,
                    ))
            actual_rows = set()
            for case in record["controls"]["domain"]:
                if case["when"] is not True:
                    self.fail(f"{rid}: conditional control rows must be represented without losing tuples")
                for batch in case["batch"]:
                    for reuse_set in case["reuse"]:
                        for lo, hi in case["stall"]:
                            for stall in range(lo, hi + 1):
                                actual_rows.add((
                                    case["mode"], int(batch),
                                    tuple(sorted(reuse_set)), stall,
                                ))
            missing = expected_rows - actual_rows
            extra = actual_rows - expected_rows
            if missing:
                self.fail(f"{rid}: control domain misses {sorted(missing)[:5]}")
            if extra:
                self.fail(f"{rid}: control domain accepts {sorted(extra)[:5]}")

    def check_capabilities(self) -> None:
        for rid, record in self.catalog["variants"].items():
            for capability, statuses in record["support"].items():
                if not statuses:
                    self.fail(f"{rid}: {capability} capability is empty")
                true_count = sum(1 for status in statuses if status["when"] is True)
                if true_count > 1:
                    self.fail(f"{rid}: {capability} has multiple unconditional statuses")
                for status in statuses:
                    if status["state"] == "known" and status["needs"]:
                        self.fail(f"{rid}: {capability} known status has input dependencies")
                    if status["state"] == "requires_input" and not status["needs"]:
                        self.fail(f"{rid}: {capability} requires_input has no named input")
                    if status["state"] != "known" and not status["reason"]:
                        self.fail(f"{rid}: {capability} gap has neither needs nor reason")

    def check_flow_and_events(self) -> None:
        for rid, record in self.catalog["variants"].items():
            mnemonic = record["mnemonic"]
            kinds = [edge["kind"] for edge in record["flow"]]
            if mnemonic == "BRA":
                expected = {"branch", "next"}
            elif mnemonic == "JMP":
                expected = {"branch", "next"}
            elif mnemonic in INDIRECT_LIKE:
                expected = {"indirect"}
                if any(name in record["slots"] for name in GUARD_SLOTS):
                    expected.add("next")
            elif mnemonic in CALL_LIKE:
                expected = {"call", "next"}
            elif mnemonic in RETURN_LIKE:
                expected = {"return"}
            elif mnemonic in EXIT_LIKE:
                if "exit" not in kinds or not set(kinds) <= {"exit", "next"}:
                    self.fail(f"{rid}: invalid EXIT flow kinds {kinds}")
                expected = set(kinds)
            elif mnemonic in TRAP_LIKE:
                expected = {"trap"}
            else:
                expected = {"next"}
            if set(kinds) != expected:
                self.fail(f"{rid}: flow kinds {sorted(set(kinds))}, expected {sorted(expected)}")
            event_kinds = {event["kind"] for event in record["events"]}
            if mnemonic == "BSSY" and "reconvergence.arm" not in event_kinds:
                self.fail(f"{rid}: BSSY does not arm reconvergence")
            if mnemonic == "BSYNC" and "reconvergence.join" not in event_kinds:
                self.fail(f"{rid}: BSYNC does not join reconvergence")
            if mnemonic == "DEPBAR":
                required = {"scoreboard.ordinary_wait"}
                if rid == "depbar__LE":
                    required |= {
                        "scoreboard.threshold_wait",
                        "scoreboard.list_drain",
                    }
                else:
                    required |= {
                        kind for kind in (
                            "scoreboard.threshold_wait",
                            "scoreboard.list_drain",
                        ) if kind in event_kinds
                    }
                    if not event_kinds & {"scoreboard.threshold_wait", "scoreboard.list_drain"}:
                        self.fail(f"{rid}: DEPBAR has neither threshold wait nor list drain")
                if not required <= event_kinds:
                    self.fail(f"{rid}: DEPBAR missing {sorted(required - event_kinds)}")

    def check_all(self) -> None:
        self.check_schema()
        self.check_profile()
        self.check_identity()
        for record in self.catalog["variants"].values():
            self.check_refs(record)
            self.check_encoding_slices(record)
        self.check_control_domains()
        self.check_capabilities()
        self.check_flow_and_events()
        if self.problems:
            raise CheckFailure("\n".join(self.problems))


def encode_v2(record, raw, slots, profile, db):
    """Compatibility entry point for the catalog differential vectors."""
    return encode_record(record, slots, profile, db)


class CatalogBinder:
    def __init__(self, catalog, profile, db):
        self.matcher, self.encoder = catalog_backend(profile, catalog)

    def select(self, inst):
        match = self.matcher.match(inst)
        slots = match.slot_map.copy()
        SassEncoder._apply_sched(slots, inst.sched)
        return match.variant["record"], slots, match.variant


def select_v2_simple(inst, catalog, profile, db):
    return CatalogBinder(catalog, profile, db).select(inst)


NATIVE = [
    ("FFMA R5,R5,R4,R0", 0x0000000405057223, 0x004fc80000000000),
    ("FFMA R5,R5,0f3fa00000,R4", 0x3fa0000005057823, 0x000fca0000000004),
    ("LDG.E R0,desc[{UR4,UR5}][{R2,R3}+0x8]", 0x0000080402007981, 0x002ea8000c1e1900),
    ("DEPBAR.LE SB0,0", 0x000080000000791a, 0x000fc80000000000),
    ("@P0 BRA 0x40", 0x0000000000100947, 0x000fea0003800000),
    ("BSSY.RECONVERGENT B0,0xb0", 0x000000b000007945, 0x000fe20003800200),
    ("BSYNC.RECONVERGENT B0", 0x0000000000007941, 0x000fea0003800200),
]


def check_native(profile: dict, catalog: dict, db: dict) -> dict:
    matcher = create_matcher(str(ROOT / "sm120.json"))
    encoder = SassEncoder(db)
    count = 0
    classes = set()
    for asm, expected_lo, expected_hi in NATIVE:
        source = asm + ";" + decode_bracket(expected_lo, expected_hi)
        require(assemble_flat(source, arch="sm120") == [(expected_lo, expected_hi)], f"native assembler drift: {asm}")
        inst, = parse_sass(source)
        match = matcher.match(inst)
        record = catalog["variants"][match.variant["class"]]
        slots = dict(match.slot_map)
        encoder._apply_sched(slots, inst.sched)
        lo, hi = encode_v2(record, match.variant, slots, profile, db)
        require((lo, hi) == (expected_lo, expected_hi), f"{asm}: v2 {lo:016x}:{hi:016x} != native {expected_lo:016x}:{expected_hi:016x}")
        expected_reads, expected_writes, expected_partial, _expected_guarded, _expected_conditions = (
            physical_effects(inst, match, db, sm120_model(), strict=False)
        )
        actual_reads, actual_writes, partial, actual_read_roles, actual_write_roles = (
            resolve_effect_roles(record, slots, profile, db, match.variant)
        )
        expected_read_roles = {key: set(value) for key, value in expected_reads.items()}
        expected_write_roles = {key: set(value) for key, value in expected_writes.items()}
        expected_reads = set(expected_reads)
        expected_writes = set(expected_writes)
        file_short = {"GPR": "R", "UGPR": "UR", "PRED": "P", "UPRED": "UP"}
        require(
            actual_reads == set(expected_reads),
            f"{asm}: v2 reads {actual_reads} != {expected_reads}",
        )
        require(
            actual_writes == set(expected_writes),
            f"{asm}: v2 writes {actual_writes} != {expected_writes}",
        )
        require(
            expected_partial <= partial,
            f"{asm}: v2 partial {partial} misses concrete partial writes {expected_partial}",
        )
        expected_read_roles = {key: set(value) for key, value in expected_read_roles.items()}
        expected_write_roles = {key: set(value) for key, value in expected_write_roles.items()}
        require(
            actual_read_roles == expected_read_roles,
            f"{asm}: v2 read connectors {actual_read_roles} != {expected_read_roles}",
        )
        require(
            actual_write_roles == expected_write_roles,
            f"{asm}: v2 write connectors {actual_write_roles} != {expected_write_roles}",
        )
        count += 1
        classes.add(record["id"])
    return {"instructions": count, "classes": sorted(classes)}


def resolve_effects(record: dict, slots: dict, profile: dict, db: dict, raw: dict) -> tuple[set, set, set]:
    reads, writes, partial, _, _ = resolve_effect_roles(record, slots, profile, db, raw)
    return reads, writes, partial


def bind_native_sass(
    source: str,
    profile: dict,
    catalog: dict,
    db: dict,
    inputs: dict | None = None,
) -> dict:
    """Bind one native-dialect SASS line and expose the expanded v2 record."""
    inst, = parse_sass(source)
    record, slots, raw = CatalogBinder(catalog, profile, db).select(inst)
    encoded = encode_v2(record, raw, slots, profile, db)
    guard_live = (
        inst.pred not in (None, 7)
        or bool(getattr(inst, "pred_not", False))
    )
    inputs = {} if inputs is None else inputs
    needs = set(record["support"]["effects"][0]["needs"])
    allowed = needs | ({"memory_bytes"} if any("input.memory_bytes" in str(m["bytes"]) for m in record["memory"]) else set())
    metadata_needs = set(record["support"]["metadata"][0]["needs"])
    allowed.update(metadata_needs)
    require(isinstance(inputs, dict) and not set(inputs) - allowed, f"unsupported inputs for {record['id']}")
    for name in ("memory_alias", "tma_object"):
        if name in inputs:
            require(isinstance(inputs[name], str) and inputs[name].strip(), f"invalid {name} identity")
    if "memory_bytes" in inputs:
        require(type(inputs["memory_bytes"]) is int and inputs["memory_bytes"] > 0, "invalid memory_bytes")
    ranges = inputs.get("dynamic_register_range")
    if "dynamic_register_range" in inputs:
        selectors = {e["place"]["index_effect"].split(".", 1)[1] for e in record["effects"] if e["place"]["kind"] == "indexed"}
        require(isinstance(ranges, dict) and set(ranges) == selectors, f"expected base ranges for {sorted(selectors)}")
    details = []
    for effect in record["effects"]:
        try:
            enabled = eval_expr(effect["when"], slots, profile, db, raw, None)
        except NeedsInput:
            enabled = True
        if not enabled:
            continue
        place = effect["place"]
        keys = []
        if place["kind"] == "range":
            base = int(eval_expr(place["base"], slots, profile, db, raw, None))
            count = int(eval_expr(place["count"], slots, profile, db, raw, None))
            keys = [{"file": place["file"], "index": index} for index in range(base, base + count)]
        elif place["kind"] == "members":
            mask = int(eval_expr(place["mask"], slots, profile, db, raw, None))
            keys = [
                {"file": place["file"], "index": index}
                for index in range(mask.bit_length())
                if mask & (1 << index)
            ]
        elif place["kind"] == "indexed":
            width = eval_expr(place["count"], slots, profile, db, raw, None)
            keys = ([{"file": place["file"], "index": i} for i in indexed_resources(effect, ranges, width)]
                    if ranges is not None else None)
        coverage = effect["coverage"]
        guard = effect["guard"]
        if not guard_live:
            guard = "unconditional" if guard == "instruction_guard" else guard
            dynamic_partial = (
                place["kind"] == "indexed" or "Pnz" in effect["connectors"]
                or effect["id"] == "implicit.predicate_write"
                or slots.get("PixMaskU04", 15) != 15
            )
            if coverage == "partial" and not dynamic_partial:
                coverage = "full"
        details.append({
            "id": effect["id"],
            "access": effect["access"],
            "coverage": coverage,
            "guard": guard,
            "resources": keys,
            "connectors": effect["connectors"],
        })
    memory_details = []
    for item in record["memory"]:
        resolved = {}
        for field in ("space", "bytes", "order", "scope"):
            try:
                resolved[field] = eval_expr(
                    item[field], slots, profile, db, raw, None
                )
            except NeedsInput as exc:
                resolved[field] = (inputs["memory_bytes"] if field == "bytes" and "memory_bytes" in inputs
                                   else {"requires_input": str(exc)})
        for name in ("memory_alias", "tma_object"):
            if name in needs:
                resolved[name] = inputs.get(name, {"requires_input": name})
        memory_details.append({
            "id": item["id"],
            "action": item["action"],
            "address_effects": item["address"],
            **resolved,
        })
    lo, hi = encoded
    bound_flow = []
    for edge in record["flow"]:
        if not guard_live and edge["guard"] == "guard_false":
            continue
        bound_flow.append(edge)
    return {
        "sass": source,
        "missing_effect_inputs": sorted(needs - inputs.keys()),
        "selection": "v2-operand-pattern",
        "class": record["id"],
        "mnemonic": record["mnemonic"],
        "slots": {key: slots[key] for key in record["slots"] if key in slots},
        "encoding": {
            "lo64": f"0x{lo:016x}",
            "hi64": f"0x{hi:016x}",
            "full128": f"0x{hi:016x}{lo:016x}",
        },
        "effects": details,
        "memory": memory_details,
        "controls": record["controls"],
        "timing": record["timing"],
        "flow": bound_flow,
        "events": record["events"],
        "missing_metadata_inputs": sorted(metadata_needs - inputs.keys()),
        "metadata": bound_metadata(record, inputs, profile),
    }


def check_author_vectors(profile: dict, catalog: dict, db: dict) -> dict:
    """Validate family-authored native words and their declared observations."""
    files = sorted((AUTHOR / "vectors").glob("*.json"))
    seen = set()
    checked = 0
    for path in files:
        data = read_json(path)
        if data.get("schema_version") != 1 or data.get("target") != "sm120":
            raise CheckFailure(f"{path}: invalid author-vector header")
        for vector in data.get("vectors", []):
            vector_id = vector.get("id")
            if not isinstance(vector_id, str) or vector_id in seen:
                raise CheckFailure(f"{path}: missing or duplicate vector id {vector_id!r}")
            seen.add(vector_id)
            bound = bind_native_sass(vector["sass"], profile, catalog, db)
            expected_class = vector.get("class")
            if expected_class is not None and bound["class"] != expected_class:
                raise CheckFailure(
                    f"{vector_id}: class {bound['class']} != expected {expected_class}"
                )
            lo = int(vector["lo64"], 0)
            hi = int(vector["hi64"], 0)
            if bound["encoding"]["lo64"] != f"0x{lo:016x}" or bound["encoding"]["hi64"] != f"0x{hi:016x}":
                raise CheckFailure(
                    f"{vector_id}: v2/assembler word "
                    f"{bound['encoding']['lo64']}:{bound['encoding']['hi64']} "
                    f"!= authored 0x{lo:016x}:0x{hi:016x}"
                )
            for evidence_id in vector.get("evidence", []):
                if evidence_id not in profile["evidence"]:
                    raise CheckFailure(f"{vector_id}: unknown evidence {evidence_id}")
            record = catalog["variants"][bound["class"]]
            if "flow_kinds" in vector:
                actual = [edge["kind"] for edge in record["flow"]]
                if actual != vector["flow_kinds"]:
                    raise CheckFailure(
                        f"{vector_id}: flow {actual} != {vector['flow_kinds']}"
                    )
            if "event_kinds" in vector:
                actual = [event["kind"] for event in record["events"]]
                for kind in vector["event_kinds"]:
                    if kind not in actual:
                        raise CheckFailure(f"{vector_id}: missing event kind {kind}")
            checked += 1
    return {"files": len(files), "vectors": checked}


@dataclass
class CorpusStats:
    cubins: int = 0
    skipped_cubins: int = 0
    functions: int = 0
    instructions: int = 0
    encoded: int = 0
    effects_checked: int = 0
    metadata_functions: int = 0
    elf_register_functions: int = 0
    elf_metadata_functions: int = 0
    mbarrier_annotations: int = 0
    warp_wide_exact: int = 0
    matched_classes: Counter = None
    failures: list = None

    def __post_init__(self):
        self.matched_classes = Counter()
        self.failures = []


def check_elf_metadata(meta, kernel, fn):
    attrs = kernel.attributes
    expected = [pc for pc, in struct.iter_unpack("<I", attrs.get(0x1c, b""))]
    require(meta["exits"] == expected, f"ELF EXIT offsets {expected} vs reconstructed {meta['exits']}")
    # The same VOTE/VOTEU word occurs with and without a source warp-wide
    # annotation. Validate the ELF site list against eligible bound classes.
    sites = [pc for pc, in struct.iter_unpack("<I", attrs.get(0x31, b""))]
    require(sites == sorted(set(sites)) and set(sites) <= set(meta["warp_wide_candidates"]),
            f"invalid ELF warp-wide sites {sites}")
    barriers = int.from_bytes(attrs.get(0x4c, b""), "little")
    require(barriers == meta["barriers"], f"ELF named barriers {barriers} vs {meta['barriers']}")
    predicted = {pc: (ra, disp, flags) for entry in meta["mbarriers"]
                 for pc, ra, disp, flags in [struct.unpack("<4I", entry)]}
    annotations = 0
    seen = set()
    for pc, ra, disp, flags in struct.iter_unpack("<4I", attrs.get(0x39, b"")):
        require(pc % 16 == 0 and pc < len(fn.insts) * 16 and pc not in seen,
                f"invalid mbarrier PC {pc:#x}")
        seen.add(pc)
        kind = flags & 0xffff
        if kind == 0x107 and fn.insts[pc // 16].lo & 0xfff == 0x918:
            # Compiler marks a NOP with source-level pending-count and its address UR.
            require(ra == 255 and disp == 0 and (flags >> 16 in range(63) or flags >> 16 == 255),
                    f"invalid pending-count annotation at {pc:#x}")
            annotations += 1
            continue
        expected = predicted.pop(pc, None)
        if kind in (0x105, 0x109) and expected == (ra, disp, flags + 1):
            # State and parity lower to the same PHASECHK encoding.
            annotations += 1
            continue
        require(expected == (ra, disp, flags), f"ELF mbarrier {pc:#x}: {(ra,disp,flags)} vs {expected}")
    for pc, (_, _, flags) in predicted.items():
        i = pc // 16
        # The predicate-guarded recheck after a trywait with a sleep hint
        # belongs to the same source-level operation and has no second record.
        require(i >= 2 and flags & 0xffff == 0x106
                and "NANOSLEEP.SYNCS" in fn.insts[i-1].text
                and "PHASECHK.TRANS64.TRYWAIT" in fn.insts[i-2].text
                and (i-2)*16 in seen, f"missing ELF mbarrier at {pc:#x}")
        annotations += 1
    return annotations


def check_corpus(profile: dict, catalog: dict, db: dict, paths: list[Path], max_failures: int = 20) -> CorpusStats:
    stats = CorpusStats()
    from assembler.sass_program import BoundProgram
    reference = SassMatcher(db)
    binder = CatalogBinder(catalog, profile, db)
    for path in sorted(paths):
        try:
            head = subprocess.run(
                [str(Path("/usr/local/cuda/bin/cuobjdump")), "-elf", str(path)],
                capture_output=True, text=True, check=True,
            ).stdout.splitlines()[1]
        except Exception:
            head = ""
        match_arch = re.search(r"\bsm=(\d+[a-z]?)", head, re.I)
        if match_arch is None or not match_arch.group(1).lower().startswith("120"):
            stats.skipped_cubins += 1
            continue
        try:
            funcs = dump_cubin(str(path))
            elf_kernels = read_cubin(str(path))
        except Exception as exc:
            stats.failures.append(f"{path}: cuobjdump failed: {exc}")
            continue
        stats.cubins += 1
        stats.functions += len(funcs)
        for fn in funcs:
            try:
                source = lift_function(fn)
                try:
                    program = BoundProgram.parse(source, reference)
                except Exception:
                    program = BoundProgram.parse(normalize_source(source), reference)
            except Exception as exc:
                stats.failures.append(f"{path}:{fn.name}: lift/prepare failed: {exc}")
                continue
            if len(program.instructions) != len(fn.insts):
                stats.failures.append(
                    f"{path}:{fn.name}: prepared {len(program.instructions)} instructions, raw has {len(fn.insts)}"
                )
                continue
            expected_meta = CodeMetadata.collect(program, db)
            actual_meta = {
                "exits": [],
                "warp_wide": [],
                "reg_reconfiguration": False,
                "barriers": 0,
                "mbarriers": [],
            }
            warp_wide_candidates = []
            actual_max_gpr = 0
            for index, (raw_inst, inst, match) in enumerate(zip(
                fn.insts, program.instructions, program.matches, strict=True
            )):
                stats.instructions += 1
                try:
                    selected = binder.matcher.match(inst)
                    record = selected.variant["record"]
                    slots = selected.slot_map.copy()
                    SassEncoder._apply_sched(slots, inst.sched)
                    require(record["id"] == match.variant["class"], f"v2 selection differs: {record['id']} vs {match.variant['class']}")
                    lo, hi = binder.encoder.encode(selected, inst.sched)
                    if (lo, hi) != (raw_inst.lo, raw_inst.hi):
                        raise CheckFailure(
                            f"{path}:{fn.name}+{raw_inst.addr:#x} {raw_inst.text}: "
                            f"v2 {lo:016x}:{hi:016x} != {raw_inst.lo:016x}:{raw_inst.hi:016x}"
                        )
                    stats.encoded += 1
                    stats.matched_classes[record["id"]] += 1
                    reads, writes, partial, read_roles, write_roles = resolve_effect_roles(
                        record, slots, profile, db, match.variant
                    )
                    expected_reads_map, expected_writes_map, expected_partial, _, _ = (
                        physical_effects(inst, match, db, sm120_model(), strict=False)
                    )
                    keep = {"GPR", "UGPR", "PRED", "UPRED"}
                    expected_read_roles = {
                        key: set(value) for key, value in expected_reads_map.items()
                        if key[0] in keep
                    }
                    expected_write_roles = {
                        key: set(value) for key, value in expected_writes_map.items()
                        if key[0] in keep
                    }
                    expected_reads = set(expected_read_roles)
                    expected_writes = set(expected_write_roles)
                    expected_partial = {key for key in expected_partial if key[0] in keep}
                    actual_reads = {key for key in reads if key[0] in keep}
                    actual_writes = {key for key in writes if key[0] in keep}
                    actual_read_roles = {
                        key: set(value) for key, value in read_roles.items() if key[0] in keep
                    }
                    actual_write_roles = {
                        key: set(value) for key, value in write_roles.items() if key[0] in keep
                    }
                    actual_partial = {key for key in partial if key[0] in keep}
                    if (
                        actual_reads != expected_reads
                        or actual_writes != expected_writes
                        or not expected_partial <= actual_partial
                        or actual_read_roles != expected_read_roles
                        or actual_write_roles != expected_write_roles
                    ):
                        raise CheckFailure(
                            f"{path}:{fn.name}+{raw_inst.addr:#x} {raw_inst.text}: "
                            f"v2 effects reads={sorted(actual_reads)} writes={sorted(actual_writes)} "
                            f"partial={sorted(actual_partial)} "
                            f"roles={actual_read_roles!r}/{actual_write_roles!r} "
                            f"!= v1 reads={sorted(expected_reads)} writes={sorted(expected_writes)} "
                            f"partial={sorted(expected_partial)} "
                            f"roles={expected_read_roles!r}/{expected_write_roles!r}"
                        )
                    stats.effects_checked += 1
                    PC = index * 16
                    if record["mnemonic"] in profile["warp_wide_candidates"]:
                        warp_wide_candidates.append(PC)
                    metadata = v2_metadata_for_instruction(
                        record, slots, profile, db, match.variant, PC
                    )
                    for key, value in metadata.items():
                        if key == "barriers":
                            actual_meta[key] = max(actual_meta[key], value)
                        elif key == "reg_reconfiguration":
                            actual_meta[key] = actual_meta[key] or value
                        else:
                            actual_meta[key].extend(value)
                    actual_max_gpr = max(
                        actual_max_gpr,
                        max(
                            (word for file, word in reads | writes if file == "GPR"),
                            default=0,
                        ),
                    )
                except Exception as exc:
                    if len(stats.failures) < max_failures:
                        stats.failures.append(f"{path}:{fn.name}+{raw_inst.addr:#x}: {exc}")
            actual_meta["mbarriers"].sort()
            expected_meta.mbarriers.sort()
            metadata_ok = (
                actual_meta == {
                    "exits": expected_meta.exits,
                    "warp_wide": expected_meta.warp_wide,
                    "reg_reconfiguration": expected_meta.reg_reconfiguration,
                    "barriers": expected_meta.barriers,
                    "mbarriers": expected_meta.mbarriers,
                }
                and actual_max_gpr == expected_meta.max_gpr
            )
            if metadata_ok:
                stats.metadata_functions += 1
                elf_kernel = next(
                    (
                        kernel for kernel in elf_kernels.values()
                        if kernel.mangled == fn.name or kernel.name == fn.name
                    ),
                    None,
                )
                if elf_kernel is None:
                    stats.failures.append(
                        f"{path}:{fn.name}: no direct ELF kernel record"
                    )
                elif actual_max_gpr + 1 > elf_kernel.regcount:
                    stats.failures.append(
                        f"{path}:{fn.name}: v2 GPR footprint {actual_max_gpr + 1} "
                        f"exceeds EIATTR_REGCOUNT {elf_kernel.regcount}"
                    )
                else:
                    stats.elf_register_functions += 1
                    try:
                        stats.mbarrier_annotations += check_elf_metadata(dict(actual_meta, warp_wide_candidates=warp_wide_candidates), elf_kernel, fn)
                        native_sites = list(struct.iter_unpack("<I", elf_kernel.attributes.get(0x31, b"")))
                        if actual_meta["warp_wide"] == [site for site, in native_sites]:
                            stats.warp_wide_exact += 1
                        stats.elf_metadata_functions += 1
                    except (ValueError, CheckFailure, struct.error) as exc:
                        stats.failures.append(f"{path}:{fn.name}: {exc}")
            elif len(stats.failures) < max_failures:
                stats.failures.append(
                    f"{path}:{fn.name}: v2 metadata/GPR footprint {actual_meta} "
                    f"max_gpr={actual_max_gpr} != v1 "
                    f"{expected_meta.__dict__}"
                )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", nargs="*", type=Path, help="native cubins to re-encode")
    parser.add_argument("--corpus-root", type=Path, default=ROOT / "tests")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--max-corpus-failures", type=int, default=20)
    parser.add_argument(
        "--bind",
        action="append",
        metavar="SASS",
        help="bind one native-dialect instruction with scheduling and show its expanded v2 record",
    )
    parser.add_argument("--inputs", type=json.loads, help="JSON object supplying --bind effect and memory inputs")
    args = parser.parse_args()
    if args.inputs is not None and not args.bind:
        parser.error("--inputs requires --bind")

    schema = read_json(SCHEMA)
    profile = read_json(V2 / "profile.json")
    catalog = read_json(V2 / "catalog.json")
    db = read_isa()
    if args.bind:
        bound = [bind_native_sass(source, profile, catalog, db, args.inputs) for source in args.bind]
        print(json.dumps(bound, indent=2))
        return 0
    entropy = Entropy(db, profile, catalog, schema)
    entropy.check_all()
    native = check_native(profile, catalog, db)
    authored = check_author_vectors(profile, catalog, db)
    result = {
        "status": "ok",
        "variants": len(catalog["variants"]),
        "native": native,
        "author_vectors": authored,
    }
    if args.corpus is not None:
        paths = args.corpus or sorted(args.corpus_root.rglob("*.cubin"))
        corpus = check_corpus(profile, catalog, db, paths, args.max_corpus_failures)
        result["corpus"] = {
            "cubins": corpus.cubins,
            "skipped_non_sm120_cubins": corpus.skipped_cubins,
            "functions": corpus.functions,
            "instructions": corpus.instructions,
            "encoded_exact": corpus.encoded,
            "effects_compared": corpus.effects_checked,
            "metadata_functions_compared": corpus.metadata_functions,
            "elf_register_functions_compared": corpus.elf_register_functions,
            "elf_metadata_functions_compared": corpus.elf_metadata_functions,
            "mbarrier_source_annotations": corpus.mbarrier_annotations,
            "warp_wide_default_exact_functions": corpus.warp_wide_exact,
            "distinct_classes": len(corpus.matched_classes),
            "failures": corpus.failures,
        }
        if (
            corpus.failures or corpus.elf_metadata_functions != corpus.functions
            or corpus.encoded != corpus.instructions
            or corpus.effects_checked != corpus.instructions
            or corpus.metadata_functions != corpus.functions
            or corpus.elf_register_functions != corpus.functions
        ):
            result["status"] = "failed"
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"schema/references/controls: {result['status']} ({result['variants']} variants)")
        print(f"native pilot words: {native['instructions']} instructions, {len(native['classes'])} classes exact")
        print(f"author vectors: {authored['vectors']} in {authored['files']} files")
        if "corpus" in result:
            print(json.dumps(result["corpus"], indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

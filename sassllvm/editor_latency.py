"""Resolve hypothetical event latencies by mnemonic or emitted site."""
from __future__ import annotations

import math
import re
from typing import NamedTuple


class ScenarioError(ValueError):
    """A latency table is malformed or refers to a different kernel."""


class Producer(NamedTuple):
    mnemonic: str
    id: str
    part: int

    @classmethod
    def from_row(cls, row):
        return cls(row["mnemonic"], row["id"], row["part"])


def mnemonic(event):
    # Symbolic event streams also support unqualified mnemonic strings.
    return event.mnemonic if isinstance(event, Producer) else event


_FIELDS = {"rd_sb", "wr_sb"}


def representable(value):
    """Check very large exact results against Python's decimal digit limit."""
    if value.bit_length() >= 2048:
        # Even when all inputs fit, summing two waits can add a digit.
        # Detect this before an apply commits its state or emits JSON.
        try:
            str(value)
        except ValueError:
            raise ScenarioError("scenario clock exceeds the JSON integer digit limit") from None
    return value


def difference(current, previous):
    """Guard subtraction of mixed exact and fractional path costs."""
    try:
        delta = current - previous
    except OverflowError:
        raise ScenarioError("scenario clock difference is out of range") from None
    if isinstance(delta, int):
        return representable(delta)
    if not math.isfinite(delta):
        raise ScenarioError("scenario clock difference is out of range")
    return delta


def _duration(name, value):
    if type(value) is not int or value < 0:
        raise ScenarioError(f"{name} needs a nonnegative integer latency")
    representable(value)


def _sites(name, items):
    if not isinstance(items, list):
        raise ScenarioError(f"{name}.sites needs a list of event overrides")
    seen = set()
    for index, item in enumerate(items):
        where = f"{name}.sites[{index}]"
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise ScenarioError(f"{where} needs an instruction id")
        if item.keys() - _FIELDS - {"id", "part", "mnemonic"} or not item.keys() & _FIELDS:
            raise ScenarioError(f"{where} expects id, optional part and mnemonic, and wr_sb or rd_sb")
        part = item.get("part", 0)
        if type(part) is not int or part < 0:
            raise ScenarioError(f"{where}.part needs a nonnegative integer")
        key = item["id"], part
        if key in seen:
            raise ScenarioError(f"{where} duplicates {key[0]!r} part {part}")
        seen.add(key)
        if "mnemonic" in item and (not isinstance(item["mnemonic"], str)
                                    or not re.fullmatch(r"[A-Z][A-Z0-9_]*", item["mnemonic"])):
            raise ScenarioError(f"{where}.mnemonic needs a base instruction name")
        for field in ("wr_sb", "rd_sb"):
            if field in item:
                _duration(f"{where}.{field}", item[field])


def validate_scenarios(scenarios):
    if not isinstance(scenarios, dict):
        raise ScenarioError("scenarios must map names to latency tables")
    for name, table in scenarios.items():
        if not isinstance(name, str) or not name or not isinstance(table, dict):
            raise ScenarioError("each scenario needs a name and a latency table")
        for key, n in table.items():
            if key == "sites":
                _sites(name, n)
            else:
                if (not isinstance(key, str)
                        or not re.fullmatch(r"(?:\*|[A-Z][A-Z0-9_]*)(?:\.(?:rd|wr)_sb)?", key)):
                    raise ScenarioError(f"invalid event {key!r} in scenario {name}")
                _duration(f"{name}.{key}", n)


def bind_sites(rows, scenarios):
    """Index validated overrides by stable site, preserving the wire tables."""
    if not any("sites" in table for table in scenarios.values()):
        return scenarios
    by_id = {(r["id"], r["part"]): r for r in rows}
    result = {}
    for name, table in scenarios.items():
        indexed = table.copy()
        for item in indexed.pop("sites", ()):
            key = item["id"], item.get("part", 0)
            where = f"scenario {name!r} site {key[0]!r} part {key[1]}"
            if key not in by_id:
                raise ScenarioError(f"{where} is not emitted")
            row = by_id[key]
            if "mnemonic" in item and item["mnemonic"] != row.get("mnemonic"):
                raise ScenarioError(f"{where} expects {item['mnemonic']}, found {row['opcode']}")
            indexed[key] = item
        result[name] = indexed
    return result


def latency(table, producer, field):
    if isinstance(producer, Producer):
        local = table.get((producer.id, producer.part))
        if local is not None and field in local:
            return local[field]
    op = mnemonic(producer)
    default = table.get(f"*.{field}", table.get("*"))
    if field == "wr_sb":
        default = table.get(op, default)
    return table.get(f"{op}.{field}", default)

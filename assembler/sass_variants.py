"""Private sm_120 variant descriptions. The importer owns the generated records."""
import json
from functools import lru_cache
from pathlib import Path

TARGET = Path(__file__).with_name("targets") / "sm120"


@lru_cache
def reviewed():
    return json.loads((TARGET / "reviewed.json").read_text())


@lru_cache
def catalog():
    data = json.loads((TARGET / "variants.json").read_text())
    if data["schema"] != 1:
        raise ValueError("unsupported sm120 variant schema")
    return data


def operands(variant):
    rules = reviewed()
    result = []
    for slot in variant["format"]["slots"]:
        role = slot["name"]
        file = rules["files"].get(slot["type"])
        if file:
            access = "write" if role in rules["destinations"] else "read"
            if role == "Pnz" and variant["mnemonic"] != "LDGSTS":
                access = "read_write"
            result.append(dict(slot=role, file=file, access=access))
    return result

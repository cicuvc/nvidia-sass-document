"""Repair known parser omissions before generating the decoder and test words."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory


# sm_90_instructions.txt:1461,1583 and sm100_instructions.txt:1686,1969.
# Older parsers read only the suffix of a dotted enum in FORMAT and skip
# the type declaration entirely. In particular F32ONLY is a different enum.
_DOTTED = {"F32ONLY": ("F64.F32ONLY", {"F64.F32": 19}),
           "INCONLY": ("POPC.INCONLY", {"POPC.INC": 11})}


def normalize_database(db):
    source = db["meta"]["source"].replace("_", "")
    if source not in ("sm90instructions.txt", "sm100instructions.txt"):
        return
    for variant in db["variants"]:
        fmt = variant["format"]
        for slot in fmt["slots"]:
            pair = _DOTTED.get(slot["type"])
            if pair and f"/{pair[0]}:{slot['name']}" in fmt["raw"]:
                slot.update(type=pair[0], modifier=True)
                db["enums"].setdefault(pair[0], pair[1])
        for cond in variant["conditions"]:
            # Four SM90 predicates still contain their trailing diagnostic.
            pred = cond["predicate"]
            suffix = re.search(r'\s+:\s+"([^"]+)"$', pred)
            if suffix:
                cond.update(predicate=pred[:suffix.start()], message=suffix[1])


def write_generated(path: Path, text: str):
    """Publish each file atomically so concurrent builds see complete inputs."""
    data = text.encode("utf-8")
    if path.is_file() and path.read_bytes() == data:
        return
    with TemporaryDirectory(dir=path.parent) as directory:
        tmp = Path(directory) / path.name
        tmp.write_bytes(data)
        tmp.replace(path)

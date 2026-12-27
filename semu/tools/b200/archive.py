"""Read the immutable experiment description shared by the builder and runner."""
import hashlib
import json
from math import prod
from pathlib import Path
import struct
import sys
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def validate(case, code, before, reference):
    name = case["id"]
    desc = case["launch"]
    flags, = struct.unpack_from("<I", code, 48)
    if (code[:6] != b"\x7fELF\x02\x01" or code[18:20] != b"\xbe\x00"
            or code[7:9] != b"\x41\x08" or ((flags >> 8) & 65535) != 100
            or desc["arch"] != 100):
        raise ValueError(f"{name}: expected an SM100 CUDA ELF")
    if desc["kernel"].encode() + b"\0" not in code:
        raise ValueError(f"{name}: missing kernel symbol")
    grid, block, cluster = (desc[k] for k in ("grid", "block", "cluster"))
    if (any(len(d) != 3 or min(d) < 1 for d in (grid, block, cluster))
            or prod(block) > 1024 or prod(grid) > 1024
            or list(cluster) not in ([1, 1, 1], [2, 1, 1]) or grid[0] % cluster[0]
            or desc["arrays"] or desc["cooperative_grid"] or desc["launch_pdl"]
            or not 0 <= case["shared"] <= 227 * 1024):
        raise ValueError(f"{name}: unsupported launch configuration")
    params = bytes.fromhex(desc["params"])
    starts = set()
    last = 0
    for start, size in desc["segments"]:
        if start < last + 64 or size < 1 or start + size + 64 > len(before):
            raise ValueError(f"{name}: invalid guarded allocation")
        starts.add(start)
        last = start + size
    for pos in case["ptrs"]:
        if pos < 0 or pos % 8 or struct.unpack_from("<Q", params, pos)[0] not in starts | {0}:
            raise ValueError(f"{name}: invalid arena pointer")
    if not case["ptrs"] or len(set(case["ptrs"])) != len(case["ptrs"]):
        raise ValueError(f"{name}: invalid relocation list")
    pos = case["meta"].get("tensor_map")
    if pos is not None:
        sizes = dict(desc["segments"])
        if (sizes.get(pos) != 128 or pos % 128 or
                sizes.get(struct.unpack_from("<Q", before, pos)[0]) != 128):
            raise ValueError(f"{name}: invalid TMA descriptor or tile")
    if reference is not None and len(before) != len(reference):
        raise ValueError(f"{name}: bad comparison length")
    if (reference is not None) != (case["kind"] == "exact"):
        raise ValueError(f"{name}: incorrect reference policy")
    if case["kind"] == "fault" and case["suite"] != "fault":
        raise ValueError(f"{name}: invalid fault isolation")


class Bundle:
    def __init__(self, path=None):
        self.path = Path(path or sys.argv[0]).resolve()
        self.zip = zipfile.ZipFile(self.path)
        raw = self.zip.read("manifest.json")
        self.digest = sha(raw)
        self.manifest = json.loads(raw)
        self.cases = {c["id"]: c for c in self.manifest["cases"]}
        if not self.cases or len(self.cases) != len(self.manifest["cases"]):
            raise ValueError("missing or duplicated case IDs")

    def blob(self, key):
        if not key:
            return None
        data = self.zip.read("data/" + key)
        if sha(data) != key:
            raise ValueError("payload hash mismatch " + key)
        return data

    def payload(self, case):
        return tuple(self.blob(case[k]) for k in ("code", "initial", "expected"))

    def verify(self):
        for case in self.cases.values():
            validate(case, *self.payload(case))
        for filename, digest in self.manifest["runtime"].items():
            if sha(self.zip.read(filename)) != digest:
                raise ValueError("runtime hash mismatch " + filename)

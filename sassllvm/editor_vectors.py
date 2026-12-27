"""Validate launch vectors and compare complete, guarded global images."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite, prod
from struct import pack

from assembler.operand import KernelDecl, ParamDecl

from .editor_edits import EditError


GUARD = 256
_CANARY = b"\xa5"


@dataclass(frozen=True)
class Region:
    name: str
    start: int
    stop: int
    expected: bytes | None


@dataclass(frozen=True)
class Case:
    name: str
    grid: tuple[int, int, int]
    block: tuple[int, int, int]
    image: bytes
    regions: tuple[Region, ...]
    args: tuple[int | bytes, ...]  # byte offsets for pointers, raw values for scalars
    params: bytes                 # constant bank payload for semu


def _object(record, label, required, optional=()):
    if (not isinstance(record, dict) or not set(required) <= record.keys()
            or record.keys() - {*required, *optional}):
        raise EditError(f"{label} needs fields {list(required)}, optional {list(optional)}")


def _dims(value, label):
    if (not isinstance(value, list) or not 1 <= len(value) <= 3 or
            any(type(n) is not int or n < 1 for n in value)):
        raise EditError(f"{label} needs one to three positive dimensions")
    xyz = tuple(value) + (1,) * (3 - len(value))
    if label == "block":
        if prod(xyz) > 1024 or xyz[2] > 64:
            raise EditError(f"invalid sm_120 block dimensions {xyz}")
    elif xyz[0] >= 2**31 or max(xyz[1:]) >= 2**16:
        raise EditError(f"invalid sm_120 grid dimensions {xyz}")
    return xyz


def _hex(text, label, size):
    if not isinstance(text, str) or len(text) != 2 * size:
        raise EditError(f"{label} needs exactly {size} bytes as hex")
    try:
        data = bytes.fromhex(text)
    except ValueError:
        raise EditError(f"invalid hex in {label}") from None
    if len(data) != size:
        raise EditError(f"invalid hex in {label}")
    return data


def _image(buffers, expected, budget):
    if not isinstance(buffers, dict) or not buffers or any(not isinstance(k, str) or not k for k in buffers):
        raise EditError("buffers must map nonempty names to initial contents")
    if not isinstance(expected, dict) or expected.keys() - buffers.keys():
        raise EditError("expected must map known buffer names to exact output hex")
    memory, regions = bytearray(), {}
    for name in sorted(buffers):
        spec = buffers[name]
        _object(spec, name, (), ("size", "fill", "hex", "readonly"))
        if type(spec.get("readonly", False)) is not bool:
            raise EditError(f"{name}.readonly must be a boolean")
        if "hex" in spec:
            if "size" in spec or "fill" in spec or not isinstance(spec["hex"], str):
                raise EditError(f"{name} needs either hex or a size and optional fill byte")
            size = len(spec["hex"]) // 2
        else:
            size, fill = spec.get("size"), spec.get("fill", 0)
            if type(fill) is not int or not 0 <= fill <= 255:
                raise EditError(f"{name}.fill must be an integer byte")
        if type(size) is not int or size < 1:
            raise EditError(f"{name} needs a positive buffer size")
        start = (len(memory) + 2 * GUARD - 1) // GUARD * GUARD
        stop = start + size
        if stop + GUARD > budget:
            raise EditError("guarded images exceed the session's validation byte budget")
        memory.extend(_CANARY * (start - len(memory)))
        initial = _hex(spec["hex"], name, size) if "hex" in spec else bytes([fill]) * size
        memory.extend(initial)
        wanted = _hex(expected[name], f"expected.{name}", size) if name in expected else None
        if spec.get("readonly"):
            if wanted is not None and wanted != initial:
                raise EditError(f"expected output conflicts with readonly buffer {name}")
            wanted = initial
        regions[name] = Region(name, start, stop, wanted)
    memory.extend(_CANARY * GUARD)
    return bytes(memory), regions


def _argument(spec, size, pointer, regions, label):
    if isinstance(spec, dict) and "buffer" in spec:
        _object(spec, label, ("buffer",), ("offset",))
        name, offset = spec["buffer"], spec.get("offset", 0)
        if not isinstance(name, str) or name not in regions or size != 8:
            raise EditError(f"{label} needs an 8-byte parameter and a known buffer name")
        region = regions[name]
        if type(offset) is not int or not 0 <= offset < region.stop - region.start:
            raise EditError(f"{label} points outside buffer {name}")
        return region.start + offset
    if pointer:
        raise EditError(f"{label} is a pointer and requires a named buffer")
    if isinstance(spec, dict) and len(spec) == 1:
        if "hex" in spec:
            return _hex(spec["hex"], label, size)
        if type(spec.get("int")) is int:
            n = spec["int"]
            try:
                return n.to_bytes(size, "little", signed=n < 0)
            except OverflowError:
                raise EditError(f"{label} does not fit {size} bytes") from None
        if type(spec.get("float")) in (int, float) and size in (2, 4, 8):
            x = spec["float"]
            try:
                if isfinite(x):
                    return pack({2: "<e", 4: "<f", 8: "<d"}[size], x)
            except OverflowError:
                pass
            raise EditError(f"{label} needs a representable finite float or exact hex")
    raise EditError(f"{label} needs a buffer, int, float or hex argument")


def parse_cases(kernel, cases, budget):
    """Validate *all* vectors before any backend process is started."""
    if not isinstance(cases, list) or not cases:
        raise EditError("validation needs a nonempty list of cases")
    layout = KernelDecl(kernel.name, [ParamDecl(n, size) for n, size in kernel.params])
    layout.layout_params()
    pointers = set(kernel.pointer_params or ())
    result, seen = [], set()
    for index, case in enumerate(cases):
        _object(case, f"case {index}", ("block", "buffers", "args"), ("grid", "name", "expected"))
        name = case.get("name", str(index))
        if not isinstance(name, str) or not name or name in seen:
            raise EditError(f"case {index} needs a unique nonempty name")
        seen.add(name)
        try:
            grid = _dims(case.get("grid", [1]), "grid")
            block = _dims(case["block"], "block")
            image, regions = _image(case["buffers"], case.get("expected", {}), budget)
            budget -= len(image)
            args = case["args"]
            if not isinstance(args, list) or len(args) != len(layout.params):
                raise EditError(f"expected {len(layout.params)} ordered kernel arguments")
            params = bytearray(layout.total_param_size)
            values = []
            for n, (spec, param) in enumerate(zip(args, layout.params, strict=True)):
                value = _argument(spec, param.size, n in pointers, regions, f"args[{n}]")
                values.append(value)
                raw = value.to_bytes(8, "little") if isinstance(value, int) else value
                params[param.ordinal:param.ordinal + param.size] = raw
        except EditError as error:
            raise EditError(f"case {name!r}: {error}") from error
        result.append(Case(name, grid, block, image, tuple(regions.values()), tuple(values), bytes(params)))
    return result


def _difference(a, b, expected):
    if a == b and (expected is None or a == expected):
        return None
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        if x != y or (expected is not None and expected[i] != x):
            result = {"offset": i, "baseline": x, "candidate": y}
            if expected is not None:
                result["expected"] = expected[i]
            return result


def compare(case, baseline, candidate):
    """Report the first difference in each buffer and each inter-buffer guard."""
    buffers, guards = {}, []
    left, right, initial = memoryview(baseline), memoryview(candidate), memoryview(case.image)
    offset = 0

    def check_guard(start, stop):
        diff = _difference(left[start:stop], right[start:stop], initial[start:stop])
        if diff:
            diff["offset"] += start
            guards.append(diff)

    for region in case.regions:
        check_guard(offset, region.start)
        a, b = left[region.start:region.stop], right[region.start:region.stop]
        item = {"size": len(a), "equal": a == b, "baseline_sha256": sha256(a).hexdigest(),
                "candidate_sha256": sha256(b).hexdigest()}
        if region.expected is not None:
            item.update(baseline_expected=a == region.expected, candidate_expected=b == region.expected)
        if diff := _difference(a, b, region.expected):
            item["first_difference"] = diff
        buffers[region.name] = item
        offset = region.stop
    check_guard(offset, len(initial))
    passed = not guards and not any("first_difference" in item for item in buffers.values())
    return {"name": case.name, "passed": passed, "buffers": buffers, "guard_errors": guards}

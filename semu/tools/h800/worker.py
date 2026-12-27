"""Runtime for the single-file diagnostic. It never reads a request or compiles code."""
import base64
import ctypes as ct
import csv
import hashlib
import json
import lzma
import math
import struct
import subprocess
import zlib

SOURCE_LIMIT = 256 * 1024
OUTPUT_LIMIT = 64 * 1024
MAX_LAUNCHES = 64
MIN_FREE_MIB = 8192
TILE_BYTES = {6: 2, 7: 4, 8: 8, 9: 2, 10: 4, 11: 4, 12: 4}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_launch(case, code, before):
    """Only the CUDA 12 Hopper ABI, small arenas and exact positive controls."""
    d = case["launch"]
    flags, = struct.unpack_from("<I", code, 48)
    if (code[:6] != b"\x7fELF\x02\x01" or code[7:9] != b"\x33\x07" or
            code[18:20] != b"\xbe\x00" or flags & 255 != 90 or d["arch"] != 90 or
            d["kernel"].encode() + b"\0" not in code):
        raise ValueError("requires an SM90 CUDA 12 cubin")
    grid, block, cluster = (d[key] for key in ("grid", "block", "cluster"))
    if (any(len(dims) != 3 or min(dims) < 1 for dims in (grid, block, cluster)) or
            math.prod(grid) > 32 or math.prod(block) > 1024 or math.prod(cluster) > 4 or
            any(g % c for g, c in zip(grid, cluster)) or d["cooperative_grid"] or d["launch_pdl"]
            or d["arrays"] or not 0 <= case["shared"] <= 48 * 1024 or
            not d["segments"] or len(before) > 512 * 1024):
        raise ValueError("launch exceeds diagnostic limits")
    params = bytes.fromhex(d["params"])
    starts, last = {}, 0
    for pos, size in d["segments"]:
        if pos < last + 64 or size < 1 or pos + size + 64 > len(before):
            raise ValueError("missing guards")
        starts[pos] = size
        last = pos + size
    if not case["ptrs"] or len(set(case["ptrs"])) != len(case["ptrs"]):
        raise ValueError("missing or duplicate pointer")
    for pos in case["ptrs"]:
        if pos < 0 or pos % 8 or pos + 8 > len(params):
            raise ValueError("invalid pointer location")
        offset, = struct.unpack_from("<Q", params, pos)
        # Triton appends unused global/profile scratch pointers. Every
        # user pointer must address the start of one guarded allocation.
        unused = case["id"].startswith("triton/") and pos >= len(params) - 16
        if offset not in starts and not (offset == 0 and unused):
            raise ValueError("unmapped argument")
    tensor_map = case["meta"].get("tensor_map")
    if tensor_map is not None:
        descriptor, output = struct.unpack("<QQ", params)
        need = 256 if d["kernel"] == "load_tile" else 128
        base, = struct.unpack_from("<Q", before, tensor_map)
        if (starts.get(tensor_map) != 128 or tensor_map % 128 or tensor_map != descriptor or
                starts.get(base) != 128 or base % 128 or len({base, descriptor, output}) != 3 or
                d["kernel"] not in ("load_tile", "store_tile") or
                starts.get(output) != need or case["meta"].get("dtype") not in TILE_BYTES):
            raise ValueError("invalid floating tensor tile")
    if digest(code) != case["code"] or digest(before) != case["initial"]:
        raise ValueError("payload hash mismatch")


def unpack(encoded, expected):
    raw = lzma.decompress(base64.b64decode(encoded, validate=True))
    if digest(raw) != expected:
        raise ValueError("diagnostic hash mismatch")
    header, data = raw.split(b"\n", 1)
    cases, segments = json.loads(header)
    if not 1 <= len(cases) <= MAX_LAUNCHES or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("empty, oversized or duplicate case list")
    blobs = {key: data[pos:pos+n] for key, (pos, n) in segments.items()}
    for case in cases:
        validate_launch(case, blobs[case["code"]], blobs[case["initial"]])
    return cases, blobs


def check_device(driver):
    if driver.info["cc"] != [9, 0] or driver.attr(20) != 0:
        raise RuntimeError("expected a shared compute-mode SM90")
    # Use the physical PCI address even if CUDA and nvidia-smi number GPUs differently.
    bus = (driver.attr(50), driver.attr(33), driver.attr(34))
    rows = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=pci.bus_id,memory.free", "--format=csv,noheader,nounits"],
        text=True, timeout=10)
    for addr, free in csv.reader(rows.splitlines()):
        if tuple(int(s, 16) for s in addr.split(".")[0].split(":")) == bus:
            if int(free) < MIN_FREE_MIB:
                raise RuntimeError("insufficient GPU headroom, no context created")
            return
    raise RuntimeError("cannot verify device memory headroom")


def validate_map(driver, case, descriptor):
    """Require byte identity with the driver's own descriptor before launch."""
    dtype = case["meta"]["dtype"]
    count = 128 // TILE_BYTES[dtype]
    load = case["launch"]["kernel"] == "load_tile"
    addr, = struct.unpack_from("<Q", descriptor)
    buffer = ct.create_string_buffer(255)
    aligned = ct.c_void_p((ct.addressof(buffer) + 127) & ~127)
    driver.call("cuTensorMapEncodeTiled", aligned, dtype, 2, ct.c_void_p(addr),
                (ct.c_uint64 * 2)(count, 1), (ct.c_uint64 * 1)(128),
                (ct.c_uint32 * 2)(count, 2 if load else 1), (ct.c_uint32 * 2)(1, 1),
                0, 0, 0, int(load))
    if ct.string_at(aligned, 128) != descriptor:
        raise ValueError("tensor map differs from the device driver")


def check_guards(case, before, data):
    if len(data) != len(before):
        raise RuntimeError("image size changed")
    last = 0
    for start, size in [*case["launch"]["segments"], (len(data), 0)]:
        if before[last:start] != data[last:start]:
            raise RuntimeError("output guard changed for " + case["id"])
        last = start + size


def run_batch(driver, encoded, expected):
    cases, blobs = unpack(encoded, expected)
    check_device(driver)
    print(json.dumps({"batch": expected, "device": driver.info, "count": len(cases)}), flush=True)
    driver.start()
    # Keep stdout under trainctl's limit. Always return every complete image
    # digest. Also keep small mismatches and the designated raw controls.
    remaining = OUTPUT_LIMIT - 1024 - len(cases) * 256
    for case in cases:
        before = blobs[case["initial"]]
        data = driver.run(case, blobs[case["code"]], before, 1, validate_map=validate_map)
        check_guards(case, before, data)
        row = {"id": case["id"], "image": digest(data)}
        raw_suites = ("barrier/", "half/", "float/", "dmma/", "async/", "operators/", "arithmetic/")
        if case["id"].startswith(raw_suites) or row["image"] != case["reference"]:
            compressed = base64.b64encode(zlib.compress(data)).decode()
            if len(compressed) <= remaining:
                row["data"] = compressed
                remaining -= len(compressed)
        print(json.dumps(row), flush=True)
    driver.close()

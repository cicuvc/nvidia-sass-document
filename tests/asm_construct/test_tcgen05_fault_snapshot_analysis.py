#!/usr/bin/env python3
"""CPU-only validation for the B200 fault-snapshot analyzer."""

from __future__ import annotations

import base64
import importlib.util
import struct
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fault_analysis", ROOT / "tools/analyze_tcgen05_fault_snapshot.py")
fault_analysis = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(fault_analysis)


def encoded_record(mode: str, raw: bytes) -> dict:
    return {
        "schema": "tcgen05-fault-snapshot/v1",
        "mode": mode,
        "cubin_sha256": "synthetic",
        "result": {
            "result": {
                "host_zlib_b64": base64.b64encode(
                    zlib.compress(raw)).decode(),
                "cuda_error": None,
                "returncode": 0,
                "launch_ok": True,
                "sync_ok": True,
            }
        },
    }


raw = bytearray(0x3000)
struct.pack_into("<III", raw, 0, 0x13572468, 0x13572468, 0)
result = fault_analysis.analyze_record(encoded_record("host-store", raw))
assert result["conclusion"].startswith("host-pinned STG control passed")

raw = bytearray(0x3000)
struct.pack_into("<Q", raw, 0x04, 0x1122334455667788)
struct.pack_into("<Q", raw, 0x0C, 0x8877665544332211)
struct.pack_into("<I", raw, 0x18, 0x33333333)
struct.pack_into("<Q", raw, 0x1C, 0x8877665544332211)
struct.pack_into("<Q", raw, 0x24, 0x1122334455667788)
struct.pack_into("<I", raw, 0x2C, 0x44444444)
result = fault_analysis.analyze_record(encoded_record("atexit-write", raw))
assert result["write_committed"] is True
assert result["restore_committed"] is True

raw = bytearray(0x3000)
struct.pack_into("<I", raw, 0x40, 0x14141414)
struct.pack_into("<I", raw, 0x44, 0xA0A0A0A0)
struct.pack_into("<I", raw, 0x4C, 0xC0C0C0C0)
for row in range(128):
    for column in range(16):
        value = (
            fault_analysis.PRODUCT if column < 8
            else fault_analysis.SENTINEL
        )
        struct.pack_into("<I", raw, 0x1000 + (row * 16 + column) * 4,
                         value)
result = fault_analysis.analyze_record(encoded_record("valid-handler", raw))
assert result["snapshot"]["classification"] == "full_expected"

print("tcgen05 fault snapshot analysis: PASS")

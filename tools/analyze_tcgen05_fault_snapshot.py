#!/usr/bin/env python3
"""Analyze B200 ATEXIT_PC and UTCHMMA boundary snapshot records."""

from __future__ import annotations

import argparse
import base64
import json
import struct
import zlib
from collections import Counter
from pathlib import Path


DEFAULT_DIR = (
    Path(__file__).resolve().parents[1]
    / "notes/sm100/arch/data/tcgen05_fault_snapshot_b200_20261118"
)

SENTINEL = 0x40000000  # FP32 2.0
PRODUCT = 0x41800000   # FP32 16.0
HOST_INIT = 0xA5A5A5A5


def _host_bytes(record: dict) -> bytes | None:
    result = record.get("result", {}).get("result", {})
    encoded = result.get("host_zlib_b64")
    if not encoded:
        return None
    return zlib.decompress(base64.b64decode(encoded))


def _u32(raw: bytes, offset: int) -> int:
    return struct.unpack_from("<I", raw, offset)[0]


def _u64(raw: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", raw, offset)[0]


def _markers(raw: bytes) -> dict[str, object]:
    return {
        "0x00": f"{_u32(raw, 0x00):#010x}",
        "0x14": f"{_u32(raw, 0x14):#010x}",
        "0x18": f"{_u32(raw, 0x18):#010x}",
        "0x40": f"{_u32(raw, 0x40):#010x}",
        "0x44": f"{_u32(raw, 0x44):#010x}",
        "0x48": f"{_u32(raw, 0x48):#010x}",
        "0x4c": f"{_u32(raw, 0x4c):#010x}",
    }


def _snapshot_summary(raw: bytes) -> dict[str, object]:
    if len(raw) < 0x1000 + 128 * 16 * 4:
        return {"present": False, "reason": "host record too short"}
    words = struct.unpack_from("<2048I", raw, 0x1000)
    matrix = [words[row * 16:(row + 1) * 16] for row in range(128)]
    per_column = []
    for column in range(16):
        values = [matrix[row][column] for row in range(128)]
        counts = Counter(values)
        per_column.append({
            "column": column,
            "role": "output" if column < 8 else "guard",
            "sentinel_2_count": counts.get(SENTINEL, 0),
            "product_16_count": counts.get(PRODUCT, 0),
            "host_init_count": counts.get(HOST_INIT, 0),
            "other_count": 128 - sum(
                counts.get(v, 0) for v in (SENTINEL, PRODUCT, HOST_INIT)),
            "top_other": [
                [f"{value:#010x}", count]
                for value, count in counts.most_common()
                if value not in (SENTINEL, PRODUCT, HOST_INIT)
            ][:4],
        })
    per_warp = []
    for warp in range(4):
        values = [
            matrix[row][column]
            for row in range(warp * 32, (warp + 1) * 32)
            for column in range(16)
        ]
        counts = Counter(values)
        per_warp.append({
            "warp": warp,
            "sentinel_2_count": counts.get(SENTINEL, 0),
            "product_16_count": counts.get(PRODUCT, 0),
            "host_init_count": counts.get(HOST_INIT, 0),
            "other_count": len(values) - sum(
                counts.get(v, 0) for v in (SENTINEL, PRODUCT, HOST_INIT)),
        })
    output_values = [matrix[row][column] for row in range(128)
                     for column in range(8)]
    guard_values = [matrix[row][column] for row in range(128)
                    for column in range(8, 16)]
    if all(value == PRODUCT for value in output_values) and all(
            value == SENTINEL for value in guard_values):
        classification = "full_expected"
    elif all(value == SENTINEL for value in output_values):
        classification = "untouched"
    elif all(value == HOST_INIT for value in words):
        classification = "handler_snapshot_not_written"
    else:
        classification = "partial_or_other"
    return {
        "present": True,
        "classification": classification,
        "per_column": per_column,
        "per_warp": per_warp,
    }


def analyze_record(record: dict) -> dict[str, object]:
    raw = _host_bytes(record)
    result = record.get("result", {}).get("result", {})
    analysis: dict[str, object] = {
        "mode": record.get("mode"),
        "cubin_sha256": record.get("cubin_sha256"),
        "cuda_error": result.get("cuda_error"),
        "returncode": result.get("returncode"),
        "timeout": result.get("timeout", False),
        "launch_ok": result.get("launch_ok"),
        "sync_ok": result.get("sync_ok"),
        "host_record_present": raw is not None,
    }
    if raw is None:
        analysis["conclusion"] = "no host-pinned evidence record"
        return analysis
    analysis["markers"] = _markers(raw)
    mode = str(record.get("mode", ""))
    if mode == "host-store":
        analysis["marker_roundtrip"] = (
            _u32(raw, 0) == 0x13572468 and _u32(raw, 4) == 0x13572468)
        analysis["conclusion"] = (
            "host-pinned STG control passed (post-fault path not yet tested)"
            if analysis["marker_roundtrip"] else
            "host-pinned STG control failed")
    elif mode == "atexit-write":
        old_handler = _u64(raw, 0x04)
        replacement = _u64(raw, 0x0C)
        post_write = _u64(raw, 0x1C)
        restored = _u64(raw, 0x24)
        analysis["old_handler"] = f"{old_handler:#018x}"
        analysis["replacement"] = f"{replacement:#018x}"
        analysis["post_write"] = f"{post_write:#018x}"
        analysis["restored"] = f"{restored:#018x}"
        analysis["write_committed"] = (
            _u32(raw, 0x18) == 0x33333333
            and post_write == replacement)
        analysis["restore_committed"] = (
            _u32(raw, 0x2C) == 0x44444444 and restored == old_handler)
        analysis["conclusion"] = (
            "full-64 user ATEXIT_PC replacement and restore are hardware-legal"
            if analysis["write_committed"] and analysis["restore_committed"]
            else "ATEXIT_PC replacement did not complete")
    elif mode == "handler-normal":
        analysis["handler_entry"] = _u32(raw, 0x40) == 0xA0A0A0A0
        analysis["handler_restored"] = _u32(raw, 0x44) == 0xB0B0B0B0
        analysis["handler_chained"] = _u32(raw, 0x48) == 0xC0C0C0C0
        analysis["conclusion"] = (
            "custom ATEXIT handler executed on normal EXIT and chained"
            if all((analysis["handler_entry"], analysis["handler_restored"],
                    analysis["handler_chained"])) else
            "custom ATEXIT handler normal-EXIT path incomplete")
    else:
        analysis["mma_completed"] = _u32(raw, 0x40) == 0x14141414
        analysis["mma_exported"] = _u32(raw, 0x18) == 0x15151515
        analysis["register_timing"] = {
            "pre": f"{_u64(raw, 0x60):#x}",
            "post_admission": f"{_u64(raw, 0x68):#x}",
            "post_wait": f"{_u64(raw, 0x70):#x}",
        }
        analysis["handler_entry"] = _u32(raw, 0x44) == 0xA0A0A0A0
        analysis["handler_scan_complete"] = _u32(raw, 0x48) == 0xB0B0B0B0
        analysis["handler_chained"] = _u32(raw, 0x4C) == 0xC0C0C0C0
        analysis["snapshot"] = _snapshot_summary(raw)
        if analysis["mma_completed"]:
            analysis["conclusion"] = (
                "MMA completed; no late boundary fault observed in this sample")
        elif analysis["handler_entry"]:
            analysis["conclusion"] = (
                "fault path entered the custom handler; inspect snapshot")
        else:
            analysis["conclusion"] = (
                "kernel faulted before completion but no custom-handler marker "
                "was observed")
    return analysis


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--output", type=Path)
    ns = ap.parse_args()
    analyses = []
    for path in sorted(ns.data_dir.glob("*.json")):
        if path.name == "analysis.json":
            continue
        record = json.loads(path.read_text())
        if record.get("schema") != "tcgen05-fault-snapshot/v1":
            continue
        item = analyze_record(record)
        item["path"] = str(path)
        analyses.append(item)
    output = ns.output or ns.data_dir / "analysis.json"
    output.write_text(json.dumps(analyses, indent=2) + "\n")
    for item in analyses:
        print(
            f"{item['mode']}: {item.get('conclusion', 'unknown')} "
            f"(error={item.get('cuda_error')})")
    print(f"saved {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

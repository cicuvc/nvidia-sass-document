"""Check sharing between independent select/LOP3 streams on two GB202 warps."""

import argparse
import ctypes
import gzip
import json
import struct
import tempfile
from itertools import product
from pathlib import Path

from assembler.runner import _check
from probe_b200_raw_recheck import context, driver, module, per_lane_store
from probe_fixed_raw_mio_return import native_template
from probe_select_lop3 import (
    OPS,
    SEED,
    MASK,
    START,
    END,
    SETTLE,
    PROLOGUE,
    mov,
    operation,
    predicate,
    readback,
)


def program(p, q, length, other_warp):
    setup = PROLOGUE + [
        mov(24, SEED),
        mov(27, MASK),
        mov(80, 32),
        predicate("a", "P0"),
        "S2R R70, SR_TID.X;[5:7:{}:1:1]",
        "SHR R74, R70, 0x5;[7:7:{5}:8:1]",
        "ISETP.EQ.AND P1, PT, R74, RZ, PT;[7:7:{}:13:1]",
        f"ISETP.EQ.AND P2, PT, R74, {other_warp}, PT;[7:7:{{}}:13:1]",
        "BAR.SYNC 0;[7:7:{}:5:1]",
        "@P1 BRA #label(first);[7:7:{}:5:1]",
        "@!P2 BRA #label(done);[7:7:{}:5:1]",
    ]
    for label, op in (("second", q), ("first", p)):
        setup.extend([f"#def_label({label})", START, f"#def_label(loop_{label})"])
        setup += [
            operation(op, "a", 40 + i % 8, 24, "P0", 27, False) + ";[7:7:{}:1:1]"
            for i in range(length)
        ]
        setup += [
            f"IADD32I R80, PT, R80, -0x1;{SETTLE}",
            "ISETP.NE.AND P6, PT, R80, RZ, PT;[7:7:{}:13:1]",
            f"@P6 BRA #label(loop_{label});[7:7:{{}}:5:1]",
            END,
            "BRA #label(store);[7:7:{}:5:1]",
        ]
    return per_lane_store(setup + ["#def_label(store)"] + readback(40) + ["#def_label(done)"])


def measure(fn, p, q, second, reps):
    api = driver()
    size = 160 * 16
    buf, arg = ctypes.c_uint64(), ctypes.c_uint32(0)
    host = (ctypes.c_ubyte * size)()
    _check(api.cuMemAlloc_v2(ctypes.byref(buf), size))
    try:
        params = (ctypes.c_void_p * 2)(ctypes.addressof(buf), ctypes.addressof(arg))
        samples = []
        for i in range(reps + 1):
            ctypes.memset(host, 0xA5, size)
            _check(api.cuMemcpyHtoD_v2(buf, host, size))
            _check(api.cuLaunchKernel(fn, 1, 1, 1, 160, 1, 1, 0, None, params, None))
            _check(api.cuCtxSynchronize())
            _check(api.cuMemcpyDtoH_v2(host, buf, size))
            windows = []
            for w in range(5):
                lanes = set(
                    struct.unpack_from("<4I", host, (32 * w + lane) * 16) for lane in range(32)
                )
                assert len(lanes) == 1
                v, start, end, guard = lanes.pop()
                assert guard == 0xA5A5A5A5
                if w in (0, second):
                    op = q if w == second else p
                    assert v == (SEED ^ MASK if op == "LOP3" else SEED)
                    windows.append((start, end))
                else:
                    assert v == start == end == guard
            (a, b), (c, d) = windows
            # Bring both mid-launch clocks onto one timeline across wraparound.
            offset = ((c - a + 2**31) % 2**32) - 2**31
            e, f = (b - a) % 2**32, offset + (d - c) % 2**32
            wall = max(e, f) - min(0, offset)
            overlap = max(0, min(e, f) - max(0, offset))
            assert 0 < wall < 10000000
            if i:
                samples.append([wall, overlap, e, f - offset])
        return samples
    finally:
        _check(api.cuMemFree_v2(buf))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        shell = native_template(Path(tmp), "/usr/local/cuda-13.4/bin/ptxas", padding_stores=256)
    rows = []
    with context():
        for p, q in product(OPS, repeat=2):
            for w in (1, 4):
                for n in (64, 128):
                    with module(shell, program(p, q, n, w)) as fn:
                        rows.append(
                            dict(p=p, q=q, second=w, length=n, samples=measure(fn, p, q, w, 8))
                        )
    args.output.write_bytes(
        gzip.compress(
            json.dumps(
                dict(
                    loops=32, fields=["wall", "overlap", "warp0_clocks", "second_clocks"], rows=rows
                )
            ).encode(),
            mtime=0,
        )
    )


if __name__ == "__main__":
    main()

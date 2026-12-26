#!/usr/bin/env python3
"""Rewrite a user-constant buffer while a hand-built LDC kernel is running.

The kernel:
  1. loads four words with explicit LDC.64 from c[0x3], stores them, sets ready;
  2. spins on a global go flag;
  3. optionally executes a CCTL invalidate variant;
  4. reloads the same words with LDC.64 and stores them, then sets done.

The host waits for ready, writes new bytes through the cuModuleGetGlobal VA,
sets go, and waits for done.  Controls are explicit: auto_schedule is never
used.
"""
import argparse
import ctypes
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from assembler import assemble, CudaModule  # noqa: E402
from assembler.runner import _cuda, _check  # noqa: E402


INITIAL = (0x11111111, 0x22222222, 0x33333333, 0x44444444)
UPDATED = (0xDEADBEEF, 0xCAFEBABE, 0x13579BDF, 0x2468ACE0)
VALIDATE = {
    "none": "",
    "c": "    CCTL.C.IVALL;[7:7:{}:5:1]\n",
    "u": "    CCTL.U.IVALL;[7:7:{}:5:1]\n",
    "d": "    CCTL.IVALL;[7:7:{}:5:1]\n",
}
EXPECTED_VERDICT = {
    "none": "STALE",
    "c": "FRESH",
    "u": "STALE",
    "d": "STALE",
}


def kernel_source(invalidate):
    delay = "".join("    NOP;[7:7:{}:8:0]\n" for _ in range(32))
    return f"""#fn probe(out<8>, ctl<8>) {{
    LDCU.64 {{UR4,UR5}}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{{}}:1:0]
    LDC.64 {{R6,R7}}, #param(out);[1:7:{{}}:1:0]
    LDC.64 {{R2,R3}}, #param(ctl);[2:7:{{}}:1:0]
    LDC.64 {{R8,R9}}, c[0x3][RZ];[3:7:{{}}:1:0]
    LDC.64 {{R10,R11}}, c[0x3][RZ+0x8];[4:7:{{}}:1:0]
    STG.E.64.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}+0x0], {{R8,R9}};[7:7:{{0,1,3}}:8:0]
    STG.E.64.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}+0x8], {{R10,R11}};[7:7:{{0,1,4}}:8:0]
    MOV R12, 1;[7:7:{{}}:5:1]
    STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R2,R3}}+0x0], R12;[7:7:{{0,2}}:8:0]
#def_label(wait_go)
    LDG.E.STRONG.GPU R12, desc[{{UR4,UR5}}][{{R2,R3}}+0x4];[5:7:{{0,2}}:8:0]
    ISETP.EQ.AND P0, PT, R12, RZ, PT;[7:7:{{5}}:13:1]
    @P0 BRA #label(wait_go);[7:7:{{}}:6:1]
{invalidate}{delay}    LDC.64 {{R14,R15}}, c[0x3][RZ];[3:7:{{}}:1:0]
    LDC.64 {{R16,R17}}, c[0x3][RZ+0x8];[4:7:{{}}:1:0]
    STG.E.64.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}+0x10], {{R14,R15}};[7:7:{{0,1,3}}:8:0]
    STG.E.64.STRONG.GPU desc[{{UR4,UR5}}][{{R6,R7}}+0x18], {{R16,R17}};[7:7:{{0,1,4}}:8:0]
    MOV R18, 1;[7:7:{{}}:5:1]
    STG.E.STRONG.GPU desc[{{UR4,UR5}}][{{R2,R3}}+0x8], R18;[7:7:{{0,2}}:8:0]
    EXIT;[7:7:{{}}:5:0]
}}"""


def bind_driver():
    lib = _cuda()
    lib.cuModuleGetGlobal.argtypes = [
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_void_p,
        ctypes.c_char_p,
    ]
    lib.cuModuleGetGlobal.restype = ctypes.c_int
    lib.cuMemcpyDtoHAsync.argtypes = [
        ctypes.c_void_p, ctypes.c_uint64, ctypes.c_size_t, ctypes.c_void_p]
    lib.cuMemcpyDtoHAsync.restype = ctypes.c_int
    lib.cuMemcpyHtoDAsync.argtypes = [
        ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    lib.cuMemcpyHtoDAsync.restype = ctypes.c_int
    return lib


def module_global(mod, name):
    lib = bind_driver()
    ptr = ctypes.c_uint64()
    size = ctypes.c_size_t()
    _check(lib.cuModuleGetGlobal(
        ctypes.byref(ptr), ctypes.byref(size), mod._mod, name.encode()))
    return ptr.value, size.value


def async_d2h_u32(lib, devptr, hostptr, stream):
    _check(lib.cuMemcpyDtoHAsync(
        ctypes.c_void_p(hostptr), ctypes.c_uint64(devptr), 4,
        ctypes.c_void_p(stream)))
    CudaModule.stream_sync(stream)
    return ctypes.c_uint32.from_address(hostptr).value


def wait_flag(lib, devptr, hostptr, stream, kernel_stream, want,
              timeout_s):
    deadline = time.monotonic() + timeout_s
    while True:
        value = async_d2h_u32(lib, devptr, hostptr, stream)
        if value == want:
            return
        if CudaModule.stream_query(kernel_stream):
            raise RuntimeError(
                f"kernel exited before flag {want} "
                f"(last value {value:#x})")
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"timeout waiting for flag {want}, last value {value:#x}")
        time.sleep(0.0005)


def async_for_control(lib, devptr, hostptr, size, stream):
    _check(lib.cuMemcpyHtoDAsync(
        ctypes.c_uint64(devptr), ctypes.c_void_p(hostptr), size,
        ctypes.c_void_p(stream)))


def run_mode(mode, timeout_s=5.0):
    invalidation = VALIDATE[mode]
    initial = struct.pack("<4I", *INITIAL)
    cubin = assemble(
        kernel_source(invalidation),
        check_deps=True,
        strict_deps=True,
        user_constants={"alias_const": initial},
    )

    mod = CudaModule(cubin)
    uc, uc_size = module_global(mod, "alias_const")
    if uc_size != 16:
        raise RuntimeError(f"alias_const size is {uc_size}, expected 16")

    return exchange(mod, uc, mode, timeout_s)


def exchange(mod, uc, mode, timeout_s, extra_args=(), threads=1):
    """Overwrite 16 bytes at uc between the probe's ready and go flags."""
    lib = bind_driver()
    updated = struct.pack("<4I", *UPDATED)
    out = mod.devmem_alloc(64)
    ctl = mod.devmem_alloc(64)
    mod.device_write(out, bytes(64))
    mod.device_write(ctl, bytes(64))

    host = mod.hostmem_alloc(64)
    ctypes.memset(host, 0, 64)
    ctypes.memmove(host + 16, updated, 16)
    ctypes.c_uint32.from_address(host + 32).value = 1

    ctrl_stream = CudaModule.stream_create()
    kernel_stream = CudaModule.stream_create()
    launched = False
    try:
        mod.launch("probe", grid=(1,), block=(threads,),
                   args=[out, ctl, *extra_args], stream=kernel_stream)
        launched = True
        wait_flag(lib, ctl + 0, host, ctrl_stream, kernel_stream, 1,
                  timeout_s)

        # Same control stream: complete the symbol rewrite before publishing go.
        async_for_control(lib, uc, host + 16, 16, ctrl_stream)
        async_for_control(lib, ctl + 4, host + 32, 4, ctrl_stream)
        CudaModule.stream_sync(ctrl_stream)

        wait_flag(lib, ctl + 8, host, ctrl_stream, kernel_stream, 1,
                  timeout_s)
        CudaModule.stream_sync(kernel_stream)
        got = struct.unpack("<8I", mod.device_read(out, 32))
        direct = struct.unpack("<4I", mod.device_read(uc, 16))
        return {
            "mode": mode,
            "uc": uc,
            "before": got[:4],
            "after": got[4:],
            "direct": direct,
        }
    finally:
        if launched:
            # Release a stuck probe before destroying module-local resources.
            try:
                async_for_control(lib, ctl + 4, host + 32, 4, ctrl_stream)
                CudaModule.stream_sync(ctrl_stream)
                CudaModule.stream_sync(kernel_stream)
            except RuntimeError:
                pass
        try:
            CudaModule.stream_destroy(ctrl_stream)
            CudaModule.stream_destroy(kernel_stream)
        except RuntimeError:
            pass
        mod.hostmem_free(host)
        mod.devmem_free(out)
        mod.devmem_free(ctl)


def classify(row, expected_before=INITIAL):
    if row["before"] != expected_before:
        return "BAD-BEFORE"
    if row["direct"] != UPDATED:
        return "BAD-DIRECT"
    if row["after"] == UPDATED:
        return "FRESH"
    if row["after"] == INITIAL:
        return "STALE"
    return "BAD-AFTER"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--modes", default="none,c,u,d",
                    help="comma-separated subset of none,c,u,d")
    ap.add_argument("--timeout", type=float, default=5.0)
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args()
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    bad = {m for m in modes if m not in VALIDATE}
    if bad:
        ap.error(f"unknown modes: {sorted(bad)}")
    if args.repeat < 1:
        ap.error("--repeat must be positive")

    ok = True
    for iteration in range(args.repeat):
        for mode in modes:
            row = run_mode(mode, args.timeout)
            verdict = classify(row)
            expected = EXPECTED_VERDICT[mode]
            print(
                f"iter={iteration} mode={mode:4s} uc={row['uc']:#x} "
                f"before={[hex(v) for v in row['before']]} "
                f"after={[hex(v) for v in row['after']]} "
                f"direct={[hex(v) for v in row['direct']]} "
                f"{verdict} expected={expected}")
            if verdict != expected:
                ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

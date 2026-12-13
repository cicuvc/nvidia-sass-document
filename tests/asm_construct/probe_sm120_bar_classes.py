"""Locate BAR stalls by PC with sm120 two-warp kernels and Nsight Compute.

Emit cubins as an ordinary user. Run the same ordered list once with PC
sampling, once with pipe counters. See notes/sm120/mem_scbd_zh.md.
"""

import argparse
import csv
from pathlib import Path
from statistics import median
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule, assemble_kernel, import_sass
from tools.sm120_mem_scbd import rows
import probe_udp_arithmetic as udp


def ops():
    for op in udp.OPS:
        yield op, udp.inst(op, 0), 7, 7
    for k, v in {
        "umov_ur4": "UMOV UR12, UR4",
        "umov_copy": "UMOV UR12, UR8",
        "umov_urz": "UMOV UR12, URZ",
        "umov_imm": "UMOV UR12, 4",
        "umov_64": "UMOV.64 {UR12,UR13}, {UR4,UR5}",
        "umov_imm64": "UMOV.64 {UR12,UR13}, 0x0000002800000028",
        "umov_off": "@!UPT UMOV UR12, UR4",
        "uiadd3_copy": "UIADD3 UR12, UR8, URZ, URZ",
        "uiadd3_off": "@!UPT UIADD3 UR12, UR8, URZ, URZ",
        "ulepc": "ULEPC {UR12,UR13}",
        "ulepc_imm": "ULEPC {UR12,UR13}, 0x40",
        "voteu": "VOTEU.ANY UP0, P0",
        "vote": "VOTE.ANY R14, PT, P0",
        "elect": "ELECT P3, URZ, PT",
        "lepc": "LEPC {R14,R15}",
        "rpcmov": "RPCMOV.32 R14, Rpc.LO",
        "r2ur": "R2UR UR12, R3",
        "cs2ur": "CS2UR {UR12,UR13}, SR_CLOCKLO",
        "cs2r": "CS2R {R14,R15}, SR_CLOCKLO",
        "nop": "NOP",
        "nop_off": "@!PT NOP",
        "mov": "MOV R14, R3",
        "mov_ur": "MOV R14, UR4",
        "mov64iur": "MOV64IUR {R14,R15}, 0x12345678",
        "mov_off": "@!PT MOV R14, R3",
        "mov32i": "MOV32I R14, 0x12345678",
        "mov64": "MOV.64 {R14,R15}, {R6,R7}",
        "imad": "IMAD R14, R3, R3, R3",
        "iadd3": "IADD3 R14, R3, R3, RZ",
        "ffma": "FFMA R14, R3, R3, R3",
        "hfma2": "HFMA2 R14, R3, R3, R3",
        "hmma": "HMMA.16816.F32.BF16 {R20,R21,R22,R23}, {R4,R5,R6,R7}, {R8,R9}, {RZ,RZ,RZ,RZ}",
        "warp": "WARPSYNC.ALL",
        "depbar": "DEPBAR.LE SB0, 0x0",
        "membar": "MEMBAR.ALL.CTA",
        "bra_off": "@!PT BRA #label(after)",
    }.items():
        yield k, v, 7, 7
    for k, v in {
        "s2r": "S2R R14, SR_TID.X",
        "s2ur": "S2UR UR12, SR_CTAID.X",
        "s2r_clock": "S2R R14, SR_CLOCKLO",
        "s2ur_clock": "S2UR UR12, SR_CLOCKLO",
        "mufu": "MUFU.RCP R14, R3",
        "mufu_off": "@!PT MUFU.RCP R14, R3",
        "shfl": "SHFL.IDX PT, R14, R3, RZ, 0x1f",
        "flo": "FLO.U32 R14, R3",
        "ldc": "LDC R14, #spec_const(SLOT_DEFAULT_CDESC)",
        "ldcu": "LDCU UR12, #spec_const(SLOT_DEFAULT_CDESC)",
        "dfma": "DFMA {R14,R15}, {R6,R7}, {R6,R7}, RZ",
        "lds": "LDS R14, [RZ]",
        "lds_off": "@!PT LDS R14, [RZ]",
        "fence": "FENCE.VIEW.ASYNC.S",
    }.items():
        yield k, v, 2, 7
    yield "flush", "UTMACMDFLUSH", 7, 2


def pc_source(op, defer, gap=10, eg=0, timed=False, direct=False):
    bar = "BAR.SYNC" + (".DEFER_BLOCKING" if defer else "")
    delay = " NOP;[7:7:{}:10:0]\n" * 96
    params = "out<8>" if timed else ""
    start = (
        """ CS2R {R24,R25}, SR_CLOCKLO;[7:7:{}:5:0]
"""
        if timed
        else ""
    )
    end = (
        """ LDC.64 {R28,R29}, #param(out);[3:7:{}:4:0]
 IMAD.WIDE.U32 {R28,R29}, R2, 0x10, {R28,R29};[7:7:{2,3}:8:0]
 MOV R25, R10;[7:7:{}:5:0]
 MOV R26, R16;[7:7:{}:5:0]
 MOV R27, RZ;[7:7:{}:6:0]
 STG.E.128 desc[{UR4,UR5}][{R28,R29}], {R24,R25,R26,R27};[7:3:{}:5:0]
 EXIT;[7:7:{3}:5:0]
}"""
        if timed
        else """ IADD3 R3, R3, 1, RZ;[7:7:{2}:6:0]
 ISETP.LT.AND P1, PT, R3, 512, PT;[7:7:{}:13:1]
 @P1 BRA #label(loop);[7:7:{}:6:0]
 EXIT;[7:7:{}:5:0]
}"""
    )
    return (
        f"#fn bar_pc({params}) {{"
        + """
 #pragma SHARED(1024)
 LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:5:0]
 UMOV.64 {UR10,UR11}, 0x0000002800000028;[7:7:{}:8:0]
 UMOV UR9, 1;[7:7:{}:8:0]
 MOV.64 {R4,R5}, {RZ,RZ};[7:7:{}:8:0]
 MOV.64 {R6,R7}, {RZ,RZ};[7:7:{}:8:0]
 MOV.64 {R8,R9}, {RZ,RZ};[7:7:{}:8:0]
 S2R R2, SR_TID.X;[2:7:{}:5:0]
 UMOV UR8, 42;[7:7:{}:8:0]
 MOV R3, 0;[7:7:{}:8:0]
 ISETP.LT.AND P0, PT, R2, 32, PT;[7:7:{1,2}:13:1]
 #def_label(loop)
 BAR.SYNC 0;[7:7:{}:10:0]
 @P0 BRA #label(test);[7:7:{}:6:0]
"""
        + delay
        + """ #def_label(test)
"""
        + start
        + f" {bar} 1;[7:7:{{}}:{gap}:{eg}]\n"
        + (" UMOV UR12, UR8;[7:7:{}:8:0]\n" if direct else "")
        + """ CS2R {R10,R11}, SR_CLOCKLO;[7:7:{}:8:0]
"""
        + f" {op}\n"
        + """ #def_label(after)
 CS2R {R16,R17}, SR_CLOCKLO;[7:7:{}:8:0]
 NOP;[7:7:{}:8:0]
"""
        + end
    )


def clocks(repeats):
    """Use the two clock reads as timestamps rather than PC sampling landmarks."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "name",
            "defer",
            "arrival",
            "before_x",
            "after_x",
            "early_before",
            "early_after",
            "samples",
        )
    )
    for name, instr, wr, rd in ops():
        for defer in (0, 1):
            text = pc_source(f"{instr};[{wr}:{rd}:{{}}:8:0]", defer, timed=True)
            writer.writerow((name, defer, *time_window(text, repeats)))


def time_window(text, repeats):
    module = CudaModule(assemble_kernel(text, strict_deps=True).code)
    out = module.devmem_alloc(1024)
    samples = []
    try:
        for _ in range(repeats):
            module.launch("bar_pc", block=(64,), args=[out])
            buf = module.device_read(out, 1024)
            start, before, after = struct.unpack_from("<3I", buf)
            (late,) = struct.unpack_from("<I", buf, 512)
            samples.append(tuple((t - start) & 0xFFFFFFFF for t in (late, before, after)))
    finally:
        module.devmem_free(out)
    return (
        *map(median, zip(*samples)),
        sum(b < a for a, b, _ in samples),
        sum(c < a for a, _, c in samples),
        repeats,
    )


def direct_umov(directory, repeats):
    """Put a UMOV immediately after BAR and another one after the first clock."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "clocks.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "stall",
                "eg",
                "arrival",
                "after_first",
                "after_second",
                "early_first",
                "early_second",
                "samples",
            )
        )
        for gap in range(1, 7):
            for eg in (0, 1):
                op = "UMOV UR14, UR9;[7:7:{}:8:0]"
                text = pc_source(op, 1, gap, eg, direct=True)
                result = assemble_kernel(text, strict_deps=True)
                (directory / f"direct_{gap}_{eg}.cubin").write_bytes(result.code)
                timed = pc_source(op, 1, gap, eg, timed=True, direct=True)
                writer.writerow((gap, eg, *time_window(timed, repeats)))


def emit_boundary(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, instr, wr, rd in ops():
        if name not in ("umov_copy", "uiadd3_copy"):
            continue
        for defer in (0, 1):
            for gap, eg in ((1, 0), (5, 0), (5, 1), (6, 0), (10, 0)):
                text = pc_source(f"{instr};[{wr}:{rd}:{{}}:8:0]", defer, gap, eg)
                result = assemble_kernel(text, strict_deps=True)
                (directory / f"{name}_{defer}_{gap}_{eg}.cubin").write_bytes(result.code)


def emit(directory):
    directory.mkdir(parents=True, exist_ok=True)
    emit_boundary(directory / "boundary")
    db = {row["form"]: row for row in rows()}
    with (directory / "cases.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "name",
                "defer",
                "x",
                "form",
                "mnemonic",
                "pipe",
                "instruction_type",
                "role",
                "kind",
                "wait",
                "pc",
            )
        )
        for name, instr, wr, rd in ops():
            for defer in (0, 1):
                text = pc_source(f"{instr};[{wr}:{rd}:{{}}:8:0]", defer)
                result = assemble_kernel(text, strict_deps=True)
                (bar,) = (
                    i for i, (lo, hi) in enumerate(result.encoded) if lo == 0x0040000000007B1D
                )
                pc = bar + 2
                form = import_sass(text).instructions[pc].variant["class"]
                r = db[form]
                writer.writerow(
                    (
                        name,
                        defer,
                        instr,
                        form,
                        r["mnemonic"],
                        r["pipe"],
                        r["instruction_type"],
                        r["role"],
                        r["kind"],
                        r["wait"],
                        hex(pc * 16),
                    )
                )
                (directory / f"{name}_{defer}.cubin").write_bytes(result.code)


def launch(cubins):
    for file in cubins:
        module = CudaModule(file.read_bytes())
        module.launch("bar_pc", grid=(512,), block=(64,))
        module.synchronize()


def pc_samples(path, direct=False):
    """Read one SASS table per kernel. Keep the PCs from BAR 1 to the sentinel NOP."""
    with path.open() as f:
        for row in csv.reader(f):
            if row and row[0] == "Address":
                if row[2] != "smsp__pcsamp_warps_issue_stalled_barrier":
                    raise ValueError("expected barrier samples in column 3")
                base = None
                continue
            if not row or not row[0].startswith("0x"):
                continue
            pc = int(row[0], 16)
            if base is None:
                base = pc
                window = []
            if row[1].strip() in ("BAR.SYNC 0x1", "BAR.SYNC.DEFER_BLOCKING 0x1"):
                window.append(row)
            elif 0 < len(window) < 5 + direct:
                window.append(row)
                if len(window) == 5 + direct:
                    if (
                        "CS2R" not in window[-4][1]
                        or "CS2R" not in window[-2][1]
                        or window[-1][1].strip() != "NOP"
                    ):
                        raise ValueError("unexpected BAR window")
                    yield window, hex(int(window[2][0], 16) - base)


def summarize_direct(directory):
    with (directory / "clocks.csv").open() as stream:
        clocks = csv.DictReader(stream)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                *clocks.fieldnames,
                "bar",
                "first_umov",
                "first_clock",
                "second_umov",
                "second_clock",
                "nop",
            ]
        )
        for row, (window, _) in zip(
            clocks, pc_samples(directory / "samples.csv", direct=True), strict=True
        ):
            if "UMOV UR12" not in window[1][1] or "UMOV UR14" not in window[3][1]:
                raise ValueError("expected two independent UMOVs")
            writer.writerow([*row.values(), *[int(v[2]) for v in window]])


def counters(path):
    with path.open() as f:
        data = csv.reader(f)
        cols = next(row for row in data if row and row[0] == "ID")
        next(data)  # units
        for row in data:
            if row and row[0].isdigit():
                yield {
                    k.removeprefix("smsp__inst_executed_pipe_").removesuffix(".sum"): int(v)
                    for k, v in zip(cols, row)
                    if k.startswith("smsp__inst_executed_pipe_") and k.endswith(".sum")
                }


def summarize(directory):
    """Join NCU runs in LC_ALL=C filename order. No inference of X from PC samples."""
    with (directory / "cases.csv").open() as stream:
        cases = {r["name"] + "_" + r["defer"] + ".cubin": r for r in csv.DictReader(stream)}
    files = sorted(cases)
    fields = ("bar", "first_clock", "x", "second_clock", "nop")
    # Only DEFER_BLOCKING variants need re-profiling for pipe counts.
    deferred = [cases[f]["name"] for f in files if cases[f]["defer"] == "1"]
    counts = dict(zip(deferred, counters(directory / "counters.csv"), strict=True))
    if len(counts["nop"]) != 10:
        raise ValueError("expected all ten pipe counters")
    columns = [key for key in cases[files[0]] if key != "defer"]
    with (directory / "classes.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            columns
            + [d + "_" + x for d in ("sync", "defer") for x in fields]
            + ["pipe_delta", "delta"]
        )
        samples = {}
        for file, (window, pc) in zip(files, pc_samples(directory / "samples.csv"), strict=True):
            row = cases[file]
            if row["pc"] != pc or ("DEFER_BLOCKING" in window[0][1]) != bool(int(row["defer"])):
                raise ValueError(f"kernel order mismatch for {file}")
            samples[row["name"], row["defer"]] = [int(v[2]) for v in window]
        for name in deferred:
            row = cases[name + "_1.cubin"]
            delta = {
                k: v - counts["nop"][k] for k, v in counts[name].items() if v != counts["nop"][k]
            }
            writer.writerow(
                [row[k] for k in columns]
                + samples[name, "0"]
                + samples[name, "1"]
                + ["+".join(delta) or "-", "+".join(map(str, delta.values())) or 0]
            )
    boundary = directory / "boundary"
    with (directory / "boundary.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            ["name", "defer", "stall", "eg"]
            + [k + "_" + x for k in ("barrier", "no_inst") for x in fields]
        )
        for path, (window, _) in zip(
            sorted(boundary.glob("*.cubin")), pc_samples(boundary / "samples.csv"), strict=True
        ):
            name, d, gap, eg = path.stem.rsplit("_", 3)
            if ("DEFER_BLOCKING" in window[0][1]) != bool(int(d)) or name.split("_")[
                0
            ].upper() not in window[2][1]:
                raise ValueError(f"kernel order mismatch for {path}")
            writer.writerow([name, d, gap, eg] + [int(v[i]) for i in (2, 3) for v in window])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--direct-umov", type=Path, help="time adjacent UMOV and emit NCU kernels")
    group.add_argument(
        "--summarize-direct", type=Path, help="join adjacent UMOV clocks and NCU samples"
    )
    group.add_argument("--emit", type=Path)
    group.add_argument("--launch", type=Path, nargs="+")
    group.add_argument("--summarize", type=Path)
    group.add_argument("--clocks", type=int, metavar="REPEATS")
    args = parser.parse_args()
    if args.clocks is not None:
        if args.clocks < 1:
            parser.error("expected positive repeats")
        clocks(args.clocks)
    elif args.direct_umov:
        direct_umov(args.direct_umov, 256)
    elif args.summarize_direct:
        summarize_direct(args.summarize_direct)
    elif args.emit:
        emit(args.emit)
    elif args.summarize:
        summarize(args.summarize)
    else:
        launch(args.launch)

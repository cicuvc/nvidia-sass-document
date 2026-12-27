"""Hopper BGMMA and BMMA issue and completion timing, one resident CTA."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import assemble  # noqa: E402


def regs(first, count):
    return "{" + ",".join(f"R{i}" for i in range(first, first + count)) + "}"


def source(mode, n, count, groups, stall=4, chains=1):
    # One 32B record per thread. Global elapsed time uses the slowest warp.
    bm = mode == "bm"
    lines = ["#fn radix(out<8>) {", "#pragma MAXREG_COUNT(132)", "#pragma SHARED(8192)"]

    def emit(inst, sch="7:7:{}:5:1"):
        lines.append(f"    {inst};[{sch}]")

    emit("LDC.64 {R2,R3}, #param(out)", "0:7:{}:5:1")
    emit("S2R R4, SR_TID.X", "2:7:{}:5:1")
    emit("IMAD.WIDE.U32 {R6,R7}, R4, 0x20, {R2,R3}", "7:7:{0,2}:5:1")
    for i in range(24, 24 + max(n // 4 if mode.startswith("sr") else 6, 6)):
        emit(f"MOV32I R{i}, 0xffffffff")
    if not bm:
        # Fill 4 KiB starting at 0x400. Only the first warpgroup writes.
        emit("ISETP.LT.U32.AND P0, PT, R4, 0x80, PT", "7:7:{}:13:1")
        emit("SHF.L.U32 R5, R4, 0x4, RZ")
        for addr in (0x400, 0xC00):
            emit(f"@P0 STS.128 [R5+{addr}], {{R24,R25,R26,R27}}")
        rows = 64 if mode.startswith("sr") else n
        lbo = 0 if mode.endswith("z") else rows
        sbo = 0 if mode.endswith("zz") else 8
        for i, value in enumerate([0x40 | (lbo << 16), sbo] * 2):
            emit(f"UMOV UR{4 + i}, {value}")
    emit("BAR.SYNC 0")
    if not bm:
        emit("WARPGROUP.ARRIVE")
    emit("CS2R {R8,R9}, SR_CLOCKLO", "7:7:{}:5:0")
    for j in range(count):
        dst = regs(64 + j % chains * 4, n // 2)
        c = f"{dst}, UPT" if j >= chains else "RZ, !UPT"
        if bm:
            inst = (
                f"BMMA.168256.AND.POPC {dst}, {regs(24, 4)}.ROW, {regs(28, 2)}.COL, {c}"
            )
        else:
            operands = (
                f"gdesc[UR4], {regs(24, n // 4)}"
                if mode.startswith("sr")
                else f"{regs(24, 4)}, gdesc[UR4]"
            )
            inst = f"BGMMA.64x{n}x256.AND.POPC {dst}, {operands}, {c}"
            if j == count - 1:
                inst += ", gsb0"
        emit(inst, f"7:7:{{}}:{stall}:0")
    emit("CS2R {R10,R11}, SR_CLOCKLO", "7:7:{}:5:0")
    if bm:
        for _ in range(16):
            emit("NOP")
    else:
        emit("WARPGROUP.DEPBAR.LE gsb0, 0x0")
    emit("CS2R {R12,R13}, SR_CLOCKLO", "7:7:{}:5:0")
    emit("MOV R14, R64")
    emit(f"MOV R15, R{63 + n // 2 + (chains - 1) * 4}")
    emit("STG.E.128.STRONG.GPU [{R6,R7}], {R8,R9,R10,R11}", "7:3:{}:8:0")
    emit("STG.E.128.STRONG.GPU [{R6,R7}+16], {R12,R13,R14,R15}", "7:3:{}:8:0")
    emit("EXIT", "7:7:{}:5:0")
    return "\n".join(lines + ["}"])


def timings(path, sweep=False):
    path.mkdir(exist_ok=True, parents=True)
    if sweep:
        for groups in (1, 2):
            for stall, chains in [
                (i, 1) for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
            ] + [(1, i) for i in (2, 4, 8)]:
                for count in (16, 64, 128):
                    label = f"bm{chains}_{stall}_{groups}_{count}"
                    src = source("bm", 8, count, groups, stall, chains)
                    cubin = assemble(src, arch="sm90")
                    (path / (label + ".cubin")).write_bytes(cubin)
                    threads = 128 * groups
                    yield label, cubin, "_Z5radix", threads, [bytes(threads * 32)], 12
        return
    for mode, shapes in [
        ("rs", [8, 16, 32, 64, 128]),
        ("rsz", [8, 64]),
        ("sr", [8, 16, 32, 64, 128]),
        ("srz", [32, 64]),
        ("srzz", [32, 64]),
        ("bm", [8]),
    ]:
        for n in shapes:
            for groups in [1, 2]:
                for count in [1, 16, 64, 128]:
                    if count == 1 and groups == 2:
                        continue
                    label = f"{mode}_{n}_{groups}_{count}"
                    src = source(mode, n, count, groups, 2 if mode == "bm" else 4)
                    cubin = assemble(src, arch="sm90")
                    (path / (label + ".cubin")).write_bytes(cubin)
                    threads = 128 * groups
                    yield label, cubin, "_Z5radix", threads, [bytes(threads * 32)], 12


def encoded_source(mode, n, width, count, groups):
    # Start after initializing resident keys and a shared template that counts
    # every one-hot symbol. Repeat encode, issue, and wait before reusing B.
    words = n // 4 if mode.startswith("sr") else 4
    head, tail = source(mode, n, 1, groups).split("    CS2R {R8,R9}")
    mma = next(x for x in tail.splitlines() if "BGMMA." in x)
    suffix = tail[tail.index("    CS2R {R10,R11}") :]
    lines = [head]

    def emit(op, sch="7:7:{}:1:0"):
        lines.append(f"    {op};[{sch}]")

    for i in range(words * (2 if width == 8 else 1)):
        emit(f"MOV32I R{96 + i}, {hex((0x39BCFE21 * (i + 1)) & 0xFFFFFFFF)}")
    emit("MOV32I R16, " + ("0x8040201" if width == 8 else "0x10001"))
    emit("BAR.SYNC 0", "7:7:{}:5:1")
    emit("CS2R {R8,R9}, SR_CLOCKLO", "7:7:{}:5:0")
    for j in range(count):
        for b in range(0, words, 4):
            ops = []
            for i in range(b, b + 4):
                lo, hi = 40 + i % 4, 44 + i % 4
                if width == 8:
                    ops.append(
                        [
                            f"SHF.R.U32.HI R{lo}, RZ, 0xd, R{96 + 2 * i}",
                            f"SHF.R.U32.HI R{hi}, RZ, 0x9, R{97 + 2 * i}",
                            f"LOP3.LUT R{hi}, R{hi}, 0x700070, RZ, 0xc0",
                            f"LOP3.LUT R{lo}, R{hi}, 0x70007, R{lo}, 0xf8",
                            f"PRMT R{lo}, R{lo}, 0x4420, RZ",
                            f"PRMT R{24 + i}, R16, R{lo}, 0x80402010",
                        ]
                    )
                else:
                    ops.append(
                        [
                            f"SHF.R.U32.HI R{lo}, RZ, 0xc, R{96 + i}",
                            f"SHF.R.U32.HI R{hi}, RZ, 0x1c, R{96 + i}",
                            f"SHF.L.W.U32.HI R{lo}, R16, R{lo}, R16",
                            f"SHF.L.U32 R{hi}, R16, R{hi}, RZ",
                            f"PRMT R{24 + i}, R{lo}, 0x5410, R{hi}",
                        ]
                    )
            for row in zip(*ops):
                for inst in row:
                    emit(inst)
        emit("WARPGROUP.ARRIVE", "7:7:{}:5:1")
        lines.append(mma.replace("RZ, !UPT", regs(64, n // 2) + ", UPT") if j else mma)
        if j + 1 < count:
            emit("WARPGROUP.DEPBAR.LE gsb0, 0x0", "7:7:{}:5:1")
    return "\n".join(lines + [suffix])


def encoded(path):
    path.mkdir(exist_ok=True, parents=True)
    for mode, n, width in [
        ("rsz", 8, 8),
        ("srzz", 32, 8),
        ("srzz", 64, 8),
        ("srzz", 32, 16),
        ("srzz", 64, 16),
    ]:
        for groups in [1, 2, 3]:
            for count in [2, 8, 16]:
                label = f"{mode}w{width}_{n}_{groups}_{count}"
                src = encoded_source(mode, n, width, count, groups)
                cubin = assemble(src, arch="sm90")
                (path / (label + ".cubin")).write_bytes(cubin)
                threads = groups * 128
                yield label, cubin, "_Z5radix", threads, [bytes(threads * 32)], 12


def baseline(path):
    """Measure lane-distinct shared counters or repeated independent SCATTERs."""
    import struct
    from assembler import assemble_flat

    path.mkdir(exist_ok=True, parents=True)
    for op in ["add", "popc", "scatter"]:
        for stride in [1] if op == "scatter" else [1, 2, 4]:
            for g in [1, 2]:
                for count in [32, 128, 256]:
                    label = f"{op}_{stride}_{g}_{count}"
                    head, body = source("bm", 8, 1, g).split("    CS2R {R8,R9}")
                    end = body[body.index("    STG.E.128") :]
                    lines = [head]

                    def issue(inst, sch="7:7:{}:5:1"):
                        lines.append(f"    {inst};[{sch}]")

                    issue(f"IMAD.U32 R4, R4, {stride * 4}, RZ")
                    issue("IADD3 R4, R4, 0x400, RZ")
                    issue("UMOV UR4, 0x0")
                    issue("MOV32I R26, 0x1")
                    issue("STS [R4], RZ")
                    issue("BAR.SYNC 0")
                    issue("CS2R {R8,R9}, SR_CLOCKLO", "7:7:{}:5:0")
                    atom = "ATOMS.ADD RZ, [R4+UR4], R26;[7:0:{}:1:0]"
                    for i in range(count):
                        if op == "scatter":
                            issue(
                                f"SCATTER.THREAD.U8.U4_H0 R{64 + i % 16}, R24, R25, RZ, 3, 0xf",
                                "7:7:{}:1:0",
                            )
                        else:
                            lines.append("    " + atom)
                    issue("CS2R {R10,R11}, SR_CLOCKLO", "7:7:{}:5:0")
                    if op == "scatter":
                        issue("MOV R14, R64")
                        issue("MOV R15, R79")
                    else:
                        issue("BAR.SYNC 0", "7:7:{0}:5:1")
                        issue("LDS R14, [R4]", "1:7:{}:5:1")
                        issue("MOV R15, R14", "7:7:{1}:5:1")
                    issue("CS2R {R12,R13}, SR_CLOCKLO", "7:7:{}:5:0")
                    cub = assemble("\n".join(lines + [end]), arch="sm90")
                    if op == "popc":
                        # The matcher splits POPC.INC. Use the tested NVRTC word
                        # from notes/sm90/instr/atoms.md with the same schedule.
                        old = struct.pack("<QQ", *assemble_flat(atom, arch="sm90")[0])
                        new = struct.pack("<QQ", 0x0000000004FF7F8C, 0x0003E2000D800004)
                        assert cub.count(old) == count
                        cub = cub.replace(old, new)
                    (path / (label + ".cubin")).write_bytes(cub)
                    yield label, cub, "_Z5radix", 128 * g, [bytes(4096 * g)], 12


def cdf_source(mode, n, width, count, groups):
    """Replace the all-ones control with real threshold masks, dump all C."""
    bm = mode == "bm"
    src = encoded_source("rsz" if bm else mode, n, width, count, groups)
    # Same 16 keys per lane as RS for BMMA. B is two copies of the
    # byte threshold selected by the warp-local output column.
    head = src.split("    ISETP.LT.U32")[0]
    tail = src[src.index("    MOV32I R96,") :]

    def op(body):
        return f"    {body};[7:7:{{}}:5:1]\n"

    if bm:
        head += op("SHF.R.U32.HI R5, RZ, 0x2, R4")
    else:
        head += op("MOV R5, R4")
    head += op(f"LOP3.LUT R5, R5, {width - 1}, RZ, 0xc0")
    head += op("SHF.L.U32 R5, R24, R5, RZ")
    head += op(f"LOP3.LUT R5, R5, {hex((1 << width) - 1)}, RZ, 0xc0")
    head += op(f"IMAD.U32 R28, R5, {hex(0xFFFFFFFF // ((1 << width) - 1))}, RZ")
    for i in range(29, 32):
        head += op(f"MOV R{i}, R28")
    if not bm:
        head += op("SHF.L.U32 R5, R4, 0x4, RZ")
        head += f"    ISETP.LT.U32.AND P0, PT, R4, {8 if width == 8 else 64}, PT;[7:7:{{}}:13:1]\n"
        head += op("@P0 STS.128 [R5+0x400], {R28,R29,R30,R31}")
        for i, v in enumerate([0x40, 0 if width == 8 else 8] * 2):
            head += op(f"UMOV UR{4 + i}, {v}")
    if bm:
        tail = tail.replace("BGMMA.64x8x256.AND.POPC", "BMMA.168256.AND.POPC")
        tail = tail.replace(
            "{R24,R25,R26,R27}, gdesc[UR4]", "{R24,R25,R26,R27}.ROW, {R28,R29}.COL"
        )
        tail = tail.replace(", gsb0;[7:7:{}:4:0]", ";[7:7:{}:4:0]")
        tail = tail.replace(op("WARPGROUP.ARRIVE"), op("NOP"))
        tail = tail.replace(op("WARPGROUP.DEPBAR.LE gsb0, 0x0"), "")
        tail = tail.replace("    CS2R {R12,R13}", op("NOP") * 16 + "    CS2R {R12,R13}")
    body = (head + tail).split("    EXIT;")[0]
    # The timing STGs can still be reading R6:R7. Use a separate pair.
    body += op(f"IMAD.WIDE.U32 {{R18,R19}}, R4, {n * 2}, {{R2,R3}}")
    for i in range(0, n // 2, 4):
        body += f"    STG.E.128.STRONG.GPU [{{R18,R19}}+{hex(4096 * groups + 4 * i)}], {regs(64 + i, 4)};[7:3:{{}}:8:0]\n"
    return body + op("EXIT") + "}"


def cdf(path):
    path.mkdir(exist_ok=True, parents=True)
    for mode, n, width in [
        ("bm", 8, 8),
        ("rsz", 8, 8),
        ("srzz", 32, 8),
        ("srzz", 64, 8),
        ("srz", 32, 16),
        ("srz", 64, 16),
    ]:
        for groups in (1, 2):
            for count in (2, 8, 16):
                label = f"cdf{mode}w{width}_{n}_{groups}_{count}"
                src = cdf_source(mode, n, width, count, groups)
                cub = assemble(src, arch="sm90")
                (path / (label + ".cubin")).write_bytes(cub)
                yield (
                    label,
                    cub,
                    "_Z5radix",
                    128 * groups,
                    [bytes((32 + 2 * n) * 128 * groups)],
                    12,
                )


def cdf_reference(mode, n, g, count, width):
    """Per-lane constant keys. Each K stripe is repeated over four lanes."""
    sr = mode.startswith("cdfsr")
    keys = [
        ((0x39BCFE21 * (i + 1)) >> shift) & 65535
        for i in range(32)
        for shift in (0, 16)
    ]
    digits = [k * width // 65536 for k in keys]
    chunk = 32 // width
    for lane in range(128 * g):
        for j in range(n // 2):
            row = (lane % 32) // 4 + (j // 2 % 2) * 8
            col = (j // 4) * 8 + (lane % 4) * 2 + j % 2
            threshold = (row if sr else col) % width
            ix = (col // 8) * 2 if sr else row // 8
            iy = ix + 1 if sr else ix + 2
            values = (
                digits[chunk * ix : chunk * (ix + 1)]
                + digits[chunk * iy : chunk * (iy + 1)]
            )
            yield count * 4 * sum(d >= threshold for d in values)


def report(folder):
    """Validate snapshots and report SM throughput. Do not fit wrong results."""
    import statistics
    import struct

    results = json.loads((folder / "h100.json").read_text())
    print(folder, sorted({r.get("device", "no device") for r in results.values()}))
    series = {}
    for label, r in results.items():
        if "error" in r:
            print(label, r["error"].splitlines()[-1])
            continue
        raw = bytes.fromhex(r["output"])
        if (folder / label / "launch.json").exists():
            d = folder / label
            x, n = json.loads((d / "launch.json").read_text())["segments"][0]
            reference = (d / "expected.bin").read_bytes()[x : x + n]
            copies = [bytes.fromhex(s) for s in r["samples"]] or [raw]
            print(
                label,
                sum(s != reference for s in copies),
                "/",
                len(copies),
                "launches differ",
            )
            continue
        mode, shape, ng, k = label.split("_")
        g, count = int(ng), int(k)
        chains = int(mode[2:] or "1") if mode.startswith("bm") else 1
        width = int(mode.split("w")[1]) if "w" in mode else 1
        expected = 256 // width * count // chains
        if mode in ("add", "popc"):
            expected = count
        if mode == "scatter":
            expected = 0xFF000000
        pair = expected * 0x100000001
        # First and last accumulator registers per lane on the final run,
        # plus lane zero of every warp on all 12 runs.
        bad = sum(x != pair for _, _, _, x in struct.iter_unpack("<QQQQ", raw))
        misses = sum(any(w[3] != pair for w in rep) for rep in r["samples"])
        if mode.startswith("cdf"):
            cols = int(shape) // 2
            ref = list(cdf_reference(mode, int(shape), g, count, width))
            got = struct.unpack_from(f"<{len(ref)}I", raw, 4096 * g)
            bad = sum(a != b for a, b in zip(got, ref))

            def endpoints(t):
                return ref[t * cols] | (ref[(t + 1) * cols - 1] << 32)

            misses = sum(
                any(w[3] != endpoints(i * 32) for i, w in enumerate(rep))
                for rep in r["samples"]
            )
        if bad or misses:
            print(
                label,
                "REJECT",
                bad,
                "bad words or pairs last run,",
                misses,
                "launches at warp leaders",
            )
            continue
        if any(not (a < b <= c) for rep in r["samples"] for a, b, c, _ in rep):
            print(label, "REJECT non-monotone clocks")
            continue
        med = [
            statistics.median(
                max(w[i] for w in rep) - min(w[0] for w in rep)
                for rep in r["samples"][1:]
            )
            for i in (1, 2)
        ]
        series.setdefault((mode, int(shape), g), {})[count] = med
    for (mode, n, g), vals in series.items():
        encoded = "w" in mode
        lo, hi = (2, 16) if encoded else (16, 128)
        scalar = mode in ("add", "popc", "scatter")
        if scalar:
            lo, hi = 32, 256
        if lo not in vals or hi not in vals:
            continue
        slopes = [(vals[hi][i] - vals[lo][i]) / ((hi - lo) * g) for i in (0, 1)]
        units = 4 * n if mode.removeprefix("cdf").startswith("sr") else 64
        if scalar:
            units = 4
        if mode.endswith("w16"):
            units //= 2
        field = (
            "stride"
            if scalar
            else "stall"
            if mode.startswith("bm") and mode != "bm"
            else "N"
        )
        if mode.startswith("rs") and n != 8:
            units = None
        rate = f"cycles/32={slopes[1] / units:.4f}" if units else ""
        print(
            f"{mode:8} {field}={n:3} groups={g} issue={slopes[0]:7.2f} complete={slopes[1]:7.2f}",
            rate,
            "medians",
            sorted(vals.items()),
        )


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        report(Path(folder))

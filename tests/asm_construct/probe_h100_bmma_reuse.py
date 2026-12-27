"""SM90 BMMA operand reuse. Run with tools/modal_h100_radix.py --suite reuse."""

import json
from pathlib import Path
import statistics
import struct

from probe_h100_radix import assemble, regs, source, cdf_source, cdf_reference


def raw(kind, gap, mask, count):
    """Four accumulator chains. Keep register parity and operand values fixed."""
    head, tail = source("bm", 8, count, 1, 1, 4).split("    CS2R {R8,R9}")
    code = [head.split("    BAR.SYNC")[0]]
    for r in range(30, 64):
        code.append(f"MOV32I R{r}, 0xffffffff;[7:7:{{}}:2:0]")
    for r in range(80, 96):
        code.append(f"MOV32I R{r}, 0x3f800000;[7:7:{{}}:2:0]")
    code += ["BAR.SYNC 0;[7:7:{}:5:1]", "CS2R {R8,R9}, SR_CLOCKLO;[7:7:{}:5:0]"]
    for j in range(count):
        a = regs(24 if kind[0] == "f" else 24 + 4 * (j % 6), 4)
        b = regs(48 if kind[1] == "f" else 48 + 2 * (j % 8), 2)
        d = regs(64 + 4 * (j % 4), 4)
        c = "RZ, !UPT" if j < 4 else d + ", UPT"
        code.append(
            f"BMMA.168256.AND.POPC {d}, {a}.ROW, {b}.COL, {c};[7:7:{{}}:1:0:{mask}]"
        )
        for k in range(gap):
            x = 80 + (j * gap + k) % 12
            code.append(f"FFMA R{104 + k}, R{x}, R{x + 1}, R{x + 2};[7:7:{{}}:1:0]")
    code.append(tail[tail.index("    CS2R {R10,R11}") :])
    return "\n".join(code)


def cases(path):
    path.mkdir(parents=True, exist_ok=True)
    for kind in ("ff", "rf", "rr", "fr"):
        for gap in [0, 1, 2, 4] if kind != "fr" else [0, 2]:
            for mask in range(4):
                for count in (32, 128):
                    label = f"{kind}_{gap}_{mask}_1_{count}"
                    cub = assemble(raw(kind, gap, mask, count), arch="sm90")
                    (path / (label + ".cubin")).write_bytes(cub)
                    yield label, cub, "_Z5radix", 128, [bytes(4096)], 12
    for g in (1, 2):
        for mask in (0, 2, 8, 10):
            for count in (4, 16):
                src = cdf_source("bm", 8, 8, count, g)
                code = []
                for line in src.splitlines():
                    if "BMMA." in line and mask & 2:
                        line = line[:-1] + ":2]"
                    if "PRMT" in line and "0x80402010" in line and mask & 8:
                        line = line[:-1] + ":1]"
                    code.append(line)
                cub = assemble("\n".join(code), arch="sm90")
                label = f"cdf_0_{mask}_{g}_{count}"
                (path / (label + ".cubin")).write_bytes(cub)
                yield label, cub, "_Z5radix", 128 * g, [bytes(6144 * g)], 12


def scheduled(kind, mask, count, groups, gap=4):
    """Retain the original key stream and CDF. Move BMMA into the following
    tile's shifts, or encode four different tiles for a burst of four BMMAs.
    Burst uses four partial accumulators, merged outside the timing window.
    """
    import re

    lines = cdf_source("bm", 8, 8, 1, groups).splitlines()
    start = next(i for i, x in enumerate(lines) if "CS2R {R8,R9}" in x)
    end = next(i for i, x in enumerate(lines) if "CS2R {R10,R11}" in x)
    enc = lines[start + 1 : end - 2]
    assert len(enc) == 24 and "BMMA." in lines[end - 1]
    head = lines[: start + 1]
    tail = lines[end:]
    burst = kind == "burst"
    if burst or kind == "sweep":
        for i in range(8, 32):
            head.insert(
                -3,
                f"MOV32I R{96 + i}, {hex((0x39BCFE21 * (i + 1)) & 0xFFFFFFFF)};[7:7:{{}}:2:0]",
            )
    if kind == "sweep":
        for i in range(96, 128):
            head.insert(-2, f"IMAD.U32 R{i}, R4, 0x9e3779b9, R{i};[7:7:{{}}:5:1]")
    if burst:
        # Merge all four accumulator groups only after waiting for completion.
        at = next(i for i, x in enumerate(tail) if "MOV R14," in x)
        tail[at:at] = [
            f"IADD3 R{64 + i}, R{64 + i}, R{68 + i}, R{72 + i};[7:7:{{}}:5:1]"
            for i in range(4)
        ] + [
            f"IADD3 R{64 + i}, R{64 + i}, R{76 + i}, RZ;[7:7:{{}}:5:1]"
            for i in range(4)
        ]

    def tile(j):
        slot = j % 4 if burst else 0

        def remap(m):
            r = int(m.group(1))
            if r >= 96:
                r += 8 * (j % 4 if kind == "sweep" else slot)
            elif 24 <= r < 28:
                r = 48 + slot * 4 + r - 24
            return f"R{r}"

        return [re.sub(r"R(\d+)", remap, x) for x in enc]

    def mma(j):
        slot = j % 4 if burst else 0
        dst = regs(64 + slot * 4, 4)
        c = dst + ", UPT" if j >= (4 if burst else 1) else "RZ, !UPT"
        return f"BMMA.168256.AND.POPC {dst}, {regs(48 + slot * 4, 4)}.ROW, {regs(28, 2)}.COL, {c};[7:7:{{}}:1:0:{mask}]"

    if burst:
        for j in range(0, count, 4):
            for i in range(4):
                head.extend(tile(j + i))
            for i in range(4):
                head.append(mma(j + i))
    else:
        for j in range(count):
            e = tile(j)
            if j:
                e.insert(gap, mma(j - 1))
            head.extend(e)
        head.extend(["NOP;[7:7:{}:5:1]", mma(count - 1)])
    return "\n".join(head + tail)


def schedule_cases(path):
    path.mkdir(parents=True, exist_ok=True)
    for kind in ("pipe", "burst"):
        for g in (1, 2):
            for mask in (0, 2):
                for count in (4, 12, 20):
                    src = scheduled(kind, mask, count, g)
                    cub = assemble(src, arch="sm90")
                    label = f"{kind}_0_{mask}_{g}_{count}"
                    (path / (label + ".cubin")).write_bytes(cub)
                    yield label, cub, "_Z5radix", 128 * g, [bytes(6144 * g)], 12
    # Distinguish FFMA-specific interleaving from three-source IADD3 and one-source MOV.
    for kind in ("int", "copy"):
        for gap in (1, 2, 3, 4, 6, 8):
            for mask in (0, 2):
                for count in (32, 128):
                    src = raw("rf", gap, mask, count)
                    code = []
                    for line in src.splitlines():
                        if line.startswith("FFMA"):
                            if kind == "int":
                                line = line.replace("FFMA", "IADD3")
                            else:
                                line = (
                                    "MOV "
                                    + ",".join(line[5:].split(",")[:2])
                                    + ";[7:7:{}:1:0]"
                                )
                        code.append(line)
                    cub = assemble("\n".join(code), arch="sm90")
                    label = f"{kind}_{gap}_{mask}_1_{count}"
                    (path / (label + ".cubin")).write_bytes(cub)
                    yield label, cub, "_Z5radix", 128, [bytes(4096)], 12


def burst_reference(g, count):
    keys = [
        ((0x39BCFE21 * (i + 1)) >> shift) & 65535
        for i in range(32)
        for shift in (0, 16)
    ]
    for t in range(g * 128):
        for j in range(4):
            threshold = 2 * (t % 4) + j % 2
            yield (
                (count // 4)
                * 4
                * sum(
                    (key >> 13) >= threshold
                    for i, key in enumerate(keys)
                    if (i // 4) % 2 == j // 2
                )
            )


def sweep(path):
    path.mkdir(exist_ok=True, parents=True)
    for g in (1, 2):
        for gap in (4, 6, 8, 10, 12, 14, 16):
            for mask in (0, 2):
                for count in (4, 16):
                    src = scheduled("sweep", mask, count, g, gap)
                    label = f"sweep_{gap}_{mask}_{g}_{count}"
                    blob = assemble(src, arch="sm90")
                    (path / (label + ".cubin")).write_bytes(blob)
                    yield label, blob, "_Z5radix", 128 * g, [bytes(6144 * g)], 12


def sweep_reference(g, count):
    for t in range(g * 128):
        for j in range(4):
            threshold = 2 * (t % 4) + j % 2
            hits = 0
            for lane in range(t & ~3, (t & ~3) + 4):
                for i in range(32):
                    if (i // 2) % 2 != j // 2:
                        continue
                    key = 0x39BCFE21 * (i + 1) + lane * 0x9E3779B9
                    hits += int(((key >> 13) & 7) >= threshold) + int(
                        ((key >> 29) & 7) >= threshold
                    )
            yield (count // 4) * hits


def report(folder):
    results = json.loads((folder / "h100.json").read_text())
    print(folder, sorted({x.get("device", "error") for x in results.values()}))
    data = {}
    accepted = 0
    for key, r in results.items():
        if "error" in r:
            print(key, r["error"])
            continue
        kind, gap, mask, g, count = key.split("_")
        g, count, mask = int(g), int(count), int(mask)
        out = bytes.fromhex(r["output"])
        if kind in ("cdf", "pipe", "burst", "sweep"):
            ref = list(
                sweep_reference(g, count)
                if kind == "sweep"
                else burst_reference(g, count)
                if kind == "burst"
                else cdf_reference("cdfbmw8", 8, g, count, 8)
            )
            actual = struct.unpack_from(f"<{len(ref)}I", out, 4096 * g)
            if list(actual) != ref:
                print("REJECT full CDF", key)
                continue
            pairs = [x + (y << 32) for x, y in zip(ref[::4], ref[3::4])]
        else:
            pairs = [(count // 4) * 256 * 0x100000001] * (128 * g)
        if any(
            x != pairs[t]
            for t, (_, _, _, x) in enumerate(
                struct.iter_unpack("<QQQQ", out[: 4096 * g])
            )
        ) or any(
            not (a < b <= c and x == pairs[32 * i])
            for rep in r["samples"]
            for i, (a, b, c, x) in enumerate(rep)
        ):
            print("REJECT timing", key)
            continue
        accepted += 1
        med = statistics.median(
            max(w[2] for w in rep) - min(w[0] for w in rep) for rep in r["samples"][1:]
        )
        data.setdefault((kind, gap, g), {}).setdefault(mask, {})[count] = med
    print(f"{accepted}/{len(results)} accepted")
    for (kind, gap, g), table in data.items():
        print(f"{kind:6} gap={gap} groups={g}", end=" ")
        for mask, values in sorted(table.items()):
            if len(values) >= 2:
                lo, hi = min(values), max(values)
                cycles = (values[hi] - values[lo]) / ((hi - lo) * g)
                print(f"mask{mask}={cycles:.3f}", end=" ")
                if kind in ("cdf", "pipe", "burst", "sweep"):
                    print(f"({cycles / 64:.4f} cycles/32)", end=" ")
        print()


if __name__ == "__main__":
    import sys

    for folder in sys.argv[1:]:
        report(Path(folder))

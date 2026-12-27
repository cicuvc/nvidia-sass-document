"""Replay the SM90 register-B skew controls against H100 and H200 readbacks."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import lzma
from pathlib import Path
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from assembler import assemble  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, execute  # noqa: E402

DATA = ROOT / "notes/sm90/data/bgmma_sr/h100.json.xz"


@dataclass(frozen=True)
class Probe:
    stall: int = 8
    lag: int | None = None
    n: int = 64
    cut: int = 7
    invert: bool = False
    reverse: bool = False
    bar: bool = False
    req: bool = False
    nop: bool = False
    tail: bool = False
    pause_leader: bool = False
    again: bool = False

    @property
    def early(self):
        return self.stall < 6 and not (self.nop or self.pause_leader)

    def late(self, warp):
        return self.lag is not None and (warp == self.lag) != self.invert


def probes():
    yield "control", Probe()
    for w in range(4):
        yield f"lag{w}", Probe(lag=w)
    for w in (0, 1):
        yield f"only{w}", Probe(lag=w, invert=True)
    yield "bar", Probe(lag=2, bar=True)
    yield "post", Probe(lag=2, pause_leader=True)
    yield "reverse", Probe(lag=2, reverse=True)
    for s in (5, 6):
        for w in range(4):
            yield f"w{s}lag{w}", Probe(s, w)
        yield f"w{s}only0", Probe(s, 0, invert=True)
        yield f"w{s}req", Probe(s, 2, req=True)
        yield f"w{s}n32", Probe(s, 1, n=32)
        yield f"w{s}all", Probe(s, 3, cut=0)
        yield f"w{s}last", Probe(s, 2, cut=15)
        yield f"w{s}nop", Probe(s, 2, nop=True)
        yield f"w{s}tail", Probe(s, 2, tail=True)
    yield "w5bar", Probe(5, 2, bar=True)
    yield "w5reverse", Probe(5, 2, reverse=True)
    yield "w5only1", Probe(5, 1, invert=True)
    yield "w5noskew", Probe(5)


def two_groups():
    # Compare the leader and a follower of the second warpgroup. The last
    # probe consumes the same B again after waiting on the first result.
    yield "lag4", Probe(5, 4)
    yield "lag6", Probe(5, 6)
    yield "w6lag6", Probe(6, 6)
    yield "again", Probe(5, 6, again=True)


def registers(first, size):
    return "{" + ",".join(f"R{i}" for i in range(first, first + size)) + "}"


def source(p, *, load_b=False):
    """One CTA. Every B word has a known old and new value."""
    b = p.n // 4
    lines = ["#fn sr(out<8>) {", "#pragma MAXREG_COUNT(128)", "#pragma SHARED(3072)"]

    def emit(op, sched="7:7:{}:8:1"):
        lines.append(f"{op};[{sched}]")

    emit("LDC.64 {R2,R3}, #param(out)", "0:7:{}:5:1")
    emit("S2R R4, SR_TID.X", "2:7:{}:5:1")
    emit(f"IMAD.WIDE.U32 {{R6,R7}}, R4, {3 * p.n}, {{R2,R3}}", "7:7:{0,2}:8:1")
    emit("SHF.R.U32.HI R5, RZ, 0x5, R4")
    # The same eight threshold rows repeat across all 16-row bands.
    emit("LOP3.LUT R12, R4, 0x3f, RZ, 0xc0")
    emit("SHF.L.U32 R13, R12, 0x4, RZ")
    emit("IADD3 R13, R13, 0x400, RZ")
    emit("LOP3.LUT R14, R4, 7, RZ, 0xc0")
    emit("MOV32I R15, 0xffffffff")
    emit("SHF.L.U32 R15, R15, R14, RZ")
    emit("LOP3.LUT R15, R15, 0xff, RZ, 0xc0")
    emit("IMAD.U32 R32, R15, 0x1010101, RZ")
    for r in (33, 34, 35):
        emit(f"MOV R{r}, R32")
    emit("ISETP.LT.U32.AND P0, PT, R4, 8, PT", "7:7:{}:13:1")
    emit("@P0 STS.128 [R13], {R32,R33,R34,R35}", "7:1:{}:8:1")
    emit("MOV32I R36, 0x1010101", "7:7:{1}:8:1")
    emit("SHF.L.U32 R36, R36, R5, RZ")
    emit(f"ISETP.EQ.U32.AND P1, PT, R5, {p.lag or 0}, PT", "7:7:{}:13:1")
    emit("ISETP.EQ.U32.AND P2, PT, R5, 0, PT", "7:7:{}:13:1")
    emit("UMOV UR4, 0x40")
    emit("UMOV UR5, 0x0")
    for i in range(b):
        emit(f"MOV32I R{16 + i}, 0x80808080")
    emit("BAR.SYNC 0")
    if load_b:
        for i in range(0, b, 4):
            emit(f"LDG.E.128 {registers(16 + i, 4)}, [{{R6,R7}}+{4 * i:#x}]", "3:7:{}:8:1")
        emit("BAR.SYNC 0", "7:7:{3}:8:1" if p.bar else "7:7:{}:8:1")
    else:
        for i in range(b):
            if p.lag is not None and i == p.cut:
                emit(("@!P1" if p.invert else "@P1") + " NANOSLEEP 0x800")
            emit(f"MOV R{16 + (b - 1 - i if p.reverse else i)}, R36")
        if p.bar:
            emit("BAR.SYNC 0")
    req = "{3}" if p.req else "{}"
    emit("WARPGROUP.ARRIVE", f"7:7:{req}:{p.stall}:1")
    if p.pause_leader:
        emit("@P2 NANOSLEEP 0x2000")
    if p.nop:
        emit("NOP")
    mma = (f"BGMMA.64x{p.n}x256.AND.POPC {registers(64, 2*b)}, gdesc[UR4], "
           f"{registers(16, b)}, RZ, !UPT, gsb0")
    emit(mma, "7:7:{}:4:0")
    emit("WARPGROUP.DEPBAR.LE gsb0, 0x0")
    if p.again:
        emit("WARPGROUP.ARRIVE", "7:7:{}:6:1")
        emit(mma, "7:7:{}:4:0")
        emit("WARPGROUP.DEPBAR.LE gsb0, 0x0")
    if p.tail:
        for _ in range(24):
            emit("NOP")
    # Read back C and live B separately, including the register at the cut.
    words = [*range(64, 64 + 2*b, 4), *range(16, 16 + b, 4)]
    for plane, r in enumerate(words):
        emit(f"STG.E.128.STRONG.GPU [{{R6,R7}}+{16 * plane:#x}], {registers(r, 4)}",
             "7:3:{}:8:0")
    emit("EXIT", "7:7:{3}:5:1")
    return "\n".join(lines + ["}"]) + "\n"


def reference(p, stale, threads):
    # Each consecutive pair of B registers supplies two halves of K
    # for eight columns. Old bit 7 passes every threshold, new bit w
    # passes rows 0..w. Each half contributes sixteen one-hot bytes.
    b = p.n // 4
    values = []
    for tid in range(threads):
        w, lane = divmod(tid, 32)
        late = stale and p.early and not (p.bar or p.again) and p.late(w) and not p.late(w & ~3)
        for first in range(0, b, 2):
            start = b - first - 2 if p.reverse else first
            old = max(0, min(2, start + 2 - p.cut)) if late else 0
            values.extend([32 if lane // 4 <= w else 16 * old] * 4)
        values.extend([0x01010101 << w] * b)
    return struct.pack(f"<{len(values)}I", *values)


def prepare(directory, sass, expected, threads, initial=None):
    code = assemble(sass, arch="sm90", strict_deps=True)
    arena = Arena()
    ptr = arena.buffer(initial if initial is not None else b"\xdd" * len(expected), expected)
    desc = Launch(90, "_Z2sr", (1, 1, 1), (threads, 1, 1), (1, 1, 1), 0,
                  struct.pack("<Q", ptr.offset).hex(), arena.segments, len(arena.before))
    desc.save(directory, code, arena)
    (directory / "probe.sass").write_text(sass)
    return desc


def run(cli, directory, desc, mode, policy=None, extra=()):
    if policy:
        extra = [f"--hazards={policy}", "--issue-trace", *extra]
    data, report = execute(cli, desc, directory / "kernel.cubin", directory / "initial.bin",
                           mode, extra)
    assert not report.get("races"), directory.name
    return data, report.get("mechanism", {})


def check(cli, directory, p, measured, threads):
    clean = reference(p, False, threads)
    stale = reference(p, True, threads)
    desc = prepare(directory, source(p), clean, threads)
    for file, key in (("kernel.cubin", "cubin_sha256"), ("initial.bin", "initial_sha256")):
        assert hashlib.sha256((directory / file).read_bytes()).hexdigest() == measured[key]
    samples = measured["samples"]
    assert len(samples) == 2 and all(bytes.fromhex(x) == stale for x in samples), directory.name
    correct = (directory / "expected.bin").read_bytes()
    for mode in ("fast", "precise"):
        data, _ = run(cli, directory, desc, mode)
        assert data == correct, (directory.name, mode)
    for policy in ("report", "stale", "trap"):
        try:
            data, info = run(cli, directory, desc, "mechanism", policy)
        except RuntimeError as e:
            if policy != "trap" or not p.early or "RAW GMMA_SCOREBOARD" not in str(e):
                raise
            continue
        assert policy != "trap" or not p.early, directory.name
        expected = bytearray(correct)
        if policy == "stale":
            offset, length = desc.segments[0]
            expected[offset:offset + length] = stale
        assert data == expected, (directory.name, policy)
        count = threads // 128 if p.early else 0
        assert info["missed_waits"] == info["hazard_count"] == count, directory.name
        assert sorted(h["index"] for h in info["hazards"]) == list(range(count))
        for h in info["hazards"]:
            assert (h["kind"], h["file"]) == ("RAW", "GMMA_SCOREBOARD")
            assert h["warp"] == 4 * h["index"]
            assert h["ready"] == h["cycle"] + 1 and h["source_pc"] + 16 == h["pc"]
    return len(samples), int(stale != clean)


def check_load_delay(cli, directory):
    # CPU-only analogue of prepackedbar, with all old words defined.
    # The 4x128-bit LDGs reuse the first 64 bytes of each output slot.
    initial = bytearray(b"\xdd" * (128 * 192))
    for tid in range(128):
        word = 0x01010101 << (tid // 32)
        struct.pack_into("<16I", initial, tid * 192, *([word] * 16))
    # Here warp 2's last unperturbed return precedes the leader's read
    # by seven clocks. A same-clock return is visible, one later is not.
    cases = [(5, False, 7, 16), (5, False, 8, 12), (5, False, 40, 0),
             (5, True, 40, 0), (6, False, 40, 0)]
    for stall, wait, delay, cut in cases:
        p = Probe(stall, 2, cut=cut, bar=wait, req=True)
        desc = prepare(directory, source(p, load_b=True), reference(p, True, 128), 128, initial)
        data, info = run(cli, directory, desc, "mechanism", "stale", [f"--ldg-delay=0,2,{delay}"])
        assert data == (directory / "expected.bin").read_bytes(), (stall, wait, delay)
        assert info["hazard_count"] == int(p.early)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--emit", type=Path, help="also keep the measured replay cases")
    args = parser.parse_args()
    if args.emit:
        args.emit.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="bgmma-sr-") as tmp:
        root = args.emit or Path(tmp)
        suites = [(DATA, probes, 128), (DATA.with_name("h200.json.xz"), two_groups, 256)]
        for path, cases, threads in suites:
            evidence = json.loads(lzma.decompress(path.read_bytes()))
            measured = evidence["skew"]
            assert set(measured) == dict(cases()).keys()
            samples = torn = 0
            for name, p in cases():
                count, differs = check(args.cli, root / name, p, measured[name], threads)
                samples += count
                torn += differs
            print(f"{evidence['device']} matched {samples} SR BGMMA samples, "
                  f"{torn}/{len(measured)} controls read old B")
        check_load_delay(args.cli, Path(tmp) / "load-delay")
        print("CPU LDG delay and BAR wait placement OK")


if __name__ == "__main__":
    main()

"""Replay the bundled H100 SR cases or the original radix archive on CPU.

A delay is a witness, not a measurement. The fit uses the launch's issue
trace to try one cut per B producer and compares every word in each warp.
"""
import argparse
from collections import Counter
import hashlib
import json
import lzma
from pathlib import Path
import re
from shutil import copyfile
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from assembler import assemble  # noqa: E402
from semu.tests.bgmma_sr import DATA  # noqa: E402
from semu.tools.triton_replay import Launch, execute  # noqa: E402

ARCHIVE = DATA.with_name("radix_sr.tar.xz")
SR_SHA256 = "e21214df5732c8d8b11709a368cea979863efae7fcee0421555327074a1e381c"
ARRIVE = "WARPGROUP.ARRIVE;[7:7:{3}:5:1]"


def seed_residue(source):
    """One possible entry state, for CPU sensitivity analysis only.

    The prepacked kernels write R16:R19 with threshold masks before LDG.
    R20:R31 have no defined old values. Try the corresponding twelve words
    of the next warp, wrapping inside this one 128-thread CTA. These loads
    and their wait precede the first BAR, well before the tested LDGs.
    """
    seed = """IADD3 R50, R4, 0x20, RZ;[7:7:{}:8:1]
LOP3.LUT R50, R50, 0x7f, RZ, 0xc0;[7:7:{}:8:1]
IMAD.WIDE.U32 {R48,R49}, R50, 64, {R8,R9};[7:7:{}:8:1]
LDG.E.128 {R20,R21,R22,R23}, [{R48,R49}+0x10];[4:7:{}:8:1]
LDG.E.128 {R24,R25,R26,R27}, [{R48,R49}+0x20];[4:7:{}:8:1]
LDG.E.128 {R28,R29,R30,R31}, [{R48,R49}+0x30];[4:7:{}:8:1]
NOP;[7:7:{4}:8:1]
"""
    return source.replace("BAR.SYNC 0;", seed + "BAR.SYNC 0;", 1)


def band(data, warp):
    size = len(data) // 4
    return data[size * warp:size * (warp + 1)]


class Case:
    def __init__(self, directory, cli):
        self.directory = directory
        self.cli = cli
        self.desc = Launch.load(directory)
        self.initial = directory / "initial.bin"
        self.original = directory / "kernel.cubin"
        self.expected = (directory / "expected.bin").read_bytes()
        self.offset, self.size = self.desc.segments[0]
        self.clean = self.output(self.expected)
        self.prepacked = "prepacked" in directory.name
        self.words = self.size // (128 * 4 * 2)  # B words per thread

    def output(self, image):
        return image[self.offset:self.offset + self.size]

    def run(self, code, policy, delays=()):
        extra = [f"--hazards={policy}", "--issue-trace"]
        extra += [f"--ldg-delay=0,{w},{t}" for w, t in enumerate(delays) if t]
        data, report = execute(self.cli, self.desc, code, self.initial, "mechanism", extra)
        i, j = self.offset, self.offset + self.size
        assert data[:i] == self.expected[:i] and data[j:] == self.expected[j:]
        assert not report.get("races"), self.directory.name
        return self.output(data), report["mechanism"]

    def baseline(self):
        for mode in ("precise", "fast"):
            data, _ = execute(self.cli, self.desc, self.original, self.initial, mode)
            assert data == self.expected, (self.directory.name, mode)
        for policy in ("report", "stale"):
            data, info = self.run(self.original, policy)
            assert data == self.clean, (self.directory.name, policy)
            short = self.directory.name.startswith("sr") and "latearrive" not in self.directory.name
            assert info["hazard_count"] == int(short), self.directory.name
            if short:
                h, = info["hazards"]
                assert h["file"] == "GMMA_SCOREBOARD" and h["ready"] == h["cycle"] + 1
        return info

    def corrected(self, target):
        source = (self.directory / "probe.sass").read_text()
        assert source.count(ARRIVE) == 1
        fixed = source.replace(ARRIVE, ARRIVE.replace(":5:1]", ":6:1]"))
        code = assemble(fixed, arch="sm90", strict_deps=True)
        original = self.original.read_bytes()
        assert len(code) == len(original) and sum(x != y for x, y in zip(code, original)) == 1
        target.mkdir(parents=True)
        for name in ("initial.bin", "expected.bin", "launch.json"):
            copyfile(self.directory / name, target / name)
        (target / "probe.sass").write_text(fixed)
        path = target / "kernel.cubin"
        path.write_bytes(code)
        assert self.run(path, "trap")[0] == self.clean
        return source, path

    def candidates(self, source, trace, code):
        # All four warps run the same encoding. Move each producer's return
        # one clock past the leader's B read. Try all three peers together,
        # then rerun the actual combination of distinct delays below.
        ops = [line for line in source.splitlines() if ";[" in line]
        producer = r"LDG\.E\.128 \{R(\d+)," if self.prepacked else r"PRMT R(\d+),"
        sample = trace["hazards"][0]["cycle"]
        yield self.clean, 0, self.words
        for event in trace["issues"]:
            if event["warp"]:
                continue
            match = re.match(producer, ops[event["pc"] // 16])
            if not match:
                continue
            cut = int(match[1]) - 16
            if 0 <= cut < self.words:
                delay = sample - event["completion"] + 1
                assert delay > 0
                data, _ = self.run(code, "stale", [0, delay, delay, delay])
                yield data, delay, cut

    def reproduce(self, index, actual, candidates, model, fixed, verbose):
        assert band(self.clean, 0) == band(actual, 0)
        delays, cuts = [0], [self.words]
        for warp in range(1, 4):
            hits = [(t, cut) for image, t, cut in candidates
                    if band(image, warp) == band(actual, warp)]
            assert len(hits) == 1, (self.directory.name, index, warp, hits)
            delays.append(hits[0][0])
            cuts.append(hits[0][1])

        # First check the original binary without hypothesizing any residue.
        seen, info = self.run(self.original, "stale", delays)
        assert info["hazard_count"] == 1
        if self.prepacked:
            assert self.words == 16 and all(k % 4 == 0 for k in cuts)
            # A pair of B GPRs produces four C words per lane. R16:R19
            # remain predictable even when all four LDGs are outstanding.
            for tid in range(128):
                start = tid * 8 * self.words
                end = start + 8 * max(4, cuts[tid // 32])
                assert seen[start:end] == actual[start:end]
            seen, _ = self.run(model, "stale", delays)
        assert seen == actual, (self.directory.name, index, cuts, delays)
        safe, info = self.run(fixed, "stale", delays)
        assert safe == self.clean and not info["hazard_count"]
        if verbose:
            print(self.directory.name, index, "seeded" if self.prepacked else "original",
                  "new B words", cuts, "extra LDG clocks", delays)
        return sum(k != self.words for k in cuts)


def compare(directory, samples, corrected, args, target, counts):
    case = Case(directory, args.cli)
    trace = case.baseline()
    counts["cases"] += 1
    counts["samples"] += len(samples)
    if not trace["hazard_count"]:
        assert all(bytes.fromhex(raw) == case.clean for raw in samples)
        return
    counts["short"] += 1
    source, fixed = case.corrected(target)
    if directory.name in corrected:
        row = corrected[directory.name]
        assert hashlib.sha256(fixed.read_bytes()).hexdigest() == row["cubin_sha256"]
        assert hashlib.sha256(case.initial.read_bytes()).hexdigest() == row["initial_sha256"]
        assert all(bytes.fromhex(raw) == case.clean for raw in row["samples"])
        counts["retested"] += len(row["samples"])

    options = None
    model = case.original
    for index, raw in enumerate(samples):
        actual = bytes.fromhex(raw)
        assert len(actual) == case.size
        if actual == case.clean:
            continue
        if options is None:
            if case.prepacked:
                model = directory / "seeded.cubin"
                model.write_bytes(assemble(seed_residue(source), arch="sm90", strict_deps=True))
            options = list(case.candidates(source, trace, model))
        warps = case.reproduce(index, actual, options, model, fixed, args.verbose)
        key = "seeded" if case.prepacked else "original"
        counts[key] += 1
        counts[key + "_warps"] += warps
        counts[key + "_words"] += sum(actual[i:i+4] != case.clean[i:i+4]
                                      for i in range(0, case.size, 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=ARCHIVE,
                        help="use the original functional.tar.xz to include three RS controls")
    parser.add_argument("--emit-w6", type=Path, help="new directory for the 32 corrected cases")
    parser.add_argument("--verbose", action="store_true", help="show fitted witnesses by launch")
    args = parser.parse_args()
    evidence = json.loads(lzma.decompress(DATA.read_bytes()))
    digest = hashlib.sha256(args.archive.read_bytes()).hexdigest()
    if digest == SR_SHA256:
        expected_cases, expected_samples = 36, 388
    elif digest == evidence["archive_sha256"]:
        expected_cases, expected_samples = 39, 391
    else:
        parser.error("expected the bundled radix_sr.tar.xz or the recorded functional.tar.xz")
    counts = Counter()
    with tempfile.TemporaryDirectory(prefix="bgmma-radix-") as tmp:
        root = Path(tmp)
        with tarfile.open(args.archive, "r:xz") as archive:
            archive.extractall(root, filter="data")
        output = args.emit_w6 or root / "fixed"
        output.mkdir(parents=True)
        for batch in ("functional", "control"):
            records = json.loads((root / batch / "h100.json").read_bytes())
            for name, row in records.items():
                samples = row["samples"] or [row["output"]]
                assert row["device"] == evidence["device"] and samples[-1] == row["output"]
                compare(root / batch / name, samples, evidence["corrected"], args,
                        output / batch / name, counts)
    print(json.dumps(counts, indent=2, sort_keys=True))
    assert counts == dict(cases=expected_cases, samples=expected_samples, short=32, retested=48,
                          original=19, original_warps=36, original_words=10880,
                          seeded=5, seeded_warps=10, seeded_words=7149)


if __name__ == "__main__":
    main()

"""CPU checks for the schedule fuzzer. Pass --gpu for MMA and W2 controls."""
from itertools import combinations
import json
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe_schedule_fuzz as fuzz


class FuzzTests(unittest.TestCase):
    def test_generation(self):
        cases = [fuzz.generate(i, 8, 64, .3, .2, .7) for i in range(3)]
        self.assertEqual(cases[1], fuzz.generate(1, 8, 64, .3, .2, .7))
        self.assertNotEqual(cases[0].inputs, cases[1].inputs)
        for case in cases:
            self.assertEqual(len(case.body), 64)
            for inst in fuzz.import_sass("\n".join(case.body)).instructions:
                for file, reg in inst.writes:
                    self.assertIn(reg, {"GPR": range(8, 16), "UGPR": range(8, 12),
                                        "PRED": range(2), "UPRED": range(1)}[file])

    def test_packed_controls(self):
        cases = [fuzz.generate(i, 8, 32, .25, .15, .65, "iadd3-iadd3") for i in range(2)]
        images, spans, stats = fuzz.build(cases, 8, fuzz.MODES)
        self.assertEqual(stats["scheduled.penultimate.W6"], 2)
        self.assertEqual(stats["experimental.penultimate.W4"], 2)
        self.assertGreater(stats["reuse_bits"], 0)
        ref = images["reference"].source
        self.assertIn("LDG.E R8,desc[{UR4,UR5}][{R2,R3}+0x0];[0:1:{0,1}:0:1]", ref)
        self.assertIn("STG.E desc[{UR4,UR5}][{R6,R7}+0x0],R8;[7:1:{0,1}:0:1]", ref)
        self.assertIn("NOP;[7:7:{0,1}:0:1]", ref)
        for start, stop in spans:
            self.assertEqual(stop-start, 32)
            lines = images["scheduled"].source.splitlines()[1:-1]
            self.assertEqual(lines[stop:stop+2], ["NOP;[7:7:{}:0:1]", "NOP;[7:7:{0,1,2,3,4,5}:0:1]"])

    def test_randomized_images(self):
        cases = [fuzz.generate(9, 8, 32, .25, .15, .65)]
        for fields in ("stalls", "end-groups", "both"):
            images, _, stats = fuzz.build(cases, 8, ["reuse"], randomize=2, schedule_seed=40,
                                          randomize_fields=fields)
            self.assertEqual(list(images), ["reference", "reuse", "reuse.seed-40", "reuse.seed-41"])
            self.assertEqual(bool(stats["changed_stalls"]), fields != "end-groups")
            self.assertEqual(bool(stats["changed_end_groups"]), fields != "stalls")

    def test_pool_cycles(self):
        for count in (1, 2, 3, 4, 5, 6, "mixed"):
            sizes = range(2, 7) if count == "mixed" else [count]
            expected = {pool for k in sizes for pool in combinations(range(6), k)}
            n = len(expected)
            self.assertEqual({fuzz.scoreboard_sample(i, 3, count)[1] for i in range(7, 7+n)}, expected)
            self.assertEqual({fuzz.scoreboard_sample(9, i, count)[1] for i in range(n)}, expected)
            self.assertNotEqual(fuzz.scoreboard_sample(9, 3, count)[0],
                                fuzz.scoreboard_sample(9+n, 3, count)[0])

    def test_encoded_pools_and_replay(self):
        cases = [fuzz.generate(i, 4, 3, 0, 0, 0) for i in range(15)]
        for case in cases:
            case.init.append("MOV.64 {R12,R13},{R2,R3};")
            case.body = ["LDG.E R8,[{R12,R13}];", "MOV R12,R4;", "MOV R9,R8;"]
        args = dict(randomize=1, schedule_seed=9, randomize_fields="scoreboards", sb_count=2)
        images, spans, stats = fuzz.build(cases, 4, ["scheduled"], **args)
        coverage = fuzz.scoreboard_coverage(stats)
        self.assertEqual(coverage["pool.2"], 15)
        self.assertEqual(coverage["used.2"], 15)
        for a, b in combinations(range(6), 2):
            self.assertEqual(stats[f"sb.pool.{a}{b}"], 1)
            self.assertEqual(stats[f"sb.used.{a}{b}"], 1)
            self.assertEqual(stats[f"sb.dual.{a}{b}"] + stats[f"sb.dual.{b}{a}"], 1)
        single, one, _ = fuzz.build(cases[7:8], 4, ["scheduled"], **args)
        name = "scheduled.seed-9"
        self.assertEqual(images[name].encoded[slice(*spans[7])], single[name].encoded[slice(*one[0])])
        _, _, legacy = fuzz.build(cases, 4, ["scheduled"], shared_sb_seed=True, **args)
        self.assertEqual(len([k for k in legacy if k.startswith("sb.used.")]), 1)

    def test_memory_allocations(self):
        cases = [fuzz.generate(i, 8, 16, .25, .15, .65, memory=True) for i in (10, 11)]
        for fields in ("scoreboards", "all"):
            images, spans, stats = fuzz.build(cases, 8, ["reuse"], randomize=2,
                                              randomize_fields=fields, sb_count=2)
            for key in ("changed_claims", "changed_waits", "reuse.random.dual",
                        "reuse.random.multiwait", "reuse.random.reclaim", "reuse.random.shared"):
                self.assertGreater(stats[key], 0, key)
            for op in ("LDG", "STG", "STS", "STL"):
                self.assertEqual(stats[f"reuse.random.rd.{op}"], 4)
            for start, stop in spans:
                words = images["reuse.seed-0"].encoded[start:stop]
                boards = {(hi >> offset) & 7 for _, hi in words for offset in (46, 49)}
                self.assertEqual(len(boards - {7}), 2)

    def test_store_diagnostic(self):
        cases = [fuzz.generate(i, 8, 1, 0, 0, 0, memory=True) for i in (4, 5)]
        size = len(cases)*len(fuzz.outputs(8, True))*fuzz.ROW
        expected = bytes(size)
        actual = bytearray(expected)
        struct.pack_into("<I", actual, size - 512 + 19*16 + 8, 1234)
        diff = fuzz.difference(expected, actual, cases, 8)
        self.assertEqual((diff["seed"], diff["register"], diff["lane"]), (5, "STG.alternate.2", 19))

    def test_tensor_generation(self):
        for name, op in fuzz.TENSORS.items():
            with self.subTest(name=name):
                case = fuzz.generate(42, 10, 8, 0, 1, 1, tensor_rate=1, tensor_ops=[name])
                for inst in fuzz.import_sass("\n".join(case.body)).instructions:
                    self.assertEqual(inst.mnemonic, op.opcode.split(".")[0])
                    self.assertIsNone(inst.guard)
                    self.assertEqual(len(inst.writes), 4)
                    for file, reg in inst.reads.keys() | inst.writes.keys():
                        self.assertEqual(file, "GPR")
                        self.assertIn(reg, range(8, 18))
        for tail in fuzz.MMA_TAILS:
            cases = [fuzz.generate(i, 16, 2, 0, 0, 0, tail, tensor_ops=[op])
                     for i, op in enumerate(fuzz.TENSORS)]
            images, spans, stats = fuzz.build(cases, 16, fuzz.MODES)
            if tail == "mma-mma":
                self.assertEqual(stats["reuse.tail_gap.29"], 7)
                self.assertEqual(stats["scheduled.tail_gap.27"], 2)
                self.assertGreater(stats["reuse_bits"], 0)
            # DMMA needs a write claim and a matching wait, no filler NOP.
            if tail != "mov-mma":
                first, end = spans[list(fuzz.TENSORS).index("dmma")]
                self.assertEqual(end-first, 2)
                words = images["scheduled"].encoded
                wr = (words[first][1] >> 46) & 7
                self.assertLess(wr, 6)
                self.assertTrue((words[first+1][1] >> 52) & (1 << wr))

    def test_diagnostic(self):
        cases = [fuzz.generate(i, 8, 10, .25, .15, .65) for i in (7, 8)]
        rows = len(fuzz.outputs(8))
        expected = bytes(2 * rows * fuzz.ROW)
        actual = bytearray(expected)
        struct.pack_into("<I", actual, (2*rows-1)*fuzz.ROW + 31*4, 0xdeadbeef)
        diff = fuzz.difference(expected, actual, cases, 8)
        self.assertEqual(diff, dict(seed=8, case=1, register="UP0", lane=31, expected="0x0", actual="0xdeadbeef"))
        with tempfile.TemporaryDirectory() as tmp:
            report = dict(diff, options=dict(seed=7, cases=2, modes=["scheduled", "reuse"]))
            path = fuzz.save_failure(Path(tmp), {}, b"inputs", {"actual": actual}, report)
            self.assertEqual((path / "actual.bin").read_bytes(), actual)
            self.assertIn("--seed 7 --cases 2", json.loads((path / "report.json").read_text())["reproduce"])


def tensor_control():
    # Two accumulations from zero with unit A, B and scale factors. Check
    # the DRAIN result independently, including both halves of each FP64.
    vectors = {
        "hmma": (0x3f803f80, 0x3f803f80, 32.0),
        "hmma-f16": (0x3c003c00, 0x3c003c00, 32.0),
        "hmma-tf32": (0x3f800000, 0x3f800000, 16.0),
        "imma": (0x01010101, 0x01010101, 64),
        "imma-u8": (0x01010101, 0x01010101, 32),
        "qmma": (0x38383838, 0x38383838, 64.0),
        "qmma-sf": (0x38383838, 0x3c3c3c3c, 64.0),
        "mxqmma": (0x40404040, 0x40404040, 64.0),
        "omma": (0x22222222, 0x22222222, 128.0),
        "dmma": (0, 0, 8.0),
    }
    cases, results = [], []
    for index, (name, op) in enumerate(fuzz.TENSORS.items()):
        a, b, result = vectors[name]
        words = [0]*4 + [a]*4 + [b]*2 + [0x7f7f7f7f]*2
        if name == "dmma":
            words[4:10] = [0, 0x3ff00000]*3
            expected = struct.unpack("<2I", struct.pack("<d", result))*2
        else:
            expected = struct.unpack("<I", struct.pack("<I" if isinstance(result, int) else "<f", result))*4
        d = "{R8,R9,R10,R11}"
        mma = op.emit(d, "{R12,R13}" if op.a_words == 2 else "{R12,R13,R14,R15}",
                      "R16" if op.b_words == 1 else "{R16,R17}", d, "R18", "R19")
        case = fuzz.generate(index, 12, 1, 0, 0, 0)
        case.inputs = b"".join(struct.pack("<I", x)*32 for x in words)
        case.body = [mma, mma, "MOV R18,R9;"]
        cases.append(case)
        results.append((*expected, expected[1]))
    images, _, _ = fuzz.build(cases, 12, fuzz.MODES, randomize=2)
    snapshots = {}
    failure = fuzz.compare(images, cases, 12, 4, b"".join(c.inputs for c in cases), snapshots)
    assert failure is None, failure
    for i, expected in enumerate(results):
        for reg, word in zip((8, 9, 10, 11, 18), expected):
            offset = (i * len(fuzz.outputs(12)) + reg - 8) * fuzz.ROW
            got = struct.unpack_from("<32I", snapshots["reference"], offset)
            assert got == (word,)*32, (list(fuzz.TENSORS)[i], reg, word, got)
    print(f"{len(cases)} tensor forms: reference, three scheduling modes and randomized timings passed")


def wait_mask_control():
    # Make every req bit meaningful. Load a different row on each counter,
    # then consume every result after one combined wait on the first IADD.
    cases, bodies = [], []
    for mask in range(1, 64):
        ids = [sb for sb in range(6) if mask & (1 << sb)]
        case = fuzz.generate(mask, 8, 1, 0, 0, 0)
        loads = [f"LDG.E R{8+sb},{fuzz.SRC}+{(7-sb)*fuzz.ROW:#x}];" for sb in ids]
        uses = [f"IADD R{8+sb},PT,R{8+sb},R0;" for sb in ids]
        case.body = loads + uses
        cases.append(case)
        req = "{" + ",".join(map(str, ids)) + "}"
        body = [load + f"[{sb}:7:{{}}:2:0]" for sb, load in zip(ids, loads, strict=True)]
        body.append(uses[0] + f"[7:7:{req}:1:0]")
        body.extend(use + "[7:7:{}:1:0]" for use in uses[1:])
        fuzz.import_sass("\n".join(body)).verify_schedule()
        bodies.append(body)
    lines, spans = fuzz.layout(cases, 8)
    candidate, ref = fuzz.reference(lines)
    for (start, stop), body in zip(spans, bodies, strict=True):
        candidate[start:stop] = body
        candidate[stop:stop+2] = fuzz.BODY_DRAINS
    image = fuzz.compile_image(candidate)
    for mask, (start, _) in enumerate(spans, 1):
        assert (image.encoded[start + mask.bit_count()][1] >> 52) & 63 == mask
    images = {"reference": ref, "wait-mask": image}
    failure = fuzz.compare(images, cases, 8, 4, b"".join(c.inputs for c in cases), {})
    assert failure is None, failure
    print("All 63 nonempty req masks passed with one LDG per waited counter")


def single_board_control():
    # Keep addresses live and unchanged so no load needs a simultaneous
    # rd claim. Each of the six counters gets an entire burst to itself.
    cases = [fuzz.generate(i, 8, 1, 0, 0, 0) for i in range(6)]
    for case in cases:
        case.body = [f"LDG.E R{8+i},{fuzz.SRC}+{(7-i)*fuzz.ROW:#x}];" for i in range(8)]
        case.body.extend(f"IADD R{i},PT,R{i},R0;" for i in range(8, 16))
    images, _, stats = fuzz.build(cases, 8, ["scheduled"], randomize=2,
                                  randomize_fields="all", sb_count=1)
    assert fuzz.scoreboard_coverage(stats)["used.1"] == 6
    assert stats["scheduled.random.shared"] and stats["scheduled.random.reclaim"]
    failure = fuzz.compare(images, cases, 8, 4, b"".join(c.inputs for c in cases), {})
    assert failure is None, failure
    print("Independent LDG bursts passed on all six single-counter pools")


def memory_control():
    case = fuzz.generate(42, 8, 1, 0, 0, 0, memory=True)
    # Keep the generated burst and captures, but make the store data and
    # masks predictable. Overwrite one additional word after each store.
    case.body = fuzz.mem.burst(random.Random(42), 8, 0) + [
        "@P2 STS.128 [R147],{R8,R9,R10,R11};", "MOV R8,RZ;", "MOV R147,R148;",
        "@!P2 STL.128 [R150],{R8,R9,R10,R11};", "MOV R150,R151;", "MOV R9,RZ;",
        "STG.E.128 desc[{UR4,UR5}][{R142,R143}],{R8,R9,R10,R11};",
        "MOV R10,RZ;", "MOV.64 {R142,R143},{R144,R145};",
    ]
    case.body.extend(f"MOV R{i+20},R{i};" for i in fuzz.mem.BURST)
    images, _, _ = fuzz.build([case], 8, fuzz.MODES, randomize=2, randomize_fields="all", sb_count=2)
    snapshots = {}
    failure = fuzz.compare(images, [case], 8, 3, case.inputs, snapshots)
    assert failure is None, failure
    rows = fuzz.outputs(8, True)
    data = snapshots["reference"]
    for lane in range(32):
        words = [struct.unpack_from("<I", case.inputs, i*128 + lane*4)[0] for i in range(4)]
        expected = {"R187": words[0], "R188": fuzz.mem.SALT, "R196": 0x41000000 + lane,
                    "R197": words[0], "R198": words[0] if lane < 16 else 0x41000020 + lane}
        for i in range(4):
            expected[f"STS.primary.{i}"] = words[i] if lane < 16 else 0
            expected[f"STL.primary.{i}"] = words[i] if lane >= 16 and i else 0
            expected[f"STS.alternate.{i}"] = expected[f"STL.alternate.{i}"] = 0
        for name, value in expected.items():
            got = struct.unpack_from("<I", data, rows.index(name)*128 + lane*4)[0]
            assert got == value, (name, lane, value, got)
        assert struct.unpack_from("<4I", data, len(data)-1024+lane*16) == (0, 0, *words[2:])
    assert data[-512:] == bytes(512)
    print("Memory controls passed for cold/hot LDG, LDC, LDS and all three store spaces")


def negative_control():
    # Keep R8=100 live until the pair. Fresh R8=31, stale R8=100.
    cases = []
    for seed in (0, 1):
        case = fuzz.generate(seed, 8, 2, 0, 0, 0)
        case.inputs = b"".join(struct.pack("<32I", *([x]*32)) for x in (100, 0, 1, 10, 20, 4, 8, seed))
        case.body = ["IADD3 R8,PT,PT,R10,R11,R12;", "IADD3 R9,PT,PT,R8,R13,R14;"]
        cases.append(case)
    images, spans, _ = fuzz.build(cases, 8, fuzz.MODES)
    lines = images["scheduled"].source.splitlines()[1:-1]
    lines[spans[1][0]] = cases[1].body[0] + "[7:7:{}:2:0]"
    images["short"] = fuzz.compile_image(lines)
    snapshots = {}
    failure = fuzz.compare(images, cases, 8, 8, b"".join(c.inputs for c in cases), snapshots)
    for index in range(2):
        base = index * len(fuzz.outputs(8)) * fuzz.ROW
        for row, expected in ((0, 31), (1, 43), (7, index)):
            assert struct.unpack_from("<32I", snapshots["reference"], base + row*fuzz.ROW) == (expected,)*32
    assert failure and failure["mode"] == "short" and failure["case"] == 1, failure
    assert failure["register"] == "R9" and failure["actual"] == "0x70", failure
    print("W2 negative control detected:", failure)


if __name__ == "__main__":
    if "--gpu" in sys.argv:
        sys.argv.remove("--gpu")
        wait_mask_control()
        single_board_control()
        memory_control()
        tensor_control()
        negative_control()
    unittest.main()

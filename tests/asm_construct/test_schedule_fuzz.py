"""CPU checks for the schedule fuzzer. Pass --gpu for MMA and W2 controls."""
import json
from pathlib import Path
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
    images, _, _ = fuzz.build(cases, 12, fuzz.MODES)
    snapshots = {}
    failure = fuzz.compare(images, cases, 12, 4, b"".join(c.inputs for c in cases), snapshots)
    assert failure is None, failure
    for i, expected in enumerate(results):
        for reg, word in zip((8, 9, 10, 11, 18), expected):
            offset = (i * len(fuzz.outputs(12)) + reg - 8) * fuzz.ROW
            got = struct.unpack_from("<32I", snapshots["reference"], offset)
            assert got == (word,)*32, (list(fuzz.TENSORS)[i], reg, word, got)
    print(f"{len(cases)} tensor forms: reference and three scheduling modes passed")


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
        tensor_control()
        negative_control()
    unittest.main()

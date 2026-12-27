"""Exercise SM90 packing and validation using only CPU-side test doubles."""
import argparse
import base64
from contextlib import redirect_stdout
import ctypes as ct
from dataclasses import asdict
import io
import json
import lzma
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tests.h800_replay import fast_differences, inventory_summary  # noqa: E402
from semu.tools.h800 import barriers, build, evidence, worker  # noqa: E402


class Kit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batches, cls.cases, cls.blobs = evidence.load()

    def test_capture(self):
        self.assertEqual(len(self.batches), 13)
        self.assertTrue(all(b["device"]["cc"] == [9, 0] for b in self.batches))
        self.assertEqual(len(self.cases), 280)
        self.assertEqual(len({c["code"] for c in self.cases.values()}), 234)
        self.assertEqual(sum(c["raw"] for c in self.cases.values()), 81)
        for case in self.cases.values():
            self.assertEqual(case["image"], case["reference"], case["id"])

    def test_fast_fields(self):
        def compare(key, size, offset, a, b):
            case = self.cases[key]
            (start, _), = case["launch"]["segments"]
            original = self.blobs[case["image"]]

            def image(value):
                data = bytearray(original)
                pos = start + offset
                data[pos:pos+size] = value.to_bytes(size, "little")
                return data

            return fast_differences(case, image(a), image(b))

        half, fp32, fp64 = "half/rounding", "float/scalar", "operators/fp64-arithmetic"
        self.assertEqual(compare(half, 2, 32, 0x3c01, 0x3c00), {"1 ULP": 1})
        self.assertEqual(compare(half, 2, 36, 0, 0x8000), {"zero sign": 1})
        self.assertEqual(compare(fp32, 4, 36, 0x7fffffff, 0xffc00001), {"quiet NaN": 1})
        quiet = 0x7ff8000000000000
        self.assertEqual(compare(fp64, 8, 40, quiet, quiet + 1), {"quiet NaN": 1})
        for args in ((half, 2, 32, 1, 3), (half, 2, 32, 0x7bff, 0x7c00),
                     (fp32, 4, 12, 0x7fc00000, 0x7f800001),  # signaling
                     (fp32, 4, 12, 0, 1), (fp32, 4, 0, 0x7fc00000, 0x7fffffff),
                     (fp64, 8, 56, quiet, quiet + 1), (half, 2, -2, 0, 0x8000)):
            with self.assertRaises(AssertionError):
                compare(*args)

    def test_inventory(self):
        # MOV has another encoding in the capture. Only P2R is absent entirely.
        rows = [dict(kind="decoded", mnemonic=m, variant_class=v, count=n)
                for m, v, n in (("MOV", "RR", 2), ("MOV", "RU", 1), ("P2R", "RIR", 3))]
        report = dict(arch="sm90", images=1, slots=6, rows=rows)
        result = inventory_summary([{"arch": "sm100"}, report], {("MOV", "RR")})
        self.assertEqual(result["matched_slots"], 2)
        self.assertEqual(result["matched_classes"], 1)
        self.assertEqual(result["missing_mnemonics"], [dict(mnemonic="P2R", slots=3)])
        self.assertEqual([v["variant_class"] for v in result["missing_classes"]], ["RIR", "RU"])
        for bad in ([], [report, report], [dict(report, slots=7)],
                    [dict(report, rows=[dict(kind="unknown", count=6)])]):
            with self.assertRaises(ValueError):
                inventory_summary(bad, set())

    def test_barriers(self):
        captures = {key for key in self.cases if key.startswith("barrier/")}
        self.assertEqual(len(captures), 49)
        words = 0
        for name, launch, code, arena, reads in barriers.samples():
            key = "barrier/" + name
            captures.remove(key)
            case = self.cases[key]
            self.assertEqual(case["meta"]["reads"], reads)
            self.assertEqual(build.encode(case["launch"]), build.encode(asdict(launch)))
            self.assertEqual(worker.digest(code), case["code"])
            self.assertEqual(arena.before, self.blobs[case["initial"]])
            self.assertTrue(case["raw"])
            self.assertEqual(arena.expected, self.blobs[case["image"]])
            words += len(reads) * launch.block[0]
        self.assertFalse(captures)
        self.assertEqual(words, 54608)

    def test_limits(self):
        case = self.cases["barrier/entry"]
        code, before = self.blobs[case["code"]], self.blobs[case["initial"]]
        for change in (dict(arch=100), dict(grid=[33, 1, 1]), dict(block=[1025, 1, 1]),
                       dict(params="00" * 8), dict(cluster=[2, 1, 1]), dict(launch_pdl=True),
                       dict(segments=[[16, 4]]), dict(cooperative_grid=True)):
            bad = dict(case, launch=dict(case["launch"], **change))
            with self.assertRaises(ValueError):
                worker.validate_launch(bad, code, before)
        with self.assertRaisesRegex(ValueError, "hash"):
            worker.validate_launch(case, code + b"x", before)
        with self.assertRaisesRegex(RuntimeError, "guard"):
            worker.check_guards(case, before, b"x" + before[1:])
        with self.assertRaisesRegex(ValueError, "hash"):
            worker.unpack(base64.b64encode(lzma.compress(b"x")), "0" * 64)

    def test_device(self):
        device = Mock(info={"cc": [9, 0]})
        device.attr.side_effect = {20: 0, 50: 0, 33: 0xab, 34: 0}.__getitem__
        with patch.object(worker.subprocess, "check_output") as query:
            query.return_value = "0000:ab:00.0, 8192\n"
            worker.check_device(device)
            for rows in ("0000:ab:00.0, 8191\n", "0000:ac:00.0, 80000\n"):
                query.return_value = rows
                with self.assertRaises(RuntimeError):
                    worker.check_device(device)
            device.info["cc"] = [8, 9]
            with self.assertRaises(RuntimeError):
                worker.check_device(device)
        device.start.assert_not_called()

    def test_tensor_map(self):
        case = self.cases["tma/load_tile-6"]
        offset = case["meta"]["tensor_map"]
        descriptor = self.blobs[case["initial"]][offset:offset+128]
        device = Mock()
        with self.assertRaisesRegex(ValueError, "tensor map"):
            worker.validate_map(device, case, descriptor)

        def encode(op, dst, dtype, rank, addr, dims, stride, box, steps, *flags):
            self.assertEqual(op, "cuTensorMapEncodeTiled")
            self.assertEqual((dst.value % 128, dtype, rank, addr.value), (0, 6, 2, 128))
            self.assertEqual((list(dims), list(stride), list(box), list(steps)),
                             ([64, 1], [128], [64, 2], [1, 1]))
            self.assertEqual(flags, (0, 0, 0, 1))
            ct.memmove(dst, descriptor, len(descriptor))

        device.call.side_effect = encode
        worker.validate_map(device, case, descriptor)

    def test_round_trip(self):
        name, launch, code, arena, reads = next(barriers.samples())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit = build.Builder(self.cli, root)
            kit.add("barrier/" + name, launch, code, arena.before, arena.expected,
                    reads=reads, origin="converged")
            kit.write(2)
            part, = json.loads((root / "manifest.json").read_bytes())["parts"]
            source = (root / part["script"]).read_bytes()
            self.assertLessEqual(len(source), worker.SOURCE_LIMIT)
            # Evaluate definitions only. The standalone __main__ guard
            # must keep CUDA initialization out of this CPU-only test.
            ns = {"__name__": "sm90_test"}
            exec(compile(source, part["script"], "exec"), ns)
            raw = build.payload(list(kit.cases.values()), kit.blobs)
            self.assertEqual(worker.digest(raw), part["batch"])
            device = Mock(info={k: 0 for k in evidence.DEVICE_FIELDS})
            device.info.update(device=2, cc=[9, 0], name="SM90 test double")
            device.run.return_value = bytes(arena.expected)
            output = io.StringIO()
            ns["check_device"] = Mock()
            with redirect_stdout(output):
                ns["run_batch"](device, base64.b64encode(lzma.compress(raw)), part["batch"])
            device.run.assert_called_once()
            device.close.assert_called_once()
            result = dict(state="succeeded", id="test", returncode=0, stderr="",
                          source={"sha256": part["source"]}, stdout=output.getvalue(),
                          truncated={"stdout": False, "stderr": False})
            _, cases, blobs = evidence.read_result(root, result)
            self.assertEqual(len(cases), 1)
            self.assertEqual(blobs[cases[0]["image"]], arena.expected)
            for change in (dict(state="running"), dict(truncated={"stdout": True}),
                           dict(source={"sha256": "0" * 64}),
                           dict(stdout=output.getvalue().splitlines()[0])):
                with self.assertRaises(ValueError):
                    evidence.read_result(root, dict(result, **change))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", type=Path, required=True)
    Kit.cli = parser.parse_args().cli
    unittest.main(argv=[sys.argv[0]])

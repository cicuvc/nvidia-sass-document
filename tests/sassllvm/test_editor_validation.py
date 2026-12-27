"""Host-authorized execution of an edit against exact, guarded test vectors."""
from dataclasses import replace
import json
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.editor_validation import ValidationError, find_semu, timing_options
from sassllvm.editor_vectors import GUARD, compare, parse_cases
from sassllvm.model import Block, Inst, Kernel, Reg


def sample():
    # The final alternative intentionally simulates a miscompile from a selector.
    return Kernel("vector", (("out", 8), ("x", 4), ("y", 4)),
                  {"p": Reg("R", 2), "a": Reg(), "b": Reg(), "s": Reg()},
                  (Block("entry", (
                      Inst("out", "LDC.64 $0,#param(out)", ("p",)),
                      Inst("x", "LDC $0,#param(x)", ("a",)),
                      Inst("y", "LDC $0,#param(y)", ("b",)),
                      Inst("add", "IADD $0,PT,$1,$2", ("s",), ("a", "b"),
                           alternatives=("IADD3 $0,$1,$2,RZ", "IADD $0,PT,$1,-$2")),
                      Inst("store", "STG.E [$0],$1", (), ("p", "s"), "store"),
                      Inst("exit", "EXIT", effect="branch"))),), pointer_params=(0,))


def case(x=5, y=7):
    return {"block": [1], "buffers": {"out": {"size": 12, "fill": 204}},
            "args": [{"buffer": "out", "offset": 4}, {"int": x}, {"int": y}],
            "expected": {"out": "cccccccc" + ((x + y) & 0xffffffff).to_bytes(4, "little").hex() + "cccccccc"}}


def choice(n):
    return [{"op": "select", "id": "add", "choice": n}]


def request(session, **extra):
    return {"op": "validate", "base": session.revision, "cases": [case()], "edits": choice(1), **extra}


class Access(unittest.TestCase):
    def test_reference_patch_checked_before_execution_and_reused(self):
        baseline = Session(sample())
        self.assertTrue(baseline.dispatch(dict(op="apply", base=baseline.revision, edits=choice(1)))["ok"])
        saved = baseline.dispatch(dict(op="patch", checked=True))["patch"]
        s = Session(sample(), allow_execution="gpu")
        initial = s.revision
        with patch("sassllvm.editor_validation.Executor.run", return_value=dict(passed=True)) as run:
            trial = request(s, reference=saved, edits=[])
            report = s.dispatch(trial)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["reference"], "patch")
            self.assertEqual(report["reference_revision"], baseline.revision)
            self.assertEqual(report["candidate_revision"], initial)
            self.assertEqual(run.call_args.args[1:3], (baseline.compiled.cubin, s.compiled.cubin))
            with patch("sassllvm.editor.compile_kernel", side_effect=AssertionError("uncached baseline")):
                self.assertTrue(s.dispatch(trial)["ok"])
            run.reset_mock()
            for bad, reason in ((dict(saved, base="wrong"), "stale_revision"),
                                (dict(saved, edits=choice(2)), "target_mismatch"),
                                (dict(saved, expected_revision=initial), "target_mismatch"),
                                (dict(saved, expected_revision=True), "invalid_edit"),
                                (dict(saved, op="validate"), "invalid_edit"),
                                (baseline.dispatch({"op": "patch"})["patch"], "invalid_edit")):
                result = s.dispatch(dict(trial, reference=bad))
                self.assertEqual(result["kind"], reason, result)
                if reason == "target_mismatch":
                    self.assertEqual(result["target"], "reference")
            run.assert_not_called()
        self.assertEqual(s.revision, initial)
        self.assertEqual(Session(sample()).dispatch(trial)["kind"], "execution_disabled")

    def test_timing_requires_explicit_gpu_and_valid_options(self):
        s = Session(sample(), allow_execution="gpu")
        self.assertEqual(timing_options({}), {"pairs": 13, "batch": 32, "seed": 47})
        with patch("sassllvm.editor_validation.subprocess.run") as launch:
            for backend, kind in ((None, "execution_disabled"), ("semu", "invalid_edit")):
                other = Session(sample(), allow_execution=backend)
                self.assertEqual(other.dispatch(request(other, timing={}))["kind"], kind)
            for invalid in (None, False, [], {"pairs": False}, {"pairs": 0}, {"pairs": 129},
                            {"batch": 1.1}, {"batch": 257}, {"seed": -1}, {"seed": 1 << 32},
                            {"backend": "gpu"}):
                self.assertEqual(s.dispatch(request(s, timing=invalid))["kind"], "invalid_edit")
            launch.assert_not_called()

    def test_all_one_shot_checks_must_pass_before_timing(self):
        s = Session(sample(), allow_execution="gpu")

        def one_shot(*args, cwd, input, **kwargs):
            self.assertNotIn("timing", json.loads(input))
            for side in ("baseline", "candidate"):
                (cwd / f"{side}.out").write_bytes((cwd / "memory.bin").read_bytes())
            return subprocess.CompletedProcess([], 0, b'{"device":"test"}')

        with patch("sassllvm.editor_validation.subprocess.run", side_effect=one_shot) as launch:
            result = s.dispatch(request(s, timing={}, cases=[dict(case(), expected={}), case()]))
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(result["kind"], "mismatch")
            self.assertEqual([c["passed"] for c in result["cases"]], [True, False])
            self.assertTrue(all("timing" not in c for c in result["cases"]))

    def test_requires_host_and_request(self):
        disabled = Session(sample())
        enabled = Session(sample(), allow_execution="gpu")
        self.assertEqual(disabled.revision, enabled.revision)
        self.assertIsNone(disabled.dispatch({"op": "inspect"})["validation_backend"])
        self.assertEqual(enabled.dispatch({"op": "inspect"})["pointer_params"], (0,))
        with patch("sassllvm.editor_validation.subprocess.run") as launch:
            self.assertEqual(disabled.dispatch(request(disabled))["kind"], "execution_disabled")
            for req in (request(disabled, backend="semu"),
                        {"op": "apply", "base": disabled.revision,
                         "edits": [{"op": "options", "allow_execution": True}]}):
                self.assertEqual(disabled.dispatch(req)["kind"], "invalid_edit")
            for req in ({"op": "inspect"}, {"op": "check"}, {"op": "live", "id": "add"},
                        {"op": "preview", "candidates": [choice(1)]}, {"op": "orders"},
                        {"op": "fill", "before": "out"}, {"op": "tune", "id": "add"},
                        {"op": "apply", "base": enabled.revision, "edits": choice(1)}):
                result = enabled.dispatch(req)
                self.assertTrue(result["ok"], result.get("error"))
            saved = enabled.dispatch({"op": "patch"})["patch"]
            self.assertTrue(disabled.dispatch(saved)["ok"])
            launch.assert_not_called()
        for options in (dict(allow_execution=True), dict(allow_execution="arbitrary"),
                        dict(execution_timeout=float("inf")), dict(execution_timeout=0),
                        dict(validation_bytes=True), dict(validation_bytes=-1)):
            with self.assertRaises(ValueError):
                Session(sample(), **options)

    def test_all_preconditions_precede_execution(self):
        s = Session(sample(), allow_execution="gpu", validation_bytes=2048)
        old = s.compiled
        with patch("sassllvm.editor_validation.subprocess.run") as launch:
            self.assertEqual(s.dispatch(request(s, base="old"))["kind"], "stale_revision")
            missing = request(s)
            del missing["base"]
            for req in (missing, request(s, cases=[]), request(s, edits=None), request(s, edits=choice(42)),
                        request(s, reference="unknown"), request(s, path="."),
                        request(s, cases=[dict(case(), name="a")] * 2),
                        request(s, cases=[case()] * 4)):
                self.assertFalse(s.dispatch(req)["ok"])
            ptr, a, b = case()["args"]
            for bad in ({"block": []}, {"block": [32, 64]}, {"block": [1, 1, 65]},
                        {"grid": [1, 65536]}, {"grid": [False]}, {"args": []},
                        {"args": [{"int": 0}, a, b]}, {"args": [dict(ptr, offset=12), a, b]},
                        {"args": [dict(ptr, offset=-1), a, b]}, {"args": [ptr, b, ptr]},
                        {"args": [ptr, a, {"int": True}]}, {"args": [ptr, a, {"int": 1 << 32}]},
                        {"args": [ptr, a, {"float": 10**400}]}, {"args": [ptr, {"hex": "zz" * 4}, b]},
                        {"expected": {"other": "55"}}, {"expected": {"out": "aa"}}, {"buffers": {}},
                        {"buffers": {"out": {"size": 1 << 42}}}, {"buffers": {"out": {"hex": "123"}}},
                        {"buffers": {"out": {"size": 12, "readonly": True}}},
                        {"buffers": {"out": {"size": 12, "hex": "00" * 12}}}, {"path": "."}):
                with self.subTest(bad=bad):
                    result = s.dispatch(request(s, cases=[case(), case() | bad]))
                    self.assertEqual(result["kind"], "invalid_edit", result)
            launch.assert_not_called()
        self.assertIs(s.compiled, old)

    def test_worker_failure_cleanup(self):
        s = Session(sample(), allow_execution="gpu", execution_timeout=0.5)
        old = s.compiled
        for failure, kind in ((subprocess.TimeoutExpired("worker", .5), "timeout"),
                              (subprocess.CompletedProcess([], 1, b"", b"candidate: fault"), "execution"),
                              (subprocess.CompletedProcess([], 0, b"invalid"), "execution"),
                              (subprocess.CompletedProcess([], 0, b"{}"), "execution")):
            with patch("sassllvm.editor_validation.subprocess.run", side_effect=[failure]) as launch:
                result = s.dispatch(request(s))
                self.assertFalse(result["ok"])
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["case"], "0")
                self.assertEqual(launch.call_args.kwargs["timeout"], .5)
                self.assertFalse(launch.call_args.kwargs["cwd"].exists())
            self.assertIs(s.compiled, old)
        s = Session(sample(), allow_execution="semu")
        with patch.dict(os.environ, {"SASSLLVM_SEMU": str(ROOT / "absent-sem_u")}):
            self.assertEqual(s.dispatch(request(s))["kind"], "execution")


class Memory(unittest.TestCase):
    def test_scalar_layout_and_pointer_aliases(self):
        k = replace(sample(), params=(("a", 4), ("p", 8), ("b", 4), ("q", 8)),
                    pointer_params=(1, 3))
        test = {"block": [8, 4], "grid": [3], "buffers": {"x": {"hex": "00010203"}},
                "args": [{"float": -0.5}, {"buffer": "x"}, {"hex": "cdab0000"},
                         {"buffer": "x", "offset": 2}]}
        c, = parse_cases(k, [test], 1024)
        self.assertEqual(c.grid, (3, 1, 1))
        self.assertEqual(c.block, (8, 4, 1))
        self.assertEqual(c.args[3], c.args[1] + 2)
        self.assertEqual(c.params, struct.pack("<f4xQI4xQ", -0.5, GUARD, 0xabcd, GUARD + 2))
        self.assertEqual(c.image[c.args[3]], 2)

    def test_guard_and_readonly_even_when_both_results_are_equal(self):
        test = case()
        del test["expected"]
        test["buffers"]["x"] = {"hex": "01020304", "readonly": True}
        c, = parse_cases(sample(), [test], 2048)
        a, b = c.regions
        self.assertGreaterEqual(b.start - a.stop, GUARD)
        self.assertTrue(compare(c, c.image, c.image)["passed"])
        data = bytearray(c.image)
        for offset in (a.start - 1, a.stop, b.stop, b.start + 1):
            data[offset] ^= 1
        result = compare(c, data, data)
        self.assertFalse(result["passed"])
        self.assertEqual([e["offset"] for e in result["guard_errors"]], [a.start - 1, a.stop, b.stop])
        x = result["buffers"]["x"]
        self.assertTrue(x["equal"])
        self.assertFalse(x["baseline_expected"])
        self.assertEqual(x["first_difference"], {"offset": 1, "expected": 2, "baseline": 3, "candidate": 3})


class Simulator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            find_semu()
        except ValidationError as error:
            raise unittest.SkipTest(str(error)) from error

    def test_candidate_reference_and_replay(self):
        s = Session(sample(), allow_execution="semu")
        original, old = s.revision, s.compiled
        preview = s.dispatch({"op": "preview", "candidates": [choice(1)]})["candidates"][0]
        result = s.dispatch(request(s, cases=[case(), dict(case(-1, 2), name="carry")]))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["candidate_revision"], preview["revision"])
        self.assertEqual(result["reference_revision"], original)
        self.assertEqual([c["name"] for c in result["cases"]], ["0", "carry"])
        for c in result["cases"]:
            self.assertTrue(c["buffers"]["out"]["candidate_expected"])
            self.assertTrue(c["simulation"]["candidate"]["dynamic_instructions"])
        bad = s.dispatch(request(s, edits=choice(2)))
        self.assertEqual(bad["kind"], "mismatch")
        self.assertEqual(bad["cases"][0]["buffers"]["out"]["first_difference"],
                         {"offset": 4, "baseline": 12, "candidate": 254, "expected": 12})
        self.assertIs(s.compiled, old)
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])
        applied = s.dispatch({"op": "apply", "base": original, "edits": choice(1)})
        self.assertEqual(applied["revision"], result["candidate_revision"])
        recheck = s.dispatch(request(s, reference="initial", edits=[]))
        self.assertTrue(recheck["ok"], recheck.get("error"))
        self.assertEqual(recheck["reference_revision"], original)
        self.assertEqual(recheck["candidate_revision"], s.revision)
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], choice(1))

    @unittest.skipUnless((ROOT / "build/llvm-sass/sass-llc").exists(), "requires sass-llc")
    def test_cli_inline(self):
        example = ROOT / "llvm-sass/examples/inline.ll"
        session = Session(select_ir(example.read_bytes()), order_strategy="default")
        test = {"block": [1], "args": [{"buffer": "out"}, {"int": 8}, {"int": 2}],
                "buffers": {"out": {"size": 4}}, "expected": {"out": "50000000"}}
        req = request(session, cases=[test], edits=[{"op": "order"}])
        command = [sys.executable, "-m", "sassllvm", str(example), "--interactive", "--allow-execution=semu"]
        result = subprocess.run(command, cwd=ROOT, input=json.dumps(req) + "\n", capture_output=True,
                                check=True, text=True)
        response = json.loads(result.stdout)
        self.assertTrue(response["ok"], response.get("error"))
        self.assertEqual(response["backend"], "semu")


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == "1", "requires sm_120")
class Device(unittest.TestCase):
    def test_timing_is_paired_checked_and_nonmutating(self):
        s = Session(sample(), allow_execution="gpu")
        before = s.revision
        timing = {"pairs": 5, "batch": 16, "seed": 91}
        report = s.dispatch(request(s, timing=timing, cases=[case(), case(-1, 4)]))
        self.assertTrue(report["ok"], report)
        for item in report["cases"]:
            t = item["timing"]
            self.assertTrue(t["same_address"])
            self.assertEqual(t["checked_graphs"], {"baseline": 12, "candidate": 12})
            self.assertEqual(t["batch"], 16)
            self.assertEqual(t["seed"], 91)
            a, b = t["baseline"], t["candidate"]
            ratios = [y / x for x, y in zip(a["samples_us"], b["samples_us"], strict=True)]
            self.assertEqual(len(ratios), 5)
            self.assertGreater(min(ratios), 0)
            self.assertEqual(b["ratio"], median(ratios))
            self.assertLessEqual(b["p10"], b["ratio"])
            self.assertLessEqual(b["ratio"], b["p90"])
        self.assertEqual(s.revision, before)
        self.assertEqual(s.dispatch({"op": "patch"})["patch"]["edits"], [])
        bad = s.dispatch(request(s, timing={}, edits=choice(2)))
        self.assertEqual(bad["kind"], "mismatch")
        self.assertNotIn("timing", bad["cases"][0])

    def test_timing_refuses_nonrepeatable_input(self):
        k = select_ir(b"""define void @tick(ptr %x) {
            %v = load i32, ptr %x
            %n = add i32 %v, 1
            store i32 %n, ptr %x
            ret void
        }""")
        s = Session(k, allow_execution="gpu")
        test = {"block": [1], "args": [{"buffer": "x"}], "buffers": {"x": {"size": 4}},
                "expected": {"x": "01000000"}}
        req = request(s, cases=[test], edits=[])
        self.assertTrue(s.dispatch(req)["passed"])
        bad = s.dispatch(dict(req, timing={}))
        self.assertEqual(bad["kind"], "nonrepeatable")
        self.assertEqual(bad["arm"], "baseline")
        self.assertEqual(bad["phase"], "repeat")
        self.assertEqual(bad["first_difference"], {"buffer": "x", "offset": 0, "image_offset": GUARD,
                                                  "expected": 1, "actual": 2})

    def test_guarded_multiblock_vector_add(self):
        k = select_ir((ROOT / "llvm-sass/examples/vadd.ll").read_bytes())
        self.assertEqual(k.pointer_params, (0, 1, 2))
        s = Session(k, allow_execution="gpu")
        n, total = 157, 192
        x = struct.pack(f"<{total}f", *range(total))
        y = struct.pack(f"<{total}f", *(2 * i for i in range(total)))
        expected = struct.pack(f"<{n}f", *(3 * i for i in range(n))) + bytes([204]) * (4 * (total - n))
        test = {"block": [64], "grid": [3], "buffers": {"out": {"size": 4 * total, "fill": 204},
                "x": {"hex": x.hex(), "readonly": True}, "y": {"hex": y.hex(), "readonly": True}},
                "args": [{"buffer": "out"}, {"buffer": "x"}, {"buffer": "y"}, {"int": n}],
                "expected": {"out": expected.hex()}}
        result = s.dispatch(request(s, cases=[test], edits=[{"op": "order", "strategy": "pressure"}]))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["cases"][0]["device"])
        for item in result["cases"][0]["buffers"].values():
            self.assertTrue(item["equal"])
            self.assertTrue(item["candidate_expected"])


if __name__ == "__main__":
    unittest.main()

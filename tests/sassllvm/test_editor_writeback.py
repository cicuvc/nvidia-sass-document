"""Register-write diagnostics are comparable across option changes."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.editor import Session
from sassllvm.model import Block, Inst, Kernel, Reg


def dense():
    regs = {"addr": Reg("R", 2), "loaded": Reg(), "s": Reg()}
    pins = {"addr": 2, "s": 4}
    body = [Inst("addr", "LDC.64 $0,#param(addr)", ("addr",)),
            Inst("ldg", "LDG.E $0,[$1]", ("loaded",), ("addr",), "load")]
    for i in range(32):
        name = f"w{i + 1}"
        pins[name] = 8 + 2 * i
        regs[name] = Reg()
        body.append(Inst(name, "MOV32I $0,0x1", (name,)))
    body.extend([Inst("use", "IADD $0,PT,$1,1", ("s",), ("loaded",)),
                 Inst("exit", "EXIT", effect="branch")])
    return Kernel("wb", (("addr", 8),), regs, (Block("entry", tuple(body)),), pins=tuple(pins.items()))


class Writeback(unittest.TestCase):
    def test_observe_tune_and_replay(self):
        s = Session(dense())
        before = s.dispatch({"op": "check", "ids": ["ldg"]})
        self.assertFalse(before["options"]["writeback_aware"])
        self.assertEqual(before["writeback"]["conflicts"], 1)
        self.assertIn("hot", before["writeback"]["assumption"])
        w = before["rows"][0]["writeback"]
        self.assertEqual((w["bank"], w["matching"], w["conflict"]), (0, 5, True))
        self.assertEqual(w["consumer"], {"id": "use", "part": 0, "pc": 34})
        self.assertEqual([x["id"] for x in w["writers"]], [f"w{n}" for n in range(28, 33)])
        self.assertTrue(all(x["register"] % 2 == 0 for x in w["writers"]))
        tune = s.dispatch({"op": "tune", "id": "ldg", "compact": True, "ids": [], "limit": 1})
        trial, = tune["candidates"]
        self.assertTrue(trial["ok"], trial.get("error"))
        self.assertEqual(trial["edits"], [{"op": "options", "writeback_aware": True}])
        self.assertEqual(trial["delta"]["writeback"], {"conflicts": -1, "peak": -5, "window_count": 0})
        self.assertEqual(trial["target"]["writeback"], {"matching": 0, "conflict": False})
        self.assertEqual(s.revision, before["revision"])
        result = s.dispatch({"op": "apply", "base": s.revision, "edits": trial["edits"]})
        self.assertEqual(result["revision"], trial["revision"])
        self.assertEqual(result["changes"]["bindings"]["loaded"], {"before": 0, "after": 1})
        self.assertEqual(result["delta"]["static_stall_sum"], 0)
        info = s.dispatch({"op": "inspect"})
        self.assertEqual(info["allocation"]["initial_writeback"]["conflicts"], 1)
        self.assertEqual(info["allocation"]["writeback"]["conflicts"], 0)
        self.assertEqual(s.dispatch({"op": "check"})["writeback"]["conflicts"], 0)
        fresh = Session(dense())
        restored = fresh.dispatch(json.loads(json.dumps(s.dispatch({"op": "patch"})["patch"])))
        self.assertEqual(restored["revision"], s.revision)
        self.assertEqual(fresh.compiled.cubin, s.compiled.cubin)

    def test_hard_pin_preserved_and_option_validated(self):
        k = dense()
        s = Session(k, pins={"loaded": 0}, writeback_aware=True, bank_aware=False)
        report = s.dispatch({"op": "check", "ids": ["ldg"], "compact": True})
        self.assertEqual(report["writeback"]["conflicts"], 1)
        self.assertEqual(report["rows"][0]["writeback"]["matching"], 5)
        self.assertEqual(report["allocation"]["bindings"]["loaded"], 0)
        disabled = Session(k, pins={"loaded": 0}, bank_aware=False)
        self.assertEqual(disabled.compiled.cubin, s.compiled.cubin)
        self.assertNotEqual(disabled.revision, s.revision)
        edit = {"op": "options", "writeback_aware": 1}
        req = {"op": "apply", "base": s.revision, "edits": [edit]}
        self.assertEqual(s.dispatch(req)["kind"], "invalid_edit")
        self.assertEqual(s.revision, req["base"])
        with self.assertRaises(ValueError):
            Session(k, writeback_aware=1)


if __name__ == "__main__":
    unittest.main()

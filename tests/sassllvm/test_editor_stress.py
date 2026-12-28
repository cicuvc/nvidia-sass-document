"""Optional differential test of coordinated edits on a real sm_120 device."""
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm import select_ir
from sassllvm.editor import Session
from sassllvm.ordering import STRATEGIES, dependencies, order
from test_editor_gpu import EXAMPLES, run


def _shuffle(kernel, rng):
    """Express a random topological permutation as a batch of stable-ID moves."""
    for block in kernel.blocks:
        sites = [inst.id for inst in block.instructions]
        remaining = {i: set() for i in sites}
        for edge in dependencies(block):
            remaining[edge.after].add(edge.before)
        for n in range(len(sites)):
            next_id = rng.choice([i for i, deps in remaining.items() if not deps])
            del remaining[next_id]
            for deps in remaining.values():
                deps.discard(next_id)
            if sites[n] != next_id:
                yield {"op": "move", "id": next_id, "before": sites[n]}
                sites.insert(n, sites.pop(sites.index(next_id)))


def _patch(kernel, rng):
    yield from _shuffle(kernel, rng)
    for i in kernel.instructions:
        if i.alternatives:
            yield {"op": "select", "id": i.id, "choice": rng.randrange(len(i.alternatives) + 1)}
    pointer = rng.choice([v for v, r in kernel.regs.items() if r.file == "R" and r.width == 2])
    yield {"op": "pin", "reg": pointer, "base": rng.randrange(16, 64, 2)}
    yield {"op": "reserve", "file": "R", "words": rng.sample(range(8), 2)}
    anchor = rng.choice(kernel.instructions).id
    yield {"op": "insert", "id": "pad", "before": anchor, "sass": "NOP;" * rng.randint(1, 3)}


def _case(name):
    if name == "inline":
        return dict(block=1, scalars=(0x80000001, 13), expected=struct.pack("<I", 112))
    if name == "loop":
        seq = [0, 1]
        for _ in range(62):
            seq.append((seq[-1] + seq[-2]) & 0xffffffff)
        return dict(block=64, expected=struct.pack("<64I", *seq))
    x = struct.pack("<256f", *(3 * i + 7 for i in range(256)))
    y = struct.pack("<256f", *(-2 * i for i in range(256)))
    expected = struct.pack("<225f", *(i + 7 for i in range(225))) + b"\xa5" * (31 * 4)
    return dict(grid=4, block=64, scalars=(225,), inputs=(x, y), expected=expected)


def _next_edit(session, rng):
    """Mix new constraints with releases, using only the current agent views."""
    info = session.dispatch({"op": "inspect"})
    rows = session.dispatch({"op": "check"})["rows"]
    insts = [i for i in info["instructions"] if i["text"]]
    pin = rng.choice(sorted(info["regs"]))
    anchor = rng.choice(insts)
    options = [
        dict(op="order", strategy=rng.choice(STRATEGIES)),
        dict(op="options", reuse=rng.choice((True, False)), bank_aware=rng.choice((True, False))),
        dict(op="reserve", file="R", words=rng.sample(range(24, 34), 2)),
        dict(op="pin", reg=pin, base=info["regs"][pin]["width"] * rng.randrange(3, 6)),
        dict(op="lock", id=anchor["id"]),
        dict(op="insert", id=f"pad{rng.randrange(3)}", before=anchor["id"], sass="NOP; NOP"),
    ]
    if words := info["reserved"].get("R"):
        options.append(dict(op="release", file="R", words=[rng.choice(words)]))
    if pins := sorted(info["pins"].keys() - info["hard_pins"].keys()):
        options.append(dict(op="unpin", reg=rng.choice(pins)))
    if info["locked"]:
        options.append(dict(op="unlock", id=rng.choice(info["locked"])))
    if info["proofs"]:
        options.append(dict(op="restore", id=rng.choice(sorted(info["proofs"]))))
    if choices := [i for i in insts if len(i["choices"]) > 1]:
        inst = rng.choice(choices)
        options.append(dict(op="select", id=inst["id"], choice=rng.randrange(len(inst["choices"]))))
    if adds := [i for i in insts if i["origin"] == "IADD" and len(i["uses"]) == 2]:
        options.append(dict(op="rewrite", id=rng.choice(adds)["id"], temps=1,
                            sass="MOV $t0,$1; IMAD $0,$t0,1,$2"))
    if peers := [i for i in insts if i != anchor and i["block"] == anchor["block"]]:
        options.append(dict(op="move", id=rng.choice(peers)["id"], before=anchor["id"]))
    if variables := [i for i in insts if i["uses"] or i["defs"]]:
        inst = rng.choice(variables)
        role = rng.choice([r for r in ("use", "def") if inst[r + "s"]])
        index = rng.randrange(len(inst[role + "s"]))
        width = info["regs"][inst[role + "s"][index]]["width"]
        options.append(dict(op="bind_operand", id=inst["id"], role=role, index=index,
                            base=width * rng.randrange(2, 7)))
    if info["operand_bindings"]:
        b = rng.choice(info["operand_bindings"])
        options.append(dict(op="unbind_operand", id=b["id"], role=b["role"], index=b["index"]))
    if info["required_reuse"]:
        options.append(dict(op="release_reuse", **rng.choice(info["required_reuse"])))
    marks = [(r, slot) for r in rows for slot, mark in r["reuse_info"].items()
             if mark["kind"] in ("candidate", "marked")]
    if marks:
        r, slot = rng.choice(marks)
        options.append(dict(op="require_reuse", id=r["id"], part=r["part"], slots=[slot]))
    r = rng.choice(rows)
    options.append(dict(op="min_stall", id=r["id"], part=r["part"], cycles=rng.randrange(2, 13)))
    claims = [(i, f) for i, r in enumerate(rows[:-1]) for f in ("wr_sb", "rd_sb") if r["controls"][f] != 7]
    if claims:
        i, field = rng.choice(claims)
        a, b = rows[i:i + 2]
        options.append(dict(op="wait_for", id=b["id"], part=b["part"], producer=a["id"],
                            producer_part=a["part"], field=field))
    if info["control_overrides"]:
        ctrl = rng.choice(info["control_overrides"])
        if ctrl["op"] == "wait_for":
            options.append(dict(op="release_wait", **{k: ctrl[k] for k in
                                ("id", "part", "producer", "producer_part", "field")}))
        else:
            options.append(dict(op="release_stall", id=ctrl["id"], part=ctrl["part"]))
    return rng.choice(options)


@unittest.skipUnless(os.environ.get("SASSLLVM_GPU") == os.environ.get("SASSLLVM_STRESS") == "1",
                     "set SASSLLVM_GPU=1 and SASSLLVM_STRESS=1 for randomized GPU edits")
class EditMatrix(unittest.TestCase):
    def test_cumulative_sessions(self):
        for name in ("vadd", "loop", "inline"):
            kernel = order(select_ir((EXAMPLES / f"{name}.ll").read_bytes()))
            vector = _case(name)
            for mode, seed in product(("default", "tuned"), (3, 11)):
                with self.subTest(kernel=name, mode=mode, seed=seed):
                    s, rng = Session(kernel, schedule_mode=mode), Random(seed)
                    for step in range(20):
                        edits = [_next_edit(s, rng) for _ in range(2 if step % 4 == 0 else 1)]
                        base, image = s.revision, s.compiled.cubin
                        trial, = s.dispatch(dict(op="preview", candidates=[edits], ids=[], compact=True))["candidates"]
                        self.assertEqual((s.revision, s.compiled.cubin), (base, image))
                        req = dict(op="apply", base=base, edits=edits, ids=[], compact=True)
                        if trial["ok"]:
                            req.update(expected_revision=trial["revision"])
                        result = s.dispatch(req)
                        self.assertEqual(result["ok"], trial["ok"], (edits, result))
                        if result["ok"]:
                            self.assertEqual(result, trial)
                        else:
                            self.assertEqual((s.revision, s.compiled.cubin), (base, image))
                        if step % 5 == 4:
                            patch = s.dispatch(dict(op="patch", checked=True))["patch"]
                            replay = Session(kernel, schedule_mode=mode)
                            checked = replay.dispatch(json.loads(json.dumps(patch)))
                            self.assertTrue(checked["ok"], checked.get("error"))
                            self.assertEqual((replay.revision, replay.compiled.cubin),
                                             (s.revision, s.compiled.cubin))
                    self.assertEqual(run(s, **vector), vector["expected"])

    def test_patches(self):
        for name in ("vadd", "loop", "inline"):
            kernel = order(select_ir((EXAMPLES / f"{name}.ll").read_bytes()))
            case = _case(name)
            for mode, banks, reuse, seed in product(("default", "tuned"), (True, False),
                                                   (True, False), range(8)):
                with self.subTest(kernel=name, mode=mode, banks=banks, reuse=reuse, seed=seed):
                    options = dict(schedule_mode=mode, bank_aware=banks, reuse=reuse)
                    session = Session(kernel, **options)
                    edits = list(_patch(kernel, Random(seed)))
                    req = {"op": "apply", "base": session.revision, "edits": edits, "ids": []}
                    result = session.dispatch(req)
                    self.assertTrue(result["ok"], result.get("error"))
                    self.assertEqual(run(session, **case), case["expected"])
                    replay = Session(kernel, **options)
                    replayed = replay.dispatch(session.dispatch({"op": "patch"})["patch"])
                    self.assertEqual(replayed["revision"], result["revision"])
                    self.assertEqual(replay.compiled.cubin, session.compiled.cubin)


if __name__ == "__main__":
    unittest.main()

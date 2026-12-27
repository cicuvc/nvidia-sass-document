"""CPU checks of the virtual instruction ordering pass."""
import sys
import unittest
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.allocation_analysis import analyze, live_out
from sassllvm.ordering import (
    STRATEGIES, Edge, OrderError, dependencies, fixed_dependencies, order, shared_words, validate_order,
)
from sassllvm.pipeline import compile_kernel
from sassllvm.ordering_heuristics import pressure_profile


def kernel(*insts):
    regs = {v: Reg() for i in insts for v in i.defs + i.uses}
    return Kernel("example", (), regs, (Block("entry", insts),))


def ids(k):
    return [i.id for i in k.instructions]


def observations(k):
    """Definition reaching each use and the last write of each live-out."""
    defs = {}
    reads = {}
    for inst in k.instructions:
        reads[inst.id] = tuple(defs.get(v) for v in inst.uses)
        defs.update(dict.fromkeys(inst.defs, inst.id))
    return defs, reads


class Ordering(unittest.TestCase):
    def test_list_scheduler(self):
        a = Inst("a", "MOV32I $0, 3", ("a",))
        b = Inst("b", "MOV32I $0, 4", ("b",))
        c = Inst("c", "IADD $0, PT, $1, $1", ("c",), ("a", "a"))
        d = Inst("d", "IADD $0, PT, $1, $1", ("d",), ("b", "b"))
        k = kernel(a, c, b, d)
        self.assertEqual(ids(order(k)), ["a", "b", "c", "d"])
        self.assertEqual(ids(k), ["a", "c", "b", "d"])
        self.assertEqual(order(k, locked={"c"}), k)
        with self.assertRaisesRegex(OrderError, "locked"):
            validate_order(k, order(k), locked={"c"})
        self.assertEqual(order(kernel()), kernel())

    def test_critical_path(self):
        x = Inst("x", "MOV32I $0, 1", ("x",))
        p = Inst("p", "LDC.64 $0,#param(p)", ("p",))
        v = Inst("v", "LDG.E $0,[$1]", ("v",), ("p",), "load")
        y = Inst("y", "IADD $0,PT,$1,$2", ("y",), ("v", "x"))
        k = kernel(x, p, v, y)
        self.assertEqual(ids(order(k)), ["p", "x", "v", "y"])

    def test_schedule_only_one_block(self):
        def region(start, successor):
            a, b, c, d = start
            return Block(start, (Inst(a, "a", (a,)), Inst(b, "b", (b,), (a,)),
                                 Inst(c, "c", (c,)), Inst(d, "d", (d,), (c,))), (successor,))

        k = Kernel("partial", (), {v: Reg() for v in "abcdefgh"},
                   (region("abcd", "efgh"), region("efgh", "abcd")))
        scoped = order(k, block="efgh")
        self.assertEqual(ids(scoped), list("abcdegfh"))
        self.assertIs(scoped.blocks[0], k.blocks[0])
        self.assertEqual(order(k, block="efgh", locked={"f"}), k)
        self.assertEqual(order(k, block="efgh", pins={"e": 4, "g": 4}), k)
        for strategy in STRATEGIES:
            entire = order(k, strategy=strategy)
            partial = order(k, block="abcd", strategy=strategy)
            self.assertEqual(entire.blocks[0], partial.blocks[0])
            self.assertIs(partial.blocks[1], k.blocks[1])
            with self.assertRaisesRegex(ValueError, "unknown basic block"):
                order(k, block="no_such_block", strategy=strategy)

    def test_shared_fixed_words(self):
        k = kernel(Inst("a", "A", ("a",)), Inst("c", "C", ("c",), ("a",)),
                   Inst("b", "B", ("b",)), Inst("d", "D", ("d",), ("b",)))
        self.assertEqual(ids(order(k)), ["a", "b", "c", "d"])
        self.assertEqual(order(k, pins={"a": 12, "b": 12}), k)
        k = replace(k, regs=k.regs | {"a": Reg("R", 4), "b": Reg("R", 2)},
                    pins=(("a", 12), ("b", 14)))
        self.assertEqual(order(k), k)
        words = shared_words(k)
        self.assertEqual(words, {"a": ("R14", "R15"), "b": ("R14", "R15")})
        edges = fixed_dependencies(k.blocks[0], words)
        self.assertIn(Edge("c", "b", "WAR", "R14"), edges)
        self.assertIn(Edge("a", "b", "WAW", "R15"), edges)
        distinct = replace(k, regs=k.regs | {"b": Reg("UR", 2)})
        self.assertFalse(shared_words(distinct))
        self.assertEqual(ids(order(distinct)), ["a", "b", "c", "d"])

    def test_tied_input_inherits_fixed_output(self):
        k = kernel(Inst("first", "inline", ("a",), effect="inline"),
                   Inst("read", "MOV", ("c",), ("a",)),
                   Inst("write", "MOV", ("b",), ("u",)),
                   Inst("second", "inline", ("d",), ("b",), "inline", ties=((0, 0),)))
        self.assertLess(ids(order(k)).index("write"), ids(order(k)).index("read"))
        k = replace(k, pins=(("a", 12), ("d", 12)))
        self.assertEqual(shared_words(k)["b"], ("R12",))
        self.assertEqual(order(k), k)
        edges = fixed_dependencies(k.blocks[0], shared_words(k))
        self.assertIn(Edge("read", "write", "WAR", "R12"), edges)
        self.assertFalse(any(e.before == e.after for e in edges))

    def test_pressure_order(self):
        k = kernel(*(Inst(v, "MOV32I $0, 1", (v,)) for v in "abcd"),
                   Inst("x", "IADD $0,PT,$1,$2", ("x",), ("a", "b")),
                   Inst("y", "IADD $0,PT,$1,$2", ("y",), ("c", "d")),
                   Inst("z", "IADD $0,PT,$1,$2", ("z",), ("x", "y")))
        reduced = order(k, strategy="pressure")
        self.assertEqual(analyze(k, {}).pressure["R"], 4)
        self.assertEqual(analyze(reduced, {}).pressure["R"], 3)
        self.assertEqual(order(k, strategy="source"), k)
        self.assertEqual(order(k, strategy="pressure", locked={"d"}), k)
        for mode in STRATEGIES:
            candidate = order(k, strategy=mode, pins={"a": 4, "c": 2})
            validate_order(k, candidate)
            self.assertEqual(observations(candidate), observations(k))
        with self.assertRaisesRegex(ValueError, "unknown ordering strategy"):
            order(k, strategy="nonsense")

    def test_group_ready_matching_sources(self):
        def read(site, names):
            return Inst(site, "FFMA RZ,$0,$1,$2", uses=tuple(names))

        k = kernel(read("a", "abc"), read("d", "def"), read("b", "abc"), read("e", "def"),
                   Inst("ret", "EXIT", effect="branch"))
        pins = {v: 2 * n for n, v in enumerate("abcdef")}
        before = compile_kernel(order(k), pins=pins)
        grouped = order(k, strategy="reuse", pins=pins)
        self.assertEqual(ids(grouped), ["a", "b", "d", "e", "ret"])
        after = compile_kernel(grouped, pins=pins)
        self.assertFalse(any(i.reuse_slots for i in before.machine.instructions))
        self.assertEqual(sum(len(i.reuse_slots) for i in after.machine.instructions), 6)
        self.assertLess(after.allocation.banks.hot_conflicts, before.allocation.banks.hot_conflicts)

    def test_randomized_ordering_invariants(self):
        rng = Random(431)
        for case in range(80):
            ops = [Inst(str(i), "IADD $0,PT,$1,$2", (rng.choice("abcde"),),
                        tuple(rng.choices("abcde", k=2)),
                        effect=rng.choice(("pure", "pure", "load", "store", "inline")))
                   for i in range(30)]
            k = kernel(*ops)
            if case % 2:
                k = replace(k, blocks=(replace(k.blocks[0], successors=("entry",)),))
            for mode in STRATEGIES:
                with self.subTest(case=case, mode=mode):
                    trial = order(k, strategy=mode, reverse_ties=case % 3 == 0, locked={"5"})
                    validate_order(k, trial, locked={"5"})
                    self.assertEqual(observations(k), observations(trial))

    def test_word_pressure_matches_allocator(self):
        rng = Random(1701)
        for case in range(72):
            regs = {}
            ops = []
            for i in range(40):
                v = str(i)
                file = rng.choice(("R", "R", "R", "P", "UR"))
                uses = tuple(rng.sample(list(regs), min(i, rng.randrange(4))))
                ops.append(Inst(v, "synthetic", (v,), uses, early=bool(rng.getrandbits(1))))
                regs[v] = Reg(file, 1 if file == "P" else rng.choice((1, 2, 4)))
            k = Kernel("pressure", (), regs, (Block("entry", tuple(ops)),))
            candidate = order(k, strategy="pressure")
            for test in (k, candidate):
                outgoing = live_out(test)["entry"]
                profile, _ = pressure_profile(test.instructions, regs, outgoing)
                self.assertEqual(profile, analyze(test, {}).pressure)
            before = analyze(k, {}).pressure
            after = analyze(candidate, {}).pressure
            if before["P"] <= 7 and after["P"] <= 7:
                self.assertLessEqual(after["R"], before["R"])

    def test_boundary(self):
        a = Inst("a", "A", ("a",))
        b = Inst("b", "B", ("b",))
        c = Inst("c", "C", (), ("b",))
        for effect in ("inline", "branch", "fence", "unknown"):
            fence = Inst("f", "do_not_cross", effect=effect)
            original = kernel(a, fence, b, c)
            self.assertEqual(order(original), original)
            with self.assertRaisesRegex(OrderError, effect):
                validate_order(original, kernel(a, b, fence, c))
        tied = Inst("t", "T", ("c",), ("p",), ties=((0, 0),))
        self.assertEqual(ids(order(kernel(a, tied, b, c))), ["a", "t", "b", "c"])

    def test_memory(self):
        st = Inst("s", "S", effect="store")
        a = Inst("a", "A", effect="load")
        b = Inst("b", "B", effect="load")
        end = replace(st, id="e")
        original = kernel(st, a, b, end)
        allowed = []
        for trial in permutations(original.instructions):
            try:
                validate_order(original, kernel(*trial))
            except OrderError as exc:
                self.assertEqual(exc.edge.kind, "memory")
            else:
                allowed.append(ids(kernel(*trial)))
        self.assertEqual(allowed, [ids(original), ["s", "b", "a", "e"]])

    def test_multiple_definitions(self):
        a = Inst("a", "A", (), ("v",))
        b = Inst("b", "B", ("v",))
        c = Inst("c", "C", (), ("v",))
        d = Inst("d", "D", ("v",), ("v",))
        k = kernel(a, b, c, d)
        edges = dependencies(k.blocks[0])
        self.assertIn(Edge("a", "b", "WAR", "v"), edges)
        self.assertIn(Edge("b", "c", "RAW", "v"), edges)
        self.assertIn(Edge("b", "d", "WAW", "v"), edges)
        self.assertIn(Edge("b", "d", "RAW", "v"), edges)
        self.assertIn(Edge("c", "d", "WAR", "v"), edges)
        self.assertFalse(any(e.before == e.after for e in edges))
        with self.assertRaisesRegex(OrderError, "WAR on v"):
            validate_order(k, kernel(b, a, c, d))

    def test_all_accepted_permutations_preserve_reaching_values(self):
        rng = Random(420)
        for _ in range(12):
            k = kernel(*(Inst(str(i), "op", (rng.choice("abc"),),
                              tuple(rng.choices("abc", k=rng.randrange(3))))
                         for i in range(6)))
            baseline = observations(k)
            for trial in permutations(k.instructions):
                candidate = kernel(*trial)
                try:
                    validate_order(k, candidate)
                except OrderError:
                    continue
                self.assertEqual(observations(candidate), baseline)
            validate_order(k, order(k))
            self.assertEqual(observations(order(k)), baseline)


if __name__ == "__main__":
    unittest.main()

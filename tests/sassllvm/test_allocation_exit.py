"""A PHI snapshot and the other edge of a conditional branch can share words."""
from dataclasses import replace
from itertools import permutations, product
import unittest

from sassllvm.allocation import LiveConflict, allocate
from sassllvm.lower import _copy
from sassllvm.model import Block, Inst, Kernel, Reg
from sassllvm.pipeline import retain_sites
from test_allocation_copies import constant
from test_allocation_words import repacked


def loop(width=1, *, split=False):
    regs = dict.fromkeys(("init", "saved", "old", "new"), Reg("R", width))
    entry = (constant("init", width), _copy("seed", "saved", "init", regs))
    read = _copy("read", "old", "saved", regs)
    add = "; ".join(f"IADD ${{0:{n}}},PT,${{1:{n}}},1" for n in range(width))
    update = Inst("update", add, ("new",), ("old",))
    save = _copy("save", "saved", "new", regs)
    exit_use = Inst("observe", "MOV RZ,${0:0}", uses=("new",))
    blocks = [Block("entry", entry, ("header",))]
    if split:
        blocks.append(Block("header", (read,), ("latch",)))
        blocks.append(Block("latch", (update, save), ("header", "exit")))
    else:
        blocks.append(Block("header", (read, update, save), ("header", "exit")))
    blocks.append(Block("exit", (exit_use,)))
    return Kernel("recurrence", (), regs, tuple(blocks))


def body(k, *ops):
    entry, header, done = k.blocks
    return replace(k, blocks=(entry, replace(header, instructions=ops), done))


class ExitViews(unittest.TestCase):
    def test_whole_results(self):
        for width, split in product((1, 2, 4), (False, True)):
            with self.subTest(width=width, split=split):
                k = loop(width, split=split)
                a = allocate(k, max_regs=width, pins={"new": 0, "saved": 0})
                self.assertEqual(a.pressure["R"], width)
                self.assertEqual(a.copy_aliases, {"new": "saved"})
                self.assertEqual(set(a.coalesced), {"seed", "read", "save"})
                apart = allocate(k, pins={"new": 4, "saved": 0})
                self.assertNotIn("save", apart.coalesced)
                self.assertFalse(apart.copy_aliases)

    def test_old_state_needs_independent_storage(self):
        k = loop()
        read, update, save = k.blocks[1].instructions
        # The old state is distinct from the newly computed value, even
        # though the latter is identical to the snapshot on the exit edge.
        observe = Inst("late", "MOV RZ,$0", uses=("old",))
        for edited in [body(k, read, replace(update, early=True), save),
                       body(k, read, update, save, observe)]:
            a = allocate(edited, pins={"saved": 0, "new": 0})
            self.assertNotEqual(a.bindings["old"], 0)
            with self.assertRaises(LiveConflict):
                allocate(edited, pins={"saved": 0, "new": 0, "old": 0})

    def test_unsafe_overlaps_fail_closed(self):
        k = loop()
        entry, header, done = k.blocks
        read, update, save = header.instructions
        seed = constant("new")
        # A bypass can supply an independent live-in. Also reject moves
        # past the old snapshot read, destructive writes, and locked sites.
        bypass = replace(entry, successors=("header", "exit"))
        cases = [replace(k, blocks=(bypass, header, done)),
                 body(k, seed, read, save),
                 body(k, read, update, save, seed),
                 body(k, read, replace(update, ties=((0, 0),)), save),
                 body(k, read, update, replace(save, early=True)),
                 body(k, read, update, Inst("jump", "EXIT", effect="branch"), save),
                 *(retain_sites(k, {site}) for site in ("seed", "read", "save"))]
        for index, edited in enumerate(cases):
            with self.subTest(index=index):
                with self.assertRaises(LiveConflict):
                    allocate(edited, pins={"saved": 0, "new": 0})

    def test_every_exit_permutation(self):
        k = loop(4)
        entry, header, done = k.blocks
        read, update, save = header.instructions
        for order in permutations(range(4)):
            # Extract in the latch, assemble the pairs in the successor.
            parts = repacked(order)
            ops = parts.instructions
            regs = k.regs | parts.regs
            del regs["new"]
            latch = replace(header, instructions=(
                replace(read, id="take"), replace(update, defs=("q",)), *ops[1:5], replace(save, uses=("q",))))
            edited = replace(k, regs=regs, blocks=(
                entry, latch, replace(done, instructions=ops[5:])))
            a = allocate(edited, pins={"saved": 8, "q": 8})
            self.assertEqual(a.copy_aliases["q"], "saved")
            for j, word in enumerate(order):
                self.assertEqual(a.bindings[f"s{j}"], 8 + word)
            for j, pair in enumerate(("lo", "hi")):
                first, second = order[2*j:2*j+2]
                if first % 2 == 0 and second == first+1:
                    self.assertEqual(a.word_aliases[pair], ("saved", first))
                    self.assertEqual(a.coalesced_words[pair], (0, 1))
                else:
                    self.assertNotIn(pair, a.word_aliases)
                    self.assertNotIn(pair, a.coalesced_words)


if __name__ == "__main__":
    unittest.main()

"""Opt-in CFG scoreboard sharing, capacity and corrupted controls on sm120."""
from itertools import product
from pathlib import Path
from random import Random
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe_schedule_fuzz as fuzz
from assembler import ScoreboardStream, import_sass
from assembler.cfg_scoreboards import Sharing, _histories, bounded_credits
from assembler.operand import Sched
from assembler.sass_cfg import ControlFlow, machine_control_flow
from assembler.scheduling_profile import ScoreboardEffects


OPTIONS = dict(cfg_scoreboards="bounded", scoreboard_pool=(5,))
SPLIT = "@P0 BRA #label(join); NOP; #def_label(join) "
FIRST = "LDG.E R8,[{R2,R3}]; "
SECOND = "LDG.E R9,[{R2,R3}]; "
READ = "IADD R10,PT,R8,R9;"
PAIR = FIRST + SPLIT + SECOND + READ


def controls(f):
    return [inst.complete_controls() for inst in f.instructions]


def change_req(f, changes):
    cs = controls(f)
    for pc, req in changes.items():
        cs[pc].req_bits = set(req)
    return f._with_controls(cs)


def pressure(width, uniform=False):
    """Each arm contributes up to width live claims to a single SB."""
    def loads(shift):
        return [f"LDG.E R{8+i},{fuzz.SRC}+{((i+shift) % width)*fuzz.ROW}];" for i in range(width)]

    branch = "BRA.U.ANY" if uniform else "BRA"
    body = ["BSSY B0,#label(join);", "ISETP.LT.U32.AND P3,PT,R4,16,PT;",
            f"@P3 {branch} #label(left);", *loads(1), "BRA #label(sync);"]
    left = loads(2)
    left[0] = "#def_label(left) " + left[0]
    body.extend(left)
    body.append("#def_label(sync) BSYNC B0;")
    body.extend(f"IADD3 R{8+i},PT,PT,R{8+i},1,RZ;" for i in range(width))
    body[-width] = "#def_label(join) " + body[-width]
    return body


def credit_graph(seed):
    """Abstract credit transitions, including skips, joins and arbitrary backedges."""
    rng = Random(seed)
    size = rng.randint(2, 8)
    histories = rng.choice((1, 2, 3, 4, 7, 8, 16, 21, 31, 32))
    blocks = []
    n = 0
    for _ in range(size):
        blocks.append(range(n, n + rng.randint(1, 7)))
        n = blocks[-1].stop
    succ = [(pc+1,) for pc in range(n-1)] + [()]
    for block in blocks:
        if rng.random() < .6:
            succ[block[-1]] += (rng.choice(blocks).start,)
    cfg = ControlFlow(succ, set(range(n)), blocks, False, sharing=Sharing(frozenset({0, 2, 5}), histories))
    ops, cs = [], []
    for _ in range(n):
        boards = rng.sample((0, 2, 5), 3)
        guarded = rng.random() < .32
        effective = rng.random() < .85
        count = rng.choices((0, 1, 2), weights=(4, 5, 2))[0] if effective else 0
        drains = {boards[-1]} if not guarded and not count and rng.random() < .16 else set()
        req = {sb for sb in boards if rng.random() < .14}
        if guarded:
            req.update(boards[:count])
        ops.append(SimpleNamespace(name="ordinary" if effective else "no_req",
                                   effects=ScoreboardEffects(wait_group=None if effective else "restricted"),
                                   guarded=guarded, depbar_drains=drains))
        cs.append(Sched(wr_sb=boards[0] if count else 7, rd_sb=boards[1] if count == 2 else 7, req_bits=req))
    return ops, cfg, cs


def exact_credit_check(ops, cfg, cs):
    """Visit every reachable (PC, count) for each board, without merging counts."""
    for sb in cfg.sharing.boards:
        pending, seen = [(0, 0)], set()
        while pending:
            pc, n = pending.pop()
            if (pc, n) in seen:
                continue
            seen.add((pc, n))
            op, c = ops[pc], cs[pc]
            reset = sb in op.depbar_drains or (op.name == "ordinary" and sb in c.req_bits)
            after = (0 if reset else n) + int(sb in (c.wr_sb, c.rd_sb))
            if after * cfg.sharing.histories > 63:
                return False
            for target in cfg.successors[pc]:
                pending.append((target, after))
                if op.guarded:
                    pending.append((target, n))
    return True


class SharingTests(unittest.TestCase):
    def test_credits_against_explicit_states(self):
        model = SimpleNamespace(groups={"restricted": set()})
        for seed in range(512):
            with self.subTest(seed=seed):
                ops, cfg, cs = credit_graph(seed)
                exact = exact_credit_check(ops, cfg, cs)
                before = [c.req_bits.copy() for c in cs]
                if exact:
                    bounded_credits(ops, cfg, cs, model)
                else:
                    with self.assertRaisesRegex(ValueError, "capacity exceeded"):
                        bounded_credits(ops, cfg, cs, model)
                self.assertEqual(before, [c.req_bits for c in cs])
                bounded_credits(ops, cfg, cs, model, repair=True)
                self.assertEqual(exact, before == [c.req_bits for c in cs])
                self.assertTrue(exact_credit_check(ops, cfg, cs))
                bounded_credits(ops, cfg, cs, model)

    def test_opt_in_and_encoded_snapshot(self):
        f = import_sass(PAIR)
        old = f.schedule(scoreboard_pool=(5,))
        new = f.schedule(**OPTIONS)
        new.verify_schedule()
        self.assertEqual(new.cfg_scoreboards, "bounded")
        self.assertEqual(old.cfg_scoreboards, "conservative")
        self.assertEqual([c.req_bits for c in controls(old)], [{5}, set(), set(), {5}, {5}])
        self.assertEqual([c.req_bits for c in controls(new)], [set(), set(), set(), set(), {5}])
        self.assertEqual(f.schedule(scoreboard_pool=(5,)).encode(), old.encode())
        self.assertTrue(all(not i.controls for i in f.instructions))
        with self.assertRaisesRegex(ValueError, "scoreboard reuse"):
            new.verify_schedule(cfg_scoreboards="conservative")
        with self.assertRaisesRegex(ValueError, "unknown CFG scoreboard policy"):
            f.schedule(cfg_scoreboards="unknown")
        for seed in range(4):
            retimed = new.randomize_schedule(seed=seed)
            retimed.verify_schedule()
            self.assertEqual([c.req_bits for c in controls(retimed)], [c.req_bits for c in controls(new)])
        # Text contains control words, but no entry contract or verifier policy.
        source = " ".join(line + ";" + fuzz._bracket(c)
                          for line, c in zip(PAIR.split(";")[:-1], controls(new), strict=True))
        imported = import_sass(source)
        self.assertEqual(imported.encode(), new.encode())
        imported.verify_schedule(cfg_scoreboards="bounded")
        with self.assertRaisesRegex(ValueError, "scoreboard reuse"):
            imported.verify_schedule()

    def test_reaching_hazards(self):
        for src, pc, reason in [
            (PAIR, 4, "GPR"),
            (FIRST + SPLIT + FIRST + READ, 3, "GPR"),
            ("STG.E [{R2,R3}],R8; " + SPLIT + "MOV R8,RZ;", 3, "GPR"),
            ("LDC R8,c[0x0][0x380]; " + SPLIT + SECOND + "MOV R10,R9; MOV R11,R8;", 5, "LDC"),
            (FIRST + SPLIT + "@P1 " + SECOND + READ, 3, "scoreboard reuse"),
            ("@P1 " + PAIR, 3, "scoreboard reuse"),
        ]:
            with self.subTest(src=src):
                f = import_sass(src).schedule(**OPTIONS)
                self.assertEqual(controls(f)[pc].req_bits, {5})
                with self.assertRaisesRegex(ValueError, f"missing req.*{reason}"):
                    change_req(f, {pc: []}).verify_schedule()

    def test_wait_cannot_transfer_between_paths(self):
        for mid in ("@P1 NOP;", "BSYNC B0;"):
            g = import_sass(FIRST + SPLIT + mid + " MOV R9,R8;").schedule(**OPTIONS)
            with self.assertRaisesRegex(ValueError, "missing req"):
                change_req(g, {3: [5], 4: []}).verify_schedule()
        g = import_sass(FIRST + SPLIT + "MOV R9,R8;").schedule(**OPTIONS)
        # The sibling bypasses the NOP entirely.
        with self.assertRaisesRegex(ValueError, r"path \(0, 1, 3\)"):
            change_req(g, {2: [5], 3: []}).verify_schedule()

    def test_reverse_consumer_order_needs_one_wait(self):
        # Both producers need a nonlocal wait. Visit the older producer
        # first but consume its value last in the first permutation.
        prefix = FIRST + SPLIT + SECOND + "BRA #label(end); #def_label(end) "
        for uses in ("MOV R11,R9; MOV R10,R8;", "MOV R10,R8; MOV R11,R9;"):
            g = import_sass(prefix + uses).schedule(**OPTIONS)
            self.assertEqual([c.req_bits for c in controls(g)[-2:]], [{5}, set()])
        # A new claim on the same board reopens the obligation.
        f = import_sass(FIRST + SPLIT + "MOV R10,R8; " + SECOND + "MOV R11,R9;")
        self.assertEqual([c.req_bits for c in controls(f.schedule(**OPTIONS))[-3:]], [{5}, set(), {5}])

    def test_descriptor_and_address_after_early_exit(self):
        # Reduced from Triton test_if[if]. The descriptor precedes the
        # branch, the 64-bit address is loaded only on the surviving path.
        f = import_sass("""
            LDCU.64 {UR4,UR5},c[0x0][0x358];
            BRA.U UP0,#label(done);
            @P0 EXIT;
            LDC.64 {R2,R3},c[0x0][0x388];
            LDG.E R8,desc[{UR4,UR5}][{R2,R3}];
            #def_label(done) EXIT;
        """)
        g = f.schedule(cfg_scoreboards="bounded", scoreboard_pool=(4,))
        cs = controls(g)
        self.assertEqual((cs[0].wr_sb, cs[3].wr_sb), (4, 4))
        self.assertEqual([c.req_bits for c in cs], [set(), set(), set(), set(), {4}, set()])
        self.assertEqual(fuzz.flow.scoreboard_counts(g)["cross_block"], 1)
        with self.assertRaisesRegex(ValueError, "missing req"):
            change_req(g, {4: []}).verify_schedule()

    def test_history_bounds(self):
        for shape, expected in zip(fuzz.flow.SHAPES, (2, 2, 32, 3, 32, 32), strict=True):
            case = fuzz.generate(1, 8, 2, .4, .3, .6, cfg=shape)
            f = import_sass("\n".join(case.body))
            self.assertEqual(_histories(f, machine_control_flow(f, "require")), expected)
        for src, expected in [
            # A transfer in ptxas padding can select the CFG allocator, but
            # cannot consume another history on a path that already exited.
            ("EXIT; #def_label(pad) BRA #label(pad); NOP;", 1),
            ("EXIT; #def_label(pad) @P0 BRA #label(pad); NOP;", 1),
            ("#def_label(h) NOP; @P0 BRA #label(h);", 32),
            ("#def_label(h) @P0 BRA.U.ANY #label(h); EXIT;", 1),
            ("#def_label(h) @P0 BRA.U.ALL #label(h); EXIT;", 1),
            ("#def_label(h) @P0 BRA.U.ANY P1,#label(h); EXIT;", 32),
            ("#def_label(h) BRA.U.ALL UP0,#label(h); EXIT;", 32),
            ("@P0 BRA #label(l); #def_label(l) EXIT;", 2),
            ("@P0 EXIT; @P1 EXIT; EXIT;", 3),
            ("@P0 EXIT; @P1 EXIT;", 3),
            ("@P0 BRA #label(l); NOP; #def_label(l) @P1 BRA #label(r); NOP; #def_label(r) EXIT;", 4),
        ]:
            f = import_sass(src)
            self.assertEqual(_histories(f, machine_control_flow(f, "require")), expected)

    def test_credit_limits(self):
        for width, uniform, limit in ((32, False, 31), (64, True, 63)):
            f = import_sass("\n".join(pressure(width, uniform))).schedule(**OPTIONS)
            loads = [i.id for i in f.instructions if i.mnemonic == "LDG"]
            self.assertEqual(len(loads), width*2)
            cs = controls(f)
            waits = [pc for pc in loads if cs[pc].req_bits]
            self.assertEqual(waits, [loads[limit], loads[-1]])
            for pc in waits:
                with self.assertRaisesRegex(ValueError, f"SB5 capacity exceeded.*limit {limit}"):
                    change_req(f, {pc: []}).verify_schedule()
            self.assertEqual(fuzz.flow.scoreboard_counts(f)["cross_block"], 0)

    def test_unreliable_carrier_cannot_reset_credits(self):
        for carrier in ("@P1 NOP;", "BSYNC B1;"):
            body = pressure(32)
            body.insert(34, carrier)
            g = import_sass("\n".join(body)).schedule(**OPTIONS)
            self.assertEqual(controls(g)[35].req_bits, {5})
            # Supply enough issue distance to isolate the capacity error.
            cs = controls(g)
            cs[33].stall = 2
            with self.assertRaisesRegex(ValueError, "capacity exceeded"):
                change_req(g._with_controls(cs), {34: [5], 35: []}).verify_schedule()

    def test_join_revisits_short_path(self):
        # The taken edge reaches the join first with zero credits in use.
        # The fall-through has many late reads and needs a second visit.
        for n in (30, 31):
            body = ("@P0 BRA #label(join); " + "STG.E [{R2,R3}],R8; " * n
                    + "#def_label(join) " + SECOND + "MOV R8,R9;")
            g = import_sass(body).schedule(**OPTIONS)
            self.assertEqual(controls(g)[-2].req_bits, {5} if n == 31 else set())
            self.assertEqual(fuzz.flow.scoreboard_counts(g)["cross_block"], int(n == 30))
            if n == 31:
                with self.assertRaisesRegex(ValueError, "capacity exceeded"):
                    change_req(g, {-2: []}).verify_schedule()

    def test_unconditional_branch_wait(self):
        g = import_sass(FIRST + "BRA #label(l); #def_label(l) " + SECOND + READ).schedule(**OPTIONS)
        self.assertEqual(fuzz.flow.scoreboard_counts(g)["cross_block"], 1)
        cs = controls(g)
        cs[0].stall = 2
        cs[1].req_bits = {5}
        g = g._with_controls(cs)
        g.verify_schedule()
        self.assertEqual(fuzz.flow.scoreboard_counts(g)["cross_block"], 0)

    def test_backedge(self):
        src = ("#def_label(h) " + SECOND + " MOV R10,R8; MOV R11,R9; BREV R8,R4; "
               "@P0 BRA.U.ANY #label(h); MOV R10,R8;")
        g = import_sass(src).schedule(**OPTIONS)
        self.assertEqual(fuzz.flow.scoreboard_counts(g)["backedge"], 1)
        self.assertEqual(controls(g)[0].req_bits, set())
        self.assertEqual(controls(g)[2].req_bits, set())
        # Moving the sole body wait one PC later still drains every
        # iteration. Isolate the missing RAW on the backedge from overflow.
        with self.assertRaisesRegex(ValueError, "missing req"):
            change_req(g, {1: [], 2: [5]}).verify_schedule()
        with self.assertRaisesRegex(ValueError, "missing req"):
            change_req(g, {5: []}).verify_schedule()
        varying = import_sass(src.replace("BRA.U.ANY", "BRA")).schedule(**OPTIONS)
        self.assertEqual(controls(varying)[0].req_bits, {5})
        with self.assertRaisesRegex(ValueError, "limit 1 per path"):
            change_req(varying, {0: []}).verify_schedule()

    def test_unbounded_loop_requires_a_wait(self):
        # No register conflict between iterations. The loop still accumulates
        # a read claim each time until the final overwrite outside the loop.
        f = import_sass("#def_label(h) STG.E [{R2,R3}],R8; @P0 BRA.U.ALL #label(h); MOV R8,1;")
        g = f.schedule(**OPTIONS)
        self.assertEqual(controls(g)[0].rd_sb, 5)
        self.assertEqual(controls(g)[0].req_bits, {5})
        with self.assertRaisesRegex(ValueError, "capacity exceeded"):
            change_req(g, {0: []}).verify_schedule()

    def test_protocols_and_fallback(self):
        for f in [import_sass(FIRST + SECOND + READ), import_sass(PAIR + " YIELD;"),
                  import_sass(PAIR + " BSYNC P1,B0;"), import_sass(PAIR + " @P1 BSYNC B0;"),
                  import_sass("BSSY P1,B0,#label(join); " + PAIR),
                  import_sass(PAIR + " BRX {R8,R9},0; EXIT;", indirect_targets={5: [6]}),
                  import_sass(PAIR + " CALL.ABS.NOINC {R10,R11}; NOP;"),
                  import_sass(PAIR + " FENCE.VIEW.ASYNC.S; MEMBAR.ALL.CTA;",
                              completion_waits={6: [(5, "wr_sb")]})]:
            a = f.schedule(scoreboard_count=2)
            b = f.schedule(scoreboard_count=2, cfg_scoreboards="bounded")
            self.assertEqual(a.encode(), b.encode())
        f = import_sass(FIRST + SPLIT + SECOND + "DEPBAR.LE SB5,1; " + READ)
        self.assertEqual(f.schedule(scoreboard_pool=(5,)).encode(), f.schedule(**OPTIONS).encode())
        # Full-list drain covers all preceding claims. A dedicated stream
        # retains its own binding while ordinary claims can share another SB.
        g = import_sass(FIRST + SPLIT + SECOND + "DEPBAR {5}; " + READ).schedule(**OPTIONS)
        self.assertTrue(all(not c.req_bits for c in controls(g)))
        stream = ScoreboardStream("copies", ((0, "wr_sb"),), (6,))
        f = import_sass("LDGDEPBAR; " + PAIR + " DEPBAR.LE SB2,1;", scoreboard_streams=[stream])
        g = f.schedule(**OPTIONS)
        g.verify_schedule()
        self.assertEqual(controls(g)[0].wr_sb, g.instructions[6].slots["sbidx"])
        self.assertNotEqual(controls(g)[0].wr_sb, 5)
        self.assertEqual(fuzz.flow.scoreboard_counts(g)["cross_block"], 1)


def single_board(cases, regs, boards):
    memory = cases[0].memory
    lines, spans = fuzz.layout(cases, regs)
    ref, image = fuzz.reference(lines, memory)
    images = {"reference": image}
    for sb, policy in product(boards, ("conservative", "bounded")):
        program = ref.copy()
        for case, (a, b) in zip(cases, spans, strict=True):
            g = import_sass("\n".join(case.body)).schedule(cfg_scoreboards=policy, scoreboard_pool=(sb,))
            g.verify_schedule()
            cs = controls(g)
            for inst, c in zip(g.instructions, cs, strict=True):
                if inst.mnemonic in ("LDG", "STG"):
                    assert (c.wr_sb, c.rd_sb) == ((sb, 7) if inst.mnemonic == "LDG" else (7, sb))
            if memory and policy == "bounded":
                # A single join wait must cover both the pre-split claim
                # and the claim on whichever arm a lane took.
                assert [i for i, c in enumerate(cs) if c.req_bits] == [len(cs)-2]
                assert cs[-2].req_bits == {sb}
            program[a:b] = [line + fuzz._bracket(c) for line, c in zip(case.body, cs, strict=True)]
            program[b:b+2] = fuzz.BODY_DRAINS
        images[f"{policy}.sb{sb}"] = fuzz.compile_image(program, memory)
    snapshots = {}
    inputs = b"".join(case.inputs for case in cases)
    diff = fuzz.compare_cfg(images, cases, regs, 32, inputs, snapshots, 60)
    assert diff is None, diff
    return snapshots["reference"]


def mixed_claims():
    # Both stores have lane-private destinations. The harness rotates the
    # immutable LDG stripes across launches to vary completion times.
    cases = []
    specs = list(product(("wr", "rd"), ("wr", "rd"), (False, True)))
    for index, (first, second, swap) in enumerate(specs):
        case = fuzz.generate(index, 8, 0, 0, 0, 0)
        case.memory = True
        case.init.extend(f"MOV {r},RZ;" for r in fuzz.mem.CAPTURES)
        before = ("LDG.E R8,desc[{UR4,UR5}][{R136,R137}];" if first == "wr"
                  else "STG.E desc[{UR4,UR5}][{R142,R143}],R8;")
        def arm(left):
            if second == "rd":
                return [f"IADD3 R9,PT,PT,R9,{2 if left else 1},RZ;",
                        "STG.E desc[{UR4,UR5}][{R144,R145}],R9;"]
            pair = "{R138,R139}" if left else "{R136,R137}"
            return [f"LDG.E R9,desc[{{UR4,UR5}}][{pair}+0x100];"]

        uses = [f"IADD3 R{r},PT,PT,R{r},1,RZ;" for r in ((9, 8) if swap else (8, 9))]
        left = arm(True)
        left[0] = f"#def_label(left{index}) " + left[0]
        case.body = [f"BSSY B0,#label(join{index});", before, f"@P2 BRA #label(left{index});",
                     *arm(False), f"BRA #label(sync{index});", *left, f"#def_label(sync{index}) BSYNC B0;",
                     f"#def_label(join{index}) " + uses[0], uses[1]]
        cases.append(case)

    data = single_board(cases, 8, range(6))
    rows = fuzz.outputs(8, memory=True)
    for index, (case, (first, second, _)) in enumerate(zip(cases, specs, strict=True)):
        start = index * len(rows) * fuzz.ROW
        stores = start + rows.index("STG.primary.0") * fuzz.ROW
        for lane in range(32):
            x, = struct.unpack_from("<I", case.inputs, lane*4)
            y, = struct.unpack_from("<I", case.inputs, fuzz.ROW + lane*4)
            cold = 0x41000000 + lane
            x = cold if first == "wr" else x
            y = cold + 32*(lane < 16) if second == "wr" else (y + 1 + (lane < 16)) & 0xffffffff
            for slot, (kind, word) in enumerate(((first, x), (second, y))):
                got, = struct.unpack_from("<I", data, start + slot*fuzz.ROW + lane*4)
                stored, = struct.unpack_from("<I", data, stores + slot*512 + lane*16)
                assert got == (word+1) & 0xffffffff and stored == (word if kind == "rd" else 0)
    print("wr/rd claim pairs across both arms and both consumer orders passed on SB0..5")


def gpu():
    for width, uniform in ((32, False), (64, True)):
        case = fuzz.generate(0, width, 0, 0, 0, 0)
        case.body = pressure(width, uniform)
        data = single_board([case], width, (5,))
        # Check both divergent arms, and the single group selected by ANY.
        expected = []
        for row in range(width):
            for lane in range(32):
                source = (row + (2 if uniform or lane < 16 else 1)) % width
                word, = struct.unpack_from("<I", case.inputs, source*fuzz.ROW + 4*lane)
                expected.append((word + 1) & 0xffffffff)
        assert data.startswith(struct.pack(f"<{len(expected)}I", *expected))
    print("single-counter CFG pressure and CPU lane oracle passed")
    mixed_claims()


if __name__ == "__main__":
    if "--gpu" in sys.argv:
        sys.argv.remove("--gpu")
        gpu()
    unittest.main()

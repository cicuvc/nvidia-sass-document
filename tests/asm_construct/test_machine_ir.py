"""CPU tests for importing physical sm120 SASS and reconstructing register SSA."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import ScoreboardStream, assemble_flat, assemble_kernel, import_sass, schedule_sass
from assembler.machine_ir import Edge, RelativeTarget
from assembler.sass_matcher import MatchError


def origins(ssa, i, word):
    return {v.site for v in ssa.origins(ssa.reads[i, word])}


class MachineIRTest(unittest.TestCase):
    def test_ulepc_issue_and_uniform_pair(self):
        for op in ("ULEPC {UR12,UR13}", "ULEPC {UR12,UR13},0x40", "ULEPC.REL {UR12,UR13},0x40"):
            with self.subTest(op=op):
                f = import_sass(f"BAR.SYNC.DEFER_BLOCKING 0; {op}; UMOV UR2,UR13;").schedule()
                f.verify_schedule()
                bar, pc, _ = f.instructions
                self.assertEqual(bar.controls["stall"], 6)
                self.assertEqual(pc.writes, {("UGPR", 12): {"URd"}, ("UGPR", 13): {"URd"}})
                self.assertEqual(pc.controls["stall"], 2)

    def test_p2r_masked_predicate_reads(self):
        for mask in (0, 0x80, 0x85, 0x120, 0xff):
            with self.subTest(mask=mask):
                inst, = import_sass(f"@P3 P2R.B2 R8,PR,R6,{mask};").instructions
                expected = {("GPR", 6): {"Ra"}, ("PRED", 3): {"Pg"}}
                for p in range(7):
                    if mask & (1 << p):
                        expected.setdefault(("PRED", p), set()).add("PR_PRED")
                self.assertEqual(inst.reads, expected)

        for operand, key, role in (("R2", ("GPR", 2), "Rb"), ("UR2", ("UGPR", 2), "URb")):
            inst, = import_sass(f"P2R R8,PR,RZ,{operand};").instructions
            expected = {("PRED", p): {"PR_PRED"} for p in range(7)}
            self.assertEqual(inst.reads, {**expected, key: {role}})
        simple, = import_sass("P2R R8,PR;").instructions
        self.assertEqual(simple.reads, {("PRED", p): {"PR_PRED"} for p in range(7)})

        producer = "ISETP.NE.AND P3,PT,R1,RZ,PT;"
        for consumer, gap in (("P2R R8,PR,RZ,0x20;", 1), ("P2R R8,PR,RZ,0x8;", 14),
                              ("@P3 P2R R8,PR,RZ,0x20;", 14)):
            scheduled = import_sass(producer + consumer).schedule()
            scheduled.verify_schedule()
            self.assertEqual(scheduled.instructions[0].controls["stall"], gap)

    def test_87a_poll(self):
        src = """
          SYNCS.PHASECHK.TRANS64.TRYWAIT P0, [R2+URZ+0x90], R3;[1:7:{}:2:0]
          @!P0 BRA #label(slow);[7:7:{1}:5:0]
          #def_label(done)
          EXIT;[7:7:{}:5:0]
          #def_label(slow)
          SYNCS.PHASECHK.TRANS64.TRYWAIT P0, [R2+URZ+0x90], R3;[1:7:{}:2:0]
          @!P0 NANOSLEEP.SYNCS 0x989680;[7:7:{1}:5:0]
          @!P0 SYNCS.PHASECHK.TRANS64 P0, [R2+URZ+0x90], R3;[1:7:{}:2:0]
          @!P0 BRA #label(slow);[7:7:{1}:5:0]
          BRA #label(done);[7:7:{}:5:0]
        """
        f = import_sass(src, controls="observed")
        self.assertEqual(f.encode(), assemble_flat(src))
        self.assertEqual(f.instructions[1].slots["sImm"], RelativeTarget(3, "slow"))
        self.assertEqual(f.instructions[1].edges, (Edge("branch", 3), Edge("next", 2)))
        self.assertEqual(f.instructions[1].controls["req_bits"], {1})
        p = ("PRED", 0)
        ssa = f.register_ssa()
        self.assertEqual(origins(ssa, 1, p), {0})
        self.assertEqual(origins(ssa, 4, p), {3})
        self.assertEqual(origins(ssa, 5, p), {3})
        self.assertEqual(origins(ssa, 6, p), {3, 5})
        self.assertIs(ssa.exec_value(f.instructions[5]), ssa.definitions[3, p])
        self.assertIs(ssa.exec_value(f.instructions[6]), ssa.reads[6, p])
        self.assertNotIn(p, f.instructions[5].data_reads)
        wait = next(e for e in f.instructions[5].description["events"]
                    if e["kind"] == "scoreboard.ordinary_wait")
        self.assertEqual(wait["guard"], "issue_group")
        self.assertEqual(f.instructions[5].reads[p], {"Pg"})
        self.assertEqual(f.instructions[5].writes[p], {"Pu"})

    def test_physical_words_and_partial_write(self):
        f = import_sass("""LDG.E.128 {R32,R33,R34,R35}, desc[{UR4,UR5}][{R2,R3}];
                 @P0 MOV R33, R7; STG.E.128 [{R2,R3}], {R32,R33,R34,R35}; @UP0 UMOV UR3, UR4;""")
        ssa = f.register_ssa()
        for r in (32, 34, 35):
            self.assertEqual(origins(ssa, 2, ("GPR", r)), {0})
        word = ("GPR", 33)
        self.assertEqual(origins(ssa, 2, word), {0, 1})
        self.assertNotIn((1, word), ssa.reads)  # preserve old lanes without an RF read
        self.assertIn((3, ("UPRED", 0)), ssa.reads)

    def test_hmnmx2_and_hsetp2_effects(self):
        f = import_sass("""
            MOV32I R2, 0x3c003c00;
            MOV32I R5, 0x40004000;
            HMNMX2 R5, R2.H0_H0, R5.H0_H0, !PT;
            SHF.L.U32 R9, R5, 0x10, RZ;
            HMNMX2.BF16_V2 R0, R2.H0_H0, R5.H0_H0, !PT;
            SHF.L.U32 R10, R0, 0x10, RZ;
        """)
        hmnmx = f.instructions[2]
        self.assertEqual(hmnmx.reads, {("GPR", 2): {"Ra"}, ("GPR", 5): {"Rb"}})
        self.assertEqual(hmnmx.writes, {("GPR", 5): {"Rd"}})
        self.assertEqual((hmnmx.slots["Pp"], hmnmx.slots["Pp_not"]), (7, 1))
        self.assertEqual(f.instructions[4].writes, {("GPR", 0): {"Rd"}})
        g = f.schedule()
        g.verify_schedule()
        self.assertGreaterEqual(g.instructions[2].controls["stall"], 4)
        self.assertGreaterEqual(g.instructions[4].controls["stall"], 4)

        single = import_sass(
            "HSETP2.LEU.XOR P1,PT,R2.H0_H0,R2.H1_H1,P0;[7:7:{}:1:0:5] "
            "SEL R12,R2,R7,P1;")
        hsetp = single.instructions[0]
        self.assertEqual(hsetp.reads, {
            ("GPR", 2): {"Ra", "Rc"}, ("PRED", 0): {"Pp"}})
        self.assertEqual(hsetp.writes, {("PRED", 1): {"Pu"}})
        self.assertEqual(hsetp.reuse_slots, ("Ra", "Rc"))
        ssa = single.register_ssa()
        self.assertEqual({v.site for v in ssa.origins(ssa.reads[1, ("PRED", 1)])}, {0})
        single.schedule().verify_schedule()

        both = import_sass(
            "HSETP2.GT.AND P0,P1,R2,R3,PT; "
            "SEL R2,RZ,0x1,!P0; SEL R18,RZ,0x1,!P1;")
        hsetp2 = both.instructions[0]
        self.assertEqual(hsetp2.writes, {
            ("PRED", 0): {"Pu"}, ("PRED", 1): {"Pv"}})
        ssa = both.register_ssa()
        self.assertEqual({v.site for v in ssa.origins(ssa.reads[1, ("PRED", 0)])}, {0})
        self.assertEqual({v.site for v in ssa.origins(ssa.reads[2, ("PRED", 1)])}, {0})
        both.schedule().verify_schedule()

    def test_f2fp_half_source_and_viadd(self):
        src = """
            F2FP.F16.E4M3.UNPACK_B R4,R4.H1;[7:7:{}:2:0]
            VIADD.U32 R5,R4,0x10;[7:7:{}:5:1]
            IADD3 R6,R5,RZ,RZ;[7:7:{}:1:0]
        """
        f = import_sass(src)
        f2fp, viadd = f.instructions[:2]
        self.assertEqual(f2fp.form, "f2fp_8b_upconvert__RRR")
        self.assertEqual(f2fp.slots["extract_B"], 1)
        self.assertEqual(f2fp.reads, {("GPR", 4): {"Rb"}})
        self.assertEqual(viadd.form, "viadd__RuIR_RIR")
        self.assertEqual(viadd.reads, {("GPR", 4): {"Ra"}})
        self.assertEqual(viadd.writes, {("GPR", 5): {"Rd"}})
        self.assertEqual(f.encode()[0], (0x00000004FF04723E, 0x000FE400030006FF))
        f.schedule().verify_schedule()

    def test_f2f_half_source_and_frnd(self):
        f = import_sass("F2F.BF16.F16 R29,R0.H1;[7:0:{}:1:0]")
        f2f, = f.instructions
        self.assertEqual(f2f.form, "f2f_f32_upconvert__RRR_RRR")
        self.assertEqual(f2f.slots["hsel"], 1)
        self.assertEqual(f2f.reads, {("GPR", 0): {"Rb"}})
        self.assertEqual(f2f.writes, {("GPR", 29): {"Rd"}})
        self.assertEqual(f.encode()[0],
                         (0x10000000001D7304, 0x0001E20000102000))

        bare = import_sass("FRND R3,R3;[0:7:{}:1:0]")
        self.assertEqual(bare.instructions[0].form, "frnd__f32_R")
        self.assertEqual(bare.encode()[0], (0x0000000300037307, 0x000E220000201000))

        f32 = import_sass("FRND.F32.FLOOR R9,R8;[3:7:{}:1:0]")
        self.assertEqual(f32.instructions[0].reads, {("GPR", 8): {"Rb"}})
        self.assertEqual(f32.instructions[0].writes, {("GPR", 9): {"Rd"}})
        f32.schedule().verify_schedule()

        f64 = import_sass("FRND.F64.FLOOR {R8,R9},{R10,R11};[3:7:{}:1:0]")
        self.assertEqual(f64.instructions[0].reads, {
            ("GPR", 10): {"Rb"}, ("GPR", 11): {"Rb"}})
        self.assertEqual(f64.instructions[0].writes, {
            ("GPR", 8): {"Rd"}, ("GPR", 9): {"Rd"}})
        f64.schedule().verify_schedule()

    def test_fp64_high32_immediate(self):
        dadd = import_sass(
            "DADD {R4,R5},{R4,R5},0f7f800000;[0:7:{}:2:0]")
        self.assertEqual(dadd.encode()[0],
                         (0x7FF0000004047429, 0x000E240000000000))

        finite = import_sass(
            "DADD {R4,R5},{R4,R5},0f43380000;[0:7:{}:2:0]")
        self.assertEqual(finite.encode()[0],
                         (0x4338000004047429, 0x000E240000000000))

        dsetp = import_sass(
            "DSETP.GTU.AND P0,PT,|{R2,R3}|,0f7f800000,PT;[0:7:{}:2:0]")
        self.assertEqual(dsetp.encode()[0],
                         (0x7FF000000200742A, 0x000E240003F0C200))

        nan_payload = import_sass(
            "DMUL {R2,R3},{R6,R7},0f7fe00000;[0:7:{}:1:0]")
        self.assertEqual(nan_payload.encode()[0],
                         (0x7FE0000006027828, 0x000E220000000000))

        # The packed-half immediate path must keep raw f32 bits rather than
        # converting them as an FP64 high-word immediate.
        hfma2 = import_sass(
            "HFMA2 R1,R2,0f3f803f80,-R3;[7:7:{}:5:1]")
        self.assertEqual(hfma2.encode()[0],
                         assemble_flat("HFMA2 R1,R2,0f3f803f80,-R3;[7:7:{}:5:1]")[0])

    def test_threshold_stream_on_loop_and_join(self):
        f = import_sass("""
            #def_label(head) @P0 BRA #label(right);
            LDGDEPBAR; BRA #label(join);
            #def_label(right) LDGDEPBAR;
            #def_label(join) DEPBAR.LE SB2, UR4, {3};
            @P1 BRA #label(head); EXIT;
        """, scoreboard_streams=[ScoreboardStream('copies', ((1, 'wr_sb'), (3, 'wr_sb')), (4,))])
        g = f.schedule()
        g.verify_schedule()
        self.assertEqual(f.instructions[4].slots['sbidx'], 2)
        self.assertEqual([g.instructions[i].controls['wr_sb'] for i in (1, 3)], [2, 2])
        wait = g.instructions[4]
        self.assertEqual((wait.slots['sbidx'], wait.slots['URb'], wait.slots['scoreboard_list']), (2, 4, 8))
        self.assertIn(('UGPR', 4), wait.reads)
        self.assertIn('claims=[i1.wr_sb, i3.wr_sb] threshold_waits=[i4]', g.to_mir())
        c = wait.controls
        mask = ','.join(map(str, sorted(c['req_bits'])))
        expected = assemble_flat(f"DEPBAR.LE SB2, UR4, {{3}};[7:7:{{{mask}}}:{c['stall']}:{c['yield_val']}]")
        self.assertEqual(g.encode()[4], expected[0])
        bad = replace(g, instructions=(*g.instructions[:4], replace(wait, slots={**wait.slots, 'sbidx': 5}),
                                       *g.instructions[5:]))
        for check in (bad.verify_schedule, bad.encode):
            with self.assertRaisesRegex(ValueError, 'threshold operand'):
                check()

    def test_threshold_streams_and_register_completion(self):
        source = """LDG.E R8,[{R2,R3}]; LDG.E R9,[{R4,R5}];
                    LDG.E R11,[{R6,R7}]; DEPBAR.LE SB4,1; DEPBAR.LE SB4,0;
                    MOV R10,R8; MOV R12,R11;"""
        a = ScoreboardStream('loads', ((0, 'wr_sb'), (1, 'wr_sb')), (3,))
        b = ScoreboardStream('other', ((2, 'wr_sb'),), (4,))
        g = import_sass(source, scoreboard_streams=(a, b)).schedule()
        g.verify_schedule()
        sb, other = (g.instructions[i].slots['sbidx'] for i in (3, 4))
        self.assertNotEqual(sb, other)
        self.assertEqual([g.instructions[i].controls['wr_sb'] for i in (0, 1, 2)], [sb, sb, other])
        self.assertIn(sb, g.instructions[5].controls['req_bits'])
        self.assertNotIn(other, g.instructions[6].controls['req_bits'])
        with self.assertRaisesRegex(ValueError, 'unique threshold wait'):
            import_sass(source, scoreboard_streams=(a, replace(b, waits=(3,))))

    def test_source_release_stream_and_encoding_constraint(self):
        src = 'STG.E [{R2,R3}],R8;[7:5:{}:1:0] DEPBAR.LE SB2,0,{3}; MOV R8,1;'
        stream = ScoreboardStream('stores', ((0, 'rd_sb'),), (1,))
        g = import_sass(src, scoreboard_streams=(stream,)).schedule()
        g.verify_schedule()
        self.assertEqual(g.instructions[1].slots['sbidx'], 2)
        self.assertEqual(g.instructions[0].controls['stall'], 1)
        self.assertNotIn(2, g.instructions[2].controls['req_bits'])
        self.assertEqual(import_sass(src.replace('[7:5:', '[7:3:'), scoreboard_streams=(stream,)).schedule().encode(),
                         g.encode())

    def test_unpinned_events_across_blocks(self):
        loads = ' '.join(f'LDG.E R{r},[{{R2,R3}}];' for r in range(8, 14))
        uses = ' '.join(f'MOV R20,R{r};' for r in range(8, 14))
        f = import_sass(loads + ' @P0 BRA #label(exit); ' + uses + ' #def_label(exit) EXIT;')
        g = f.schedule()
        g.verify_schedule()
        self.assertEqual({i.controls['wr_sb'] for i in g.instructions[:6]}, set(range(6)))
        for i in range(6):
            self.assertIn(g.instructions[i].controls['wr_sb'], g.instructions[7 + i].controls['req_bits'])

    def test_unpinned_protocol_completion(self):
        f = import_sass('FENCE.VIEW.ASYNC.S; SYNCS.EXCH.64 URZ,[UR9],UR4; MEMBAR.ALL.CTA;',
                        completion_waits={1: [[0, 'wr_sb']], 2: [[1, 'wr_sb']]})
        g = f.schedule()
        g.verify_schedule()
        self.assertIn('completion_wait i2 [i1.wr_sb]', g.to_mir())
        for pc in (1, 2):
            self.assertIn(g.instructions[pc - 1].controls['wr_sb'], g.instructions[pc].controls['req_bits'])
        consumer = g.instructions[2]
        bad = replace(consumer, controls=dict(consumer.controls, req_bits=frozenset()))
        with self.assertRaisesRegex(ValueError, 'completion i1.wr_sb'):
            replace(g, instructions=(*g.instructions[:2], bad)).verify_schedule()

        f = import_sass('FENCE.VIEW.ASYNC.S; NOP; BSYNC B0;', completion_waits={2: ((0, 'wr_sb'),)})
        g = f.schedule()
        g.verify_schedule()
        self.assertIn(g.instructions[0].controls['wr_sb'], g.instructions[1].controls['req_bits'])
        self.assertFalse(g.instructions[2].controls['req_bits'])
        with self.assertRaisesRegex(ValueError, 'cannot encode wr_sb'):
            import_sass('NOP; NOP;', completion_waits={1: ((0, 'wr_sb'),)}).schedule()

    def test_credit_capacity_on_unpinned_stream(self):
        n = 64
        f = import_sass('LDG.E RZ,[{R2,R3}]; ' * n + 'DEPBAR.LE SB0,1;',
                        scoreboard_streams=(ScoreboardStream('reads', tuple((pc, 'wr_sb') for pc in range(n)),
                                                             (n,)),))
        g = f.schedule()
        g.verify_schedule()
        sb = g.instructions[n].slots['sbidx']
        self.assertEqual(g.instructions[n - 1].controls['req_bits'], {sb})
        self.assertTrue(all(i.controls['wr_sb'] == sb for i in g.instructions[:n]))

    def test_threshold_limits_remaining_credits(self):
        commit = 'LDGDEPBAR; '
        f = import_sass(commit * 63 + 'DEPBAR.LE SB2,1; ' + commit * 63)
        g = f.schedule()
        self.assertTrue(all(not i.controls['req_bits'] for i in g.instructions[:-1]))
        self.assertEqual(g.instructions[-1].controls['req_bits'], {2})
        g.verify_schedule()

    def test_native_threshold_stream_import(self):
        commit = 'LDGDEPBAR;[3:7:{}:1:0] '
        wait = 'DEPBAR.LE SB3,1;[7:7:{}:4:0] '
        f = import_sass(commit + wait)
        self.assertEqual(f.scoreboard_streams, (ScoreboardStream('copy-group', ((0, 'wr_sb'),), (1,)),))
        self.assertEqual(f.encode(), assemble_flat(commit + wait))
        incoming = import_sass(wait + commit)
        self.assertEqual(incoming.scoreboard_streams, ())
        with self.assertRaisesRegex(ValueError, 'declared scoreboard_streams'):
            incoming.schedule()
        self.assertEqual(import_sass('LDGDEPBAR; ' + wait).scoreboard_streams, f.scoreboard_streams)
        mixed = import_sass(commit + 'LDG.E R8,[{R4,R5}];[3:7:{}:1:0] ' + wait)
        self.assertEqual(mixed.scoreboard_streams[0].claims, ((0, 'wr_sb'), (1, 'wr_sb')))
        mixed.schedule().verify_schedule()
        src = commit + wait + 'DEPBAR {3};[7:7:{}:4:0]'
        self.assertEqual(import_sass(src).schedule().instructions[0].controls['wr_sb'], 3)

    def test_native_full_waits_survive_erasure_and_recolor(self):
        f = import_sass('LDGDEPBAR;[3:7:{}:1:0] LDGDEPBAR;[4:7:{}:1:0] '
                        'DEPBAR.LE SB3,1;[7:7:{}:4:0] @!PT MOV R5,R6;[7:7:{3,4}:1:0] '
                        'LDGDEPBAR;[4:7:{4}:1:0] NOP;[7:7:{4}:1:0]')
        a, b = f.scoreboard_streams
        self.assertEqual((a.waits, a.full_waits, b.waits, b.full_waits), ((2,), (3,), (), (3, 4, 5)))
        insts = [replace(i, controls={}) for i in f.instructions]
        insts[2] = replace(insts[2], slots=dict(insts[2].slots, sbidx=5), _analyzed_binding=None)
        g = replace(f, instructions=tuple(insts)).schedule()
        g.verify_schedule()
        x, y = [i.controls['wr_sb'] for i in g.instructions[:2]]
        self.assertEqual(x, 5)
        self.assertNotIn(y, (3, 4, 5))
        self.assertEqual(g.instructions[3].controls['req_bits'], {x, y})
        self.assertEqual(g.instructions[4].controls['req_bits'], {y})
        self.assertEqual(g.instructions[4].controls['wr_sb'], y)
        self.assertGreaterEqual(g.instructions[4].controls['stall'], 2)
        self.assertFalse(g.instructions[2].controls['req_bits'])
        bad = replace(g.instructions[3], controls=dict(g.instructions[3].controls, req_bits={x}))
        with self.assertRaisesRegex(ValueError, 'full wait'):
            replace(g, instructions=(*g.instructions[:3], bad, *g.instructions[4:])).verify_schedule()

    def test_list_only_copy_and_ambiguous_bare_commits(self):
        for src in ('LDGDEPBAR; DEPBAR {3};', 'LDGDEPBAR;[3:7:{}:1:0] DEPBAR {3};'):
            f = import_sass(src)
            self.assertEqual(f.scoreboard_streams[0].list_waits, (1,))
            g = replace(f, instructions=tuple(replace(i, controls={}) for i in f.instructions)).schedule()
            self.assertEqual(g.instructions[0].controls['wr_sb'], 3)
            self.assertFalse(g.instructions[1].controls['req_bits'])
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            schedule_sass('LDGDEPBAR; DEPBAR.LE SB1,1; DEPBAR.LE SB2,0;')

    def test_linear_text(self):
        f = import_sass("""#def_label(loop) @P0 MOV R3,R4;[7:7:{}:1:0]
                           MOV R5,R3; @!P0 BRA #label(loop); EXIT; NOP;""")
        text = f.to_mir()
        self.assertRegex(text, r"%\d+@P0 = PHI .*\[bb\.0, %\d+\]")
        self.assertRegex(text, r"%\d+@R3 = MOV exec=%\d+, .*wait=\[\]")
        self.assertRegex(text, r"(%\d+)@R3 = MERGE_WRITTEN %\d+, %\d+\n  %\d+@R5 = MOV .*=\1\b")
        self.assertIn("sImm=bb.0", text)
        self.assertIn("bb.4 [unreachable]:", text)
        self.assertEqual(f.to_mir(), text)
        self.assertNotIn("PHI", f.to_mir(ssa=False))
        raw = import_sass("BRX {R4,R5},0;").to_mir(ssa=False)
        self.assertIn('needs=["indirect_targets"]', raw)
        observed = import_sass("FFMA R7,R2,R9,0f3f800000;[7:7:{3}:5:1]", controls="observed")
        self.assertIn("wait=[sb3], stall=5, yield=1", observed.to_mir())

    def test_exec_operand_and_explicit_predicate_alias(self):
        bracket = "[7:7:{}:5:0]"
        body = "@!P0 BRA P0,#label(end); #def_label(end) EXIT;"
        f = import_sass(body.replace(";", ";" + bracket))
        branch, _ = f.instructions
        p = ("PRED", 0)
        self.assertEqual(branch.exec.connector, "Pg")
        self.assertTrue(branch.exec.negated)
        self.assertEqual(branch.data_reads[p], {"Pp"})
        self.assertEqual(branch.reads[p], {"Pg", "Pp"})
        self.assertNotIn("Pg", branch.slots)
        ssa = f.register_ssa()
        self.assertIs(ssa.exec_value(branch), ssa.reads[0, p])
        self.assertRegex(f.to_mir(), r"BRA exec=!(%\d+), Pp=\1\b")
        self.assertIn("BRA exec=!P0, Pp=P0", f.to_mir(ssa=False))
        # Rebind just exec. The explicit Pp operand must keep P0.
        changed = replace(branch, exec=replace(branch.exec, index=2, negated=False))
        rebound = replace(f, instructions=(changed, f.instructions[1]))
        self.assertEqual(changed.reads[p], {"Pp"})
        self.assertEqual(changed.reads["PRED", 2], {"Pg"})
        expected = body.replace("@!P0", "@P2").replace(";", ";" + bracket)
        self.assertEqual(rebound.encode(), assemble_flat(expected))

    def test_exec_constants_uniform_and_group_controls(self):
        for opcode, slot, file, prefix in (("MOV R3,R4", "Pg", "PRED", "P"),
                                           ("UMOV UR3,UR4", "UPg", "UPRED", "UP")):
            for guard, literal in (("", True), ("@" + prefix + "T ", True),
                                   ("@!" + prefix + "T ", False), ("@!" + prefix + "0 ", None)):
                source = guard + opcode + ";[7:7:{}:1:0]"
                f = import_sass(source)
                inst, = f.instructions
                self.assertEqual(f.encode(), assemble_flat(source))
                self.assertEqual(inst.exec.connector, slot)
                self.assertIs(inst.exec.literal, literal)
                if literal is None:
                    self.assertEqual(inst.reads[file, 0], {slot})
                    self.assertEqual(f.register_ssa().exec_value(inst).word, (file, 0))
                else:
                    self.assertIsNone(f.register_ssa().exec_value(inst))
                    self.assertNotIn((file, 7), inst.reads)
                    self.assertEqual("exec=!" + prefix + "T" in f.to_mir(), not literal)
        for op in ("LDGDEPBAR", "DEPBAR.LE SB0,0"):
            source = "@!P2 " + op + ";[7:7:{}:1:0]"
            f = import_sass(source)
            inst, = f.instructions
            self.assertFalse(inst.exec.consulted)
            self.assertIsNone(f.register_ssa().exec_value(inst))
            self.assertNotIn(("PRED", 2), inst.reads)
            self.assertIn("exec=!P2", f.to_mir())
            self.assertEqual(f.encode(), assemble_flat(source))

    def test_cfg_entry_loop_and_diamond(self):
        f = import_sass("""
          #def_label(head) MOV R8, R4;
          @P0 BRA #label(right);
          MOV R4, R5; BRA #label(join);
          #def_label(right) MOV R4, R6;
          #def_label(join) MOV R9, R4; @P1 BRA #label(head); EXIT;
          MOV R4, 99;
        """)
        ssa = f.register_ssa()
        self.assertEqual(origins(ssa, 5, ("GPR", 4)), {2, 4})
        self.assertEqual(origins(ssa, 0, ("GPR", 4)), {None, 2, 4})
        self.assertNotIn((8, ("GPR", 4)), ssa.definitions)
        self.assertEqual(len(f.instructions), 9)

    def test_controls(self):
        f = import_sass("NOP; NOP;[7:7:{}:1:0]")
        self.assertEqual(f.instructions[0].controls, {})
        self.assertEqual(f.instructions[1].controls["req_bits"], set())
        for src in ("NOP;[?:?:{}:?:?]", "NOP;[7:7:{2,?}:1:0]"):
            with self.assertRaisesRegex(ValueError, "partial control brackets"):
                import_sass(src)
            with self.assertRaisesRegex(ValueError, "partial control brackets"):
                schedule_sass(src)
        self.assertNotIn("req_bit_set", f.instructions[0].slots)
        with self.assertRaisesRegex(ValueError, "i0: missing controls"):
            f.encode()
        src = "FFMA R4, R5, R6, R7;[7:7:{}:1:0:4]"
        self.assertEqual(import_sass(src).encode(), assemble_flat(src))

    def test_reschedule_replaces_the_entire_observed_control_word(self):
        native = ("LDG.E R8,[{R2,R3}];[5:4:{3}:11:1] "
                  "FFMA R9,R8,R4,R5;[7:7:{5}:3:0:1]")
        bare = "LDG.E R8,[{R2,R3}]; FFMA R9,R8,R4,R5;"
        f = import_sass(native)
        self.assertEqual(f.encode(), assemble_flat(native))
        fresh = assemble_flat(bare, auto_schedule=True)
        self.assertNotEqual(f.encode(), fresh)
        self.assertEqual(f.schedule().encode(), fresh)
        self.assertEqual(assemble_flat(native, auto_schedule=True), fresh)
        self.assertEqual(assemble_flat(schedule_sass(native)), fresh)
        with self.assertRaisesRegex(ValueError, "observations"):
            import_sass(native, controls="pinned")

    def test_schedule_and_verify_from_ir(self):
        from assembler.catalog_v2 import sm120_backend
        src = ("LDG.E R8,[{R2,R3}];[3:7:{}:1:0] @P0 BRA #label(join); "
               "MOV R5,R8; #def_label(join) MOV R6,R8; EXIT;")
        f = import_sass(src)
        expected = assemble_flat(schedule_sass(src))
        matcher, _ = sm120_backend()
        with patch.object(matcher, "match", side_effect=AssertionError("rebound SASS")):
            scheduled = f.schedule()
            self.assertEqual(scheduled.encode(), expected)
            scheduled.verify_schedule()
        self.assertEqual(f.instructions[0].controls["wr_sb"], 3)
        self.assertNotEqual(scheduled.instructions[0].controls["wr_sb"], 3)
        consumer = scheduled.instructions[3]
        self.assertIn(scheduled.instructions[0].controls["wr_sb"], consumer.controls["req_bits"])
        broken = replace(consumer, controls=dict(consumer.controls, req_bits=frozenset()))
        damaged = replace(scheduled, instructions=(*scheduled.instructions[:3], broken,
                                                   scheduled.instructions[4]))
        with self.assertRaisesRegex(ValueError, "path"):
            damaged.verify_schedule()
        rebound = replace(consumer, slots=dict(consumer.slots, Ra=9))
        with self.assertRaisesRegex(ValueError, "operand binding changed"):
            replace(scheduled, instructions=(*scheduled.instructions[:3], rebound,
                                             scheduled.instructions[4])).schedule()

    def test_observed_controls_and_raw_profile(self):
        src = ("IMAD R9,R4,R5,R6;[7:7:{}:1:0] "
               "IMAD.WIDE.U32 {R10,R11},R2,R3,{R8,R9};[7:7:{}:1:0]")
        f = import_sass(src, controls="observed")
        with self.assertRaisesRegex(ValueError, "requires 6 cycles"):
            f.verify_schedule()
        profile = Path(__file__).resolve().parents[2] / "assembler/latencies/sm120.raw-gap-rules.json"
        self.assertEqual(f.schedule().instructions[0].controls["stall"], 6)
        short = f.schedule(latency_profile=profile)
        self.assertEqual(short.instructions[0].controls["stall"], 2)
        short.verify_schedule(latency_profile=profile)
        self.assertEqual(f.instructions[0].controls["stall"], 1)
        for opcode, role in (("HFMA2 R1,R2,0f3f803f80,-R3", "Rc"),
                             ("HFMA2 R1,R2,-R3,0f3f803f80", "Rb")):
            packed = import_sass(opcode + ";")
            reg = packed.instructions[0].register_operands[role]
            self.assertEqual((reg.width, reg.modifiers), (32, {"negate"}))
            packed.schedule(latency_profile=profile).verify_schedule(latency_profile=profile)

    def test_kernel_and_builtin_binding(self):
        src = Path(__file__).with_name("mbarrier_builtins_sm120.sass").read_text()
        f = import_sass(src, controls="observed")
        self.assertEqual(f.encode(), assemble_kernel(src, check_deps=False).encoded)
        self.assertEqual([(p.name, p.size) for p in f.params], [("out", 8)])
        self.assertIn("NUM_MBARRIERS", f.attributes)
        self.assertTrue(f.completion_waits)
        f.schedule().verify_schedule()
        self.assertTrue(f.register_ssa().reads)

    def test_relative_layout_and_reconvergence(self):
        src = "BSSY B0,#label(dst); @P0 BRA #label(dst); NOP; #def_label(dst) EXIT;"
        bracket = "[7:7:{}:1:0]"
        f = import_sass(src.replace(";", ";" + bracket))
        self.assertEqual(f.instructions[0].slots["Sa"], RelativeTarget(3, "dst"))
        self.assertEqual(f.instructions[0].edges, (Edge("next", 1),))
        # The encoder consumes symbolic targets at their final positions.
        a, b, n, e = f.instructions
        changed = replace(f, instructions=(a, n, b, e))
        expected = "BSSY B0,#label(dst); NOP; @P0 BRA #label(dst); #def_label(dst) EXIT;"
        self.assertEqual(changed.encode(), assemble_flat(expected.replace(";", ";" + bracket)))

    def test_catalog_flow_and_spellings(self):
        for pred in ('@!PT EXIT', 'EXIT P1', '@P2 BPT.TRAP 1', '@P1 RET.ABS.NODEC PT,{R2,R3}'):
            with self.subTest(pred=pred):
                self.assertIn(Edge('next', 1), import_sass(pred + '; NOP;').instructions[0].edges)
        self.assertNotIn(Edge('next', 1), import_sass('EXIT PT; NOP;').instructions[0].edges)
        def encode(args):
            return assemble_flat('UGETNEXTWORKID.BROADCAST ' + args + ';[7:7:{}:6:0]')
        self.assertEqual(encode('[UR4],[UR5]'), encode('UR4,UR5'))
        for bad in ('[R0+UR4],[UR5]', '[UR4+4],[UR5]'):
            with self.assertRaisesRegex(MatchError, 'no matching variant'):
                encode(bad)

    def test_guard_completion_coverage(self):
        from assembler.sass_cfg import machine_control_flow
        def users(source):
            return machine_control_flow(import_sass(source), 'require').exec_users
        phase = 'SYNCS.PHASECHK.TRANS64 P0,[R2+URZ],R3; '
        self.assertEqual(users(phase + 'NOP; @P0 EXIT;'), {0: {2}})
        # Partial redefinition has a new SSA merge. Its preserved side
        # cannot use this wait to settle an unrelated older claim.
        self.assertEqual(users(phase + '@P1 PSETP.AND.AND P0,PT,P2,P3,PT; @!P0 EXIT;'),
                         {1: {2}})
        self.assertEqual(users(phase + 'BSYNC B0; @P0 EXIT;'), {})
        self.assertEqual(users(phase + '@P2 BRA #label(end); NOP; #def_label(end) @P0 EXIT;'), {})

    def test_caller_inputs_and_unknown_flow(self):
        src = "#def_label(site) BRX {R4,R5},0; EXIT; #def_label(dst) EXIT;"
        f = import_sass(src)
        self.assertEqual(f.instructions[0].edges, (Edge("indirect"),))
        with self.assertRaisesRegex(ValueError, "indirect_targets"):
            f.register_ssa()
        f = import_sass(src, indirect_targets={"site": ["dst"]})
        self.assertEqual(f.instructions[0].edges, (Edge("indirect", 2),))
        f.register_ssa()
        indexed = "MOV R[UR5],R16; MOV R18,R42;"
        with self.assertRaisesRegex(ValueError, "dynamic_register_range"):
            import_sass(indexed).register_ssa()
        f = import_sass(indexed, instruction_inputs={0: {"dynamic_register_range": {"URd": [40, 43]}}})
        self.assertEqual(origins(f.register_ssa(), 1, ("GPR", 42)), {None, 0})
        with self.assertRaisesRegex(ValueError, "call summary"):
            import_sass("CALL.ABS.NOINC {R14,R15}; EXIT;").register_ssa()


if __name__ == "__main__":
    unittest.main()

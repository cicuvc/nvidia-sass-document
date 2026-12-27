"""LLVM frontend, selected MIR, hand-off to SASS, and CLI regression tests."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

from assembler import assemble, verify_sass
from sassllvm import compile_ir, select_ir
from sassllvm.compiler import find_llc
from sassllvm.editor import Session
from sassllvm.ordering import order

EXAMPLES = Path(__file__).resolve().parents[2] / "llvm-sass/examples"


def example(name):
    return (EXAMPLES / f"{name}.ll").read_bytes()


def run_cli(*args, data=None):
    return subprocess.run([sys.executable, "-m", "sassllvm", *args],
                          input=data, capture_output=True, timeout=60)


class Compiler(unittest.TestCase):
    def test_real_gisel(self):
        result = subprocess.run([find_llc(), "--dump-mir"], input=example("vadd"),
                                capture_output=True, check=True)
        for stage in [b"IRTranslator", b"Legalizer", b"RegBankSelect", b"InstructionSelect"]:
            self.assertIn(stage, result.stderr)
        self.assertIn(b"G_PTR_ADD", result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["params"], [8, 8, 8, 4])
        self.assertEqual(data["arch"], "sm_120")
        ops = [i["op"] for b in data["blocks"] for i in b["instructions"]]
        self.assertEqual(ops.count("IMAD_WIDE"), 3)
        self.assertNotIn("IMUL64", ops)
        self.assertIn("IMAD", ops)

    def test_sass_roundtrip(self):
        for name in ["vadd", "loop", "inline"]:
            with self.subTest(name=name):
                result = compile_ir(example(name))
                verify_sass(result.sass, arch="sm120")
                self.assertEqual(result.cubin, assemble(result.sass, arch="sm120", strict_deps=True))
                self.assertEqual(len(result.ids), len(result.machine.instructions))
                self.assertTrue(result.cubin.startswith(b"\x7fELF"))
                self.assertEqual(result.sass, compile_ir(example(name)).sass)

    def test_pointer_params(self):
        kernel = select_ir("define void @k(i64 %a, ptr %b, i32 %c, ptr addrspace(1) %d) { ret void }")
        self.assertEqual(kernel.pointer_params, (1, 3))
        self.assertEqual(select_ir("define void @k(i64 %a) { ret void }").pointer_params, ())

    def test_data_layout(self):
        for layout, diag in [("E-p:64:64", "little-endian"), ("e-p:32:32", "64-bit"),
                             ("e-p:64:64-p3:16:16", "shared pointer"),
                             ("e-p:64:64:64:32", "index and address")]:
            with self.subTest(layout=layout), self.assertRaisesRegex(ValueError, diag):
                select_ir(f'target datalayout = "{layout}"\ndefine void @k() {{ ret void }}')

    def test_unsupported(self):
        cases = [
            ("define i32 @bad() { ret i32 0 }", "return void"),
            ("define void @bad(i24 %x) { ret void }", "parameter"),
            ("define void @bad(ptr %x) { %i = load i64, ptr %x, align 4\n"
             "store i64 %i, ptr %x, align 4\nret void }", "naturally aligned"),
            ("declare void @callee()\ndefine void @bad() { call void @callee()\nret void }",
             "device calls"),
            ("define void @bad(ptr %p) { store atomic i16 5, ptr %p monotonic, align 2\nret void }",
             "atomic"),
        ]
        for text, part in cases:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, part):
                compile_ir(text)

    def test_inline_contract(self):
        for template, constraints, reason in [
            ("MOV R3, $1;", "=r,r", "physical"),
            ("MOV $0, $1;", "=l,r", "constraint"),
            ("MOV $0, $2;", "=r,r", "operand 2"),
            ("IADD $0, PT, $0, $1;", "=r,r", "undefined"),
            ("MOV $1, $0;", "=r,r", "undefined"),
            ("MOV $0, $1; MOV $1, $0;", "=r,r", "writes outside"),
            ("MOV $0, $1; EXIT;", "=r,r", "straight-line"),
            ("MOV $0, $1;[7:7:{}:1:0]", "=r,r", "control codes"),
            ("NOP;", "=r,r", "undefined"),
        ]:
            source = f'''define void @bad(ptr %p, i32 %x) {{
              %r = call i32 asm sideeffect "{template}", "{constraints}"(i32 %x)
              store i32 %r, ptr %p, align 4
              ret void
            }}'''
            with self.subTest(template=template), self.assertRaisesRegex(ValueError, reason):
                compile_ir(source)

    def test_inline_tie(self):
        image = compile_ir(example("inline"))
        a = image.allocation
        asm = next(i for i in a.kernel.instructions if i.effect == "inline")
        self.assertEqual(asm.ties, ((0, 0),))
        self.assertEqual(a.bindings[asm.defs[0]], a.bindings[asm.uses[0]])
        self.assertNotEqual(a.bindings[asm.defs[0]], a.bindings[asm.uses[1]])
        self.assertEqual(image.ids.count(asm.id), 2)

    def test_fixed_inline(self):
        source = example("fixed")
        for entry, fragment in [
            ("fixed", "IADD R12, PT, R15"),
            ("tied", "IADD R12, PT, R12"),
            ("group", "STG.E.64 [{R8,R9}], {R16,R17}"),
            ("scratch", "MOV R7,"),
            ("pred", "ISETP.LT.U32.AND P2"),
        ]:
            with self.subTest(entry=entry):
                self.assertIn(fragment, compile_ir(source, kernel=entry).sass)
        for entry, old, new, reason in [
            ("group", b"{R8}", b"{R9}", "misaligned"),
            ("fixed", b"{R15}", b"{R254}", "invalid"),
            ("fixed", b"{R15}", b"{P0}", "invalid"),
            ("scratch", b"MOV R7, $1;", b"", "undefined"),
            ("scratch", b"~{R7}", b"~{P7}", "invalid"),
            ("scratch", b"~{R7}", b"~{R7},~{R7}", "duplicate"),
            ("scratch", b"=r,r", b"=r,{R7}", "interfere"),
            ("scratch", b"MOV R7, $1;", b"MOV R7, $2;", "operand 2"),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                compile_ir(source.replace(old, new), kernel=entry)

    def test_bitcode(self):
        llvm_as = Path(find_llc()).with_name("llvm-as")
        exe = shutil.which("llvm-as") or (llvm_as if llvm_as.exists() else None)
        if not exe:
            self.skipTest("llvm-as unavailable")
        bc = subprocess.check_output([exe, "-o", "-"], input=example("vadd"))
        self.assertEqual(compile_ir(bc).cubin, compile_ir(example("vadd")).cubin)

    def test_source_bindings(self):
        k = select_ir(example("bind"))
        values = {name: v for v, name in k.aliases}
        self.assertEqual(set(values), {"dst", "lt", "twice"})
        session = Session(order(k))
        bindings = session.compiled.allocation.bindings
        self.assertEqual(bindings[values["dst"]], 8)
        self.assertEqual(bindings[values["lt"]], 3)
        self.assertEqual(bindings[values["twice"]], 12)
        self.assertNotIn(bindings["desc"], [0])
        with self.assertRaisesRegex(ValueError, "conflicts"):
            compile_ir(example("bind"), pins={values["dst"]: 14})
        with self.assertRaisesRegex(ValueError, "register file"):
            compile_ir(example("bind").replace(b"P3", b"R3"))
        with self.assertRaisesRegex(ValueError, "align"):
            compile_ir(example("bind").replace(b"R8", b"R9"))
        self.assertFalse(session.dispatch({"op":"apply", "base":session.revision, "edits":[
            {"op":"unpin", "reg":values["lt"]}]})["ok"])

    def test_select_entry(self):
        module = 'define void @a() {ret void}\ndefine void @b() {ret void}'
        with self.assertRaisesRegex(ValueError, "multiple definitions"):
            select_ir(module)
        self.assertEqual(select_ir(module, kernel="b").name, "b")
        with self.assertRaisesRegex(ValueError, "no matching"):
            select_ir(module, kernel="c")

    def test_cli_session_replay(self):
        source = EXAMPLES / "vadd.ll"
        k = order(select_ir(source.read_bytes()))
        s = Session(k)
        mad = next(i for i in k.instructions if i.origin == "IMAD")
        edit = {"op": "select", "id": mad.id, "choice": 1}
        request = {"op": "apply", "base": s.revision, "edits": [edit]}
        lines = [json.dumps(r) for r in [{"op": "inspect"}, request, request, {"op": "patch"}]]
        with TemporaryDirectory() as tmp:
            output, patch = Path(tmp, "image.cubin"), Path(tmp, "patch.json")
            cli = run_cli(source, "--interactive", "--emit", "cubin", "-o", output,
                          data="\n".join(lines).encode())
            self.assertEqual(cli.returncode, 0, cli.stderr)
            inspect, ok, stale, saved = map(json.loads, cli.stdout.splitlines())
            self.assertEqual(inspect["revision"], s.revision)
            self.assertTrue(ok["ok"], ok.get("error"))
            self.assertEqual(stale["kind"], "stale_revision")
            self.assertEqual(saved["patch"], request)
            patch.write_text(json.dumps(saved["patch"]))
            replay = run_cli(source, "--patch", patch, "--emit", "cubin")
            self.assertEqual(replay.returncode, 0, replay.stderr)
            self.assertEqual(output.read_bytes(), replay.stdout)
            self.assertNotEqual(replay.stdout, s.compiled.cubin)

    def test_cli_writeback(self):
        cmd = run_cli("-", "--writeback-aware", "--emit", "check", data=example("vadd"))
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        report = json.loads(cmd.stdout)["writeback"]
        self.assertIn("hot LDG", report["assumption"])
        self.assertEqual(report["conflicts"], 0)

    def test_cli_predicate_pressure(self):
        ir = "define void @excess(ptr %out, i32 %x) {\n"
        for i in range(8):
            ir += f"%p{i} = icmp eq i32 %x, {i}\n"
        for i in range(8):
            ir += f"%v{i} = zext i1 %p{i} to i32\nstore volatile i32 %v{i}, ptr %out\n"
        data = (ir + "ret void\n}").encode()
        image = compile_ir(data, reorder=False)
        self.assertEqual(len(image.allocation.predicate_spills), 1)
        self.assertEqual(image.allocation.frame_size, 0)
        cmd = run_cli("-", "--no-order", "--emit", "cubin", data=data)
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        self.assertEqual(image.cubin, cmd.stdout)
        cmd = run_cli("-", "--no-order", "--no-spill-predicates", data=data)
        self.assertNotEqual(cmd.returncode, 0)
        self.assertIn(b"P pressure", cmd.stderr)
        with self.assertRaisesRegex(ValueError, "P pressure"):
            compile_ir(data, reorder=False, spill_predicates=False)

    def test_cli_uniform_constraints(self):
        # Pinned parameters keep their original GPR file. Reserved URs
        # apply to both the descriptor and promoted pointer.
        opts = ["--pin", "v1=12", "--reserve", "UR0,UR1", "--uniform", "--schedule", "tuned"]
        cli = run_cli("-", *opts, "--emit", "cubin", data=example("warp_sum"))
        self.assertEqual(cli.returncode, 0, cli.stderr)
        image = compile_ir(example("warp_sum"), uniform=True, pins={"v1": 12},
                           reserved={"UR": iter([0, 1])}, schedule_mode="tuned")
        self.assertEqual(image.cubin, cli.stdout)
        self.assertIn("LDC.64 {R12,R13}, #param(arg1)", image.sass)
        self.assertRegex(image.sass, r"LDCU.64 .*#param\(arg0\)")
        self.assertNotRegex(image.sass, r"UR[01]\b")
        with self.assertRaisesRegex(ValueError, "boolean"):
            compile_ir(example("vadd"), uniform=1)

    def test_cli_hard_constraints(self):
        cmd = run_cli("-", "--pin", "v0=16", "--reserve", "R0,R1,P0,UR0", "--emit", "check",
                      data=example("vadd"))
        self.assertEqual(cmd.returncode, 0, cmd.stderr)
        report = json.loads(cmd.stdout)
        self.assertTrue(report["verified"])
        self.assertEqual(report["allocation"]["bindings"]["v0"], 16)
        self.assertIn("banks", report)
        self.assertIn("reuse_marks", report)
        self.assertIn("R16", "\n".join(row["sass"] for row in report["rows"]))


if __name__ == "__main__":
    unittest.main()

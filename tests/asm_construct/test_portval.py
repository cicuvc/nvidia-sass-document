"""Static tests for the port-validation ABI and preflight foundation."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import assemble_flat, import_sass
from assembler.sass_matcher import MatchError
from portval import build_launch_abi, preflight_function
from portval.schedule import sm120_sass_image
from sassdbg.lift import RawFunc, RawInst, convert, lift_function, normalize_source


def test_sm120_sass_load_flags():
    header = b"\x7fELF\x02\x01".ljust(0x30, b"\0")
    flags = bytes.fromhex("02 78 00 09")
    capsule = b"\0.nv.capmerc.text.kernel\0"
    original = header + flags + capsule
    direct = sm120_sass_image(original)
    assert direct == header + bytes.fromhex("04 78 00 09") + capsule
    for other in (direct, header + flags, header + bytes.fromhex("02 64 00 09") + capsule):
        assert sm120_sass_image(other) == other


def test_triton_plain_abi():
    ptx = """
    .visible .entry demo(
        .param .u64 .ptr .global .align 1 demo_param_0,
        .param .u32 demo_param_1,
        .param .u64 .ptr .global .align 1 demo_param_2,
        .param .u64 .ptr .global .align 1 demo_param_3
    )
    """
    metadata = {
        "name": "demo",
        "num_warps": 4,
        "num_ctas": 1,
        "shared": 16,
        "cluster_dims": [1, 1, 1],
        "global_scratch_size": 0,
        "profile_scratch_size": 0,
    }
    abi = build_launch_abi(
        ptx, metadata,
        [(0, 0, 8), (1, 8, 4), (2, 16, 8), (3, 24, 8)])
    assert abi.block == (128, 1, 1)
    assert abi.param_size == 32
    assert [p.hidden for p in abi.params] == [False, False, True, True]
    assert [p.kind for p in abi.user_params] == ["pointer", "scalar"]


def test_triton_descriptor_abi():
    ptx = """
    .visible .entry descriptor(
        .param .align 64 .b8 descriptor_param_0[128],
        .param .u32 descriptor_param_1,
        .param .u32 descriptor_param_2,
        .param .u64 descriptor_param_3,
        .param .u64 descriptor_param_4,
        .param .u64 .ptr .global .align 1 descriptor_param_5,
        .param .u64 .ptr .global .align 1 descriptor_param_6,
        .param .u64 .ptr .global .align 1 descriptor_param_7
    )
    """
    metadata = {
        "name": "descriptor",
        "num_warps": 4,
        "shared": 1032,
        "cluster_dims": [1, 1, 1],
        "global_scratch_size": 0,
        "profile_scratch_size": 0,
        "tensordesc_meta": [{"swizzle": 2}],
    }
    params = [
        (0, 0, 128), (1, 128, 4), (2, 132, 4), (3, 136, 8),
        (4, 144, 8), (5, 152, 8), (6, 160, 8), (7, 168, 8),
    ]
    abi = build_launch_abi(ptx, metadata, params)
    assert abi.param_size == 176
    assert abi.params[0].kind == "tensor_descriptor"
    assert abi.params[0].size == 128
    assert [p.ordinal for p in abi.hidden_params] == [6, 7]
    assert abi.shared == 1032


def test_preflight_ok():
    function = import_sass(
        'FFMA R8,R0,R1,R2; FFMA R9,R8,R3,R4; EXIT;',
        controls="observed")
    report = preflight_function(function)
    assert report.ok
    assert report.instruction_count == 3


def test_histogram_shared_atomic_scoreboards():
    # Histogram discards the result but must release both address and data
    # before either is overwritten. A live result has its own write claim.
    for dst, use, claim in (
        ("RZ", "MOV R4, R7", "rd_sb"),
        ("RZ", "MOV R21, R7", "rd_sb"),
        ("R8", "MOV R9, R8", "wr_sb"),
    ):
        function = import_sass(f"ATOMS.ADD {dst}, [R21+UR4], R4; {use}; EXIT;")
        assert preflight_function(function).ok
        scheduled = function.schedule()
        scheduled.verify_schedule()
        atomic, consumer, _ = scheduled.instructions
        sb = atomic.controls[claim]
        assert sb < 6 and sb in consumer.controls["req_bits"]


def test_triton_operand_spellings():
    # Native words cover A, B, A+B with reuse, and an integral FP32 literal.
    vectors = [
        ("FHADD.BF16 R63, R63.H1, -R2", 0x800000023f3f7221, 0x000fca00000e0000),
        ("FHFMA.BF16 R3, RZ, R57.H1, R2", 0x00000039ff037223, 0x000fc80000160002),
        ("FHFMA.BF16 R63, R13.reuse.H1, R53.H1, R64", 0x000000350d3f7223, 0x040fe200001e0040),
        ("UFSETP.GEU.AND UP0, UPT, UR8, -126, UPT", 0xc2fc000008007853, 0x000fe2000bf0e000),
        ("FHFMA.BF16 R0, -|R2|.H1, |R3|.H1, R1", 0x4000000302007223, 0x000fca00001e0301),
        # Triton test_scan2d. RZ still carries a B swizzle in the RRI form.
        ("HFMA2.BF16_V2 R2, R0.reuse.H0_H0, RZ.H0_H0, 1, 1",
         0x3f803f8000027431, 0x044fe200002408ff),
        ("HFMA2.BF16_V2 R21, R14, RZ.H0_H0, 1, 1",
         0x3f803f800e157431, 0x000fe400002400ff),
        # cuobjdump prints integral MUFU inputs without a decimal point.
        ("MUFU.RCP64H R3, 3", 0x4008000000037908, 0x000e220000001800),
        ("MUFU.RCP64H R3, 2", 0x4000000000037908, 0x000e220000001800),
        ("MUFU.RCP64H R3, -5", 0xc014000000037908, 0x000e220000001800),
    ]
    for text, lo, hi in vectors:
        line = convert(RawInst(0, text, lo, hi))
        assert import_sass(line).encode() == [(lo, hi)], text

    swapped = import_sass("HFMA2 R1, R2, R3.H0_H0, UR4.H1_H1;").instructions[0].slots
    assert (swapped["iswzC_as_B"], swapped["iswzB_as_C"]) == (2, 3)

    uniform = import_sass("UFHFMA.BF16 UR1, UR2.H0, UR3.H1, UR4;")
    slots = uniform.instructions[0].slots
    assert (slots["extract_a"], slots["extract_b"]) == (0, 1)
    for text in ("FHADD.BF16 R1.H1, R2, R3", "FHFMA.BF16 R1, R2, R3, R4.H0",
                 "FADD R1, R2.H1, R3", "LDG R1, [R2.H1]"):
        try:
            import_sass(text + ";")
        except (MatchError, SyntaxError):
            continue
        raise AssertionError(f"accepted misplaced half selector: {text}")


def test_imma_layout_roundtrip():
    # Triton int8 dot. The same form uses both RZ and a live accumulator.
    raw = RawFunc("kernel", [
        RawInst(0, "IMMA.16832.S8.S8.SAT R16, R16.ROW, R6.COL, RZ",
                0x0000000610107237, 0x020fe20000445cff),
        RawInst(16, "IMMA.16832.S8.S8.SAT R12, R12.ROW, R24.COL, R16",
                0x000000180c0c7237, 0x000fe20000445c10),
    ])
    src = normalize_source(lift_function(raw))
    assert "{R16,R17,R18,R19}.ROW, {R6,R7}.COL" in src
    assert "{R12,R13,R14,R15}.ROW, {R24,R25}.COL" in src
    assert import_sass(src).encode() == [(i.lo, i.hi) for i in raw.insts]


def test_scaled_mma_rh_reuse():
    # Triton test_block_scale_fp4, MXFP4 and NVFP4. Vary the two reuse
    # bits independently: both are set together in the original kernels.
    for text, lo, hi in [
        ("OMMA.SF.16864.F32.E2M1.E2M1.E8 R148, R136, R8.reuse, R148, R219, R12.reuse, URZ",
         0x70c8db088894747f, 0x080ff60000083e94),
        ("OMMA.SF.16864.F32.E2M1.E2M1.UE4M3.4X R16, R112, R200.reuse, R16, R8, R10.reuse, URZ",
         0x70a808c87010747f, 0x081ff60000043e10),
    ]:
        for rb in (0, 1):
            for rh in (0, 1):
                a = lo ^ ((1 - rh) << 51)
                b = hi ^ ((1 - rb) << (123 - 64))
                raw = RawInst(0, text, a, b)
                src = normalize_source(lift_function(RawFunc("kernel", [raw])))
                assert src.count(".reuse") == rh
                assert assemble_flat(src.splitlines()[1]) == [(a, b)]
                f = import_sass(src)
                inst, = f.instructions
                assert inst.reuse_mask == 2 * rb
                assert inst.slots["reuse_src_h"] == rh
                assert f.encode() == [(a, b)]
                assert f.schedule(reuse=True).encode()[0][0] == a

    # The other four forms with reuse_src_h, including trailing sparseId.
    for opcode, lo, hi in [
        ("QMMA.SF.16832.F32.E4M3.E5M2.E8", 0x70c8da088894747a, 0x000fe2000000be94),
        ("MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X", 0x70c8da088894747e, 0x000fe20000003e94),
        ("OMMA.SF.SP.168128.F32.E2M1.E2M1.E8", 0x70c8da088894747f, 0x000fe20000093e94),
        ("QMMA.SF.SP.16864.F32.E4M3.E5M2.E8", 0x70c8da088894747a, 0x000fe2000001be94),
    ]:
        text = f"{opcode} R148, R136, R8, R148, R218, R12.reuse, URZ"
        if ".SP." in opcode:
            text += ", 0x0"
        raw = RawInst(0, text, lo, hi)
        src = normalize_source(lift_function(RawFunc("kernel", [raw])))
        assert "R12.reuse, URZ" in src
        assert import_sass(src).encode() == [(lo, hi)]

    for bad in ("MOV R0,R1.reuse;", "OMMA.SF.16864.F32.E2M1.E2M1.E8 "
                "{R148,R149,R150,R151}, {R136,R137,R138,R139}, {R8,R9}, "
                "{R148,R149,R150,R151}, R219.reuse, R12, URZ;"):
        try:
            import_sass(bad)
        except MatchError:
            continue
        raise AssertionError(f"accepted misplaced Rh reuse: {bad}")


def test_pytest_coverage():
    from portval.triton_tests import compare

    def phase(launches, **extra):
        test = {"launches": launches, "phases": dict(setup="passed", call="passed", teardown="passed")}
        return {"exit_code": 0, "tests": {"case": test}, **extra}

    native = phase({"image": 2})
    assert compare(native, native) == ({"case": "validated"}, True)
    assert compare(native, phase({"image": 1})) == ({"case": "kernel_mismatch"}, False)
    assert compare(native, phase({"other": 2})) == ({"case": "kernel_mismatch"}, False)
    assert compare(phase({}), phase({})) == ({"case": "no_launch"}, False)
    assert not compare(native, phase({"image": 2}, errors=["unsupported"]))[1]
    assert not compare(native, {"exit_code": 124})[1]


def test_cfg_scoreboard_cache():
    import json
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from portval.schedule import replacement_paths
    from portval.triton_tests import preschedule

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        directory = root / "kernels" / "key"
        directory.mkdir(parents=True)
        native = directory / "native.cubin"
        native.write_bytes(b"native")
        (root / "native.json").write_text(json.dumps({"kernels": {"key": {"name": "f"}}}))
        old_image, old_report = replacement_paths(directory, "conservative")
        old_image.write_bytes(b"original cached schedule")
        old_report.write_text("{}")
        new_image, new_report = replacement_paths(directory, "bounded")
        with patch("portval.schedule.reschedule_cubin") as schedule:
            assert not preschedule(root)
            schedule.assert_not_called()
            schedule.return_value.to_dict.return_value = {"cfg_scoreboards": "bounded"}
            assert not preschedule(root, cfg_scoreboards="bounded")
            schedule.assert_called_once_with(native, new_image, symbol="f", cfg_scoreboards="bounded")
        assert new_image != old_image and new_report != old_report
        assert json.loads(new_report.read_text())["cfg_scoreboards"] == "bounded"
        assert old_report.read_text() == "{}" and old_image.read_bytes() == b"original cached schedule"


def test_core_supplement():
    import hashlib
    import json
    from tempfile import TemporaryDirectory
    from tools.sm120_triton_core_extra import CORE, report, select

    recurrence = f"{CORE}::test_scan2d[linear_recurrence-bfloat16-shape339-1-True-4]"
    small = f"{CORE}::test_dot3d[8-4-32-32-32-8-8-float16-float16]"
    large = f"{CORE}::test_dot3d[8-4-64-64-64-32-32-float64-float64]"
    tests = {n: {"phases": {"call": "skipped"}} for n in (recurrence, small, large)}
    tests[f"{CORE}::test_abs_fp8[in_dtype1]"] = {"phases": {"call": "passed"}}
    assert list(select({"tests": tests}, False)) == [recurrence, small]
    assert list(select({"tests": tests}, True)) == [recurrence]

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        image = root / "kernels" / "key" / "scheduled.cubin"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"image")
        phases = dict(setup="passed", call="passed", teardown="passed")
        case = dict(launches={"key": 1}, phases=phases)
        phase = dict(exit_code=0, tests={recurrence: case},
                     kernels={"key": {"loaded_sha256": hashlib.sha256(b"image").hexdigest()}})
        for mode in ("native", "scheduled"):
            result = root / f"{mode}-{recurrence.split('::')[-1]}.npy"
            result.write_bytes(b"same")
        assert report(root, phase, phase, True, root, {}) == 0
        result.write_bytes(b"different")
        assert report(root, phase, phase, True, root, {}) == 1
        phases["call"] = "failed"
        result.write_bytes(b"same")
        assert report(root, phase, phase, False, root, {}) == 1
        summary = json.loads((root / "report.json").read_text())
        assert summary["recurrence_bitwise_equal"] == {recurrence: True}
        assert summary["totals"] == {"failed": 1}


if __name__ == "__main__":
    test_histogram_shared_atomic_scoreboards()
    test_imma_layout_roundtrip()
    test_scaled_mma_rh_reuse()
    test_sm120_sass_load_flags()
    test_triton_plain_abi()
    test_triton_descriptor_abi()
    test_preflight_ok()
    test_triton_operand_spellings()
    test_pytest_coverage()
    test_cfg_scoreboard_cache()
    test_core_supplement()
    print("portval: launch ABI, preflight and operand checks passed")

"""Address experiments for the three-stage 128x128x32 BF16 kernel.

Keep the LLVM inputs and the physical SASS controls separate. No variant
changes the compiler, the stock example, the shared layout or the pipeline.
"""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from assembler import assemble_kernel, import_sass
from sassllvm import compile_ir
from sassllvm.pipeline import timing_options
from sassllvm.render import attach_controls

from .bf16_4warp import gemm, shape


CASES = ("base", "lop3", "ring", "xor", "xor_ring", "carry", "carry_ring",
         "keep_b", "packed", "broadcast", "broadcast_ring", "ur", "ur_tail")
PHYSICAL = {"lop3", "broadcast", "broadcast_ring", "ur", "ur_tail"}
SIZES = [(4096, 4096, k) for k in (32, 64, 96, 128, 256)] + [
    (1024,)*3, (2048,)*3, (3840, 4352, 4096), (4096,)*3, (8192,)*3]


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected starting kernel at {old!r}")
    return text.replace(old, new)


def llvm_input(name):
    """Vary only the indicated SSA definitions in the stock three-stage IR."""
    if name not in CASES or name in PHYSICAL:
        raise ValueError(f"not an IR trial: {name}")
    ir = gemm.source(3)
    packed = name == "packed"
    carry = packed or name in ("carry", "carry_ring", "keep_b")
    if name.endswith("ring") or packed or name == "keep_b":
        # The third slot is the XOR complement of the other two in {0,16,32} KiB.
        mask = "%all" if packed else "49152"
        ir = once(ir, """  %read.inc = add i32 %read, 16384
  %wrap = icmp eq i32 %read.inc, 49152
  %read.next = select i1 %wrap, i32 0, i32 %read.inc""",
                  f"""  %slots = xor i32 %read, %write
  %read.next = xor i32 %slots, {mask}""")
    if name in ("base", "ring"):
        return ir

    # In the packed trial the two ring variables already contain B's
    # lane-dependent bits. XOR with a precomputed delta to get A or LDGSTS.
    write = "  %write = phi i32 [32768, %entry], [%read, %loop]"
    if packed:
        ir = once(ir, "  br label %loop", """  %all = xor i32 %br0, 49152
  %write0 = xor i32 %all, 16384
  %ab = xor i32 %ar0, %br0
  %wb = xor i32 %sw, %br0
  br label %loop""")
        ir = once(ir, "%read = phi i32 [0,", "%read = phi i32 [%br0,")
        ir = once(ir, write, write.replace("32768", "%write0"))
        write = write.replace("32768", "%write0")
        ir = once(ir, "%future.shared = add i32 %sw, %write",
                  "%future.shared = xor i32 %wb, %write")

    a = "%ab" if packed else "%ar0"
    ir = once(ir, "%hi.as = add i32 %ar1, %read",
              f"%hi.anchor = xor i32 {a}, %read\n  %hi.as = xor i32 %hi.anchor, 32")
    ir = once(ir, "%next.as = add i32 %ar0, %read.next",
              f"%next.as = xor i32 {a}, %read.next")
    for j in range(4):
        # Load the next low half at +0x2400, then use the very same base
        # for the high half at +0x2c00 on the following iteration.
        for tag, slot in (("hi", "%read"), ("next", "%read.next")):
            dest = f"%{tag}.bs{j}"
            old = f"  {dest} = add i32 %br{j}, {slot}\n"
            if packed and j == 0:
                ir = once(ir, old, "")
                ir = once(ir, dest, slot)
                continue
            if carry and tag == "hi":
                ir = once(ir, old, "")
                phi = f"  {dest} = phi i32 [%br{j}, %entry], [%next.bs{j}, %loop]"
                ir = once(ir, write, write + "\n" + phi)
                continue
            if packed:
                expr = f"xor i32 {slot}, {32*j}"
            elif j:
                mask = f"%{tag}.mask{j}"
                expr = f"xor i32 %br0, {mask}"
                ir = once(ir, old, f"  {mask} = xor i32 {slot}, {32*j}\n" + old)
            else:
                expr = f"xor i32 %br0, {slot}"
            ir = once(ir, old, f"  {dest} = {expr}\n")
        if j and carry and name != "keep_b":
            # Avoid keeping all four original B bases live through the loop.
            ir = once(ir, f"%cm{j} = add i32 %cm.warp, %br{j}",
                      f"%cm{j} = xor i32 %cm0, {32*j}")
    return ir


def bare(sass):
    return re.sub(r";\[[^\n]+", ";", sass)


def physical_input(name, baseline):
    """The physical edits refer only to the archived stage3.tuned allocation."""
    if name not in PHYSICAL:
        raise ValueError(f"not a physical trial: {name}")
    entry, body = bare(baseline).split("#def_label(bb2)")
    loop, store = body.split("#def_label(bb3)")
    uniform = name in ("ur", "ur_tail")
    broadcast = name.startswith("broadcast")

    def edit(old, *new):
        nonlocal loop
        loop = once(loop, f"    {old};\n", "".join(f"    {op};\n" for op in new))

    if uniform or name == "broadcast_ring":
        edit("IADD R156, PT, R199, 0x4000")
        edit("ISETP.EQ.AND P0, PT, R156, 0xc000, PT")
        edit("SEL R213, RZ, R156, P0")
    if broadcast:
        entry = once(entry, "MOV R213, R0;", "MOV R213, R0;\n    UMOV UR4, URZ;")
        if name == "broadcast_ring":
            add = "IADD R165, PT, R207, R154"
            edit(add, add, "LOP3.LUT R213, R199, 0xc000, R154, 0x96, !PT")
        edit("DEPBAR.LE SB0, 0x1", "R2UR UR4, R213", "DEPBAR.LE SB0, 0x1")
    if uniform:
        entry = once(entry, "MOV32I R154, 0x8000;", "UMOV UR6, 0x8000;")
        entry = once(entry, "MOV R213, R0;", "UMOV UR4, URZ;")
        edit("MOV R199, R213")
        edit("IADD R165, PT, R207, R154", "IADD R165, PT, R207, UR6")
        edit("LDGDEPBAR", "LDGDEPBAR", "UMOV UR6, UR4")
        # This move targets the following iteration. Compare two legal issue
        # positions while keeping both groups of LDSM on their original URs.
        if name == "ur_tail":
            edit("MOV R154, R199", "UMOV UR4, UR8")
        else:
            edit("MOV R154, R199")
            edit("DEPBAR.LE SB0, 0x1", "UMOV UR4, UR8", "DEPBAR.LE SB0, 0x1")

    # Each group has one A base and four B bases. Keep the existing
    # displacements, including the 0x400 shared-memory window.
    for high, slot, outputs in ((True, 199, (164, 171, 170, 169, 168)),
                                (False, 213, (132, 147, 146, 145, 144))):
        inputs = (208 if high else 204, 210, 198, 194, 202)
        for i, (dst, src) in enumerate(zip(outputs, inputs, strict=True)):
            old = f"IADD R{dst}, PT, R{src}, R{slot}"
            if name == "lop3":
                base = 210 if i else 204
                mask = 32 * (i-1) if i else 32 * high
                args = f"{mask:#x}, R{slot}, 0x96" if mask else f"R{slot}, RZ, 0x3c"
                edit(old, f"LOP3.LUT R{dst}, R{base}, {args}, !PT")
                continue
            if uniform and high and not i:
                edit(old, "ULOP3.LUT UR8, UR4, 0xc000, UR6, 0x96, !UPT")
            else:
                edit(old)
            ur = 4 if high or broadcast else 8
            old_base = f"[R{dst}+"
            if loop.count(old_base) != (1 if i else 4):
                raise ValueError(f"unexpected uses of {old_base}")
            loop = loop.replace(old_base, f"[R{src}+UR{ur}+")
    return entry + "#def_label(bb2)" + loop + "#def_label(bb3)" + store


def schedule(raw):
    policy, profile = timing_options("tuned")
    machine = import_sass(raw).schedule(reuse="balanced", cfg_scoreboards=policy,
                                        latency_profile=profile)
    machine.verify_schedule(latency_profile=profile)
    sass = attach_controls(raw, machine)
    image = assemble_kernel(sass, arch="sm120", strict_deps=True)
    if image.encoded != machine.encode():
        raise ValueError("re-encoded instruction stream differs")
    return sass, image.code


def loop_signature(sass):
    """Check memory/tensor issue order independently of the chosen registers."""
    loop = bare(sass).split("#def_label")[2]
    return [line.split()[0] for line in loop.splitlines() if line.strip().startswith(
        ("LDGSTS.", "LDGDEPBAR", "DEPBAR.", "BAR.", "LDSM.", "HMMA."))]


def build(dest, *, compare_prepare=False):
    dest.mkdir(parents=True, exist_ok=True)
    with gzip.open(Path(__file__).with_name("bf16-address-5090.json.gz")) as f:
        baseline = json.load(f)["images"]["stage3.tuned"]
    original = baseline["sass"]
    signature = loop_signature(original)
    images, cubins = {}, {}
    trials = [(name, False) for name in CASES]
    if compare_prepare:
        trials = [(name, prep) for name in CASES if name not in PHYSICAL for prep in (False, True)]
    for case, prepare in trials:
        name = f"prepared.{case}" if prepare else case
        if name in PHYSICAL:
            sass, code = schedule(physical_input(name, original))
            row = dict(source="sass")
        else:
            ir = llvm_input(case)
            image = compile_ir(ir, schedule_mode="tuned", prepare=prepare)
            image.machine.verify_schedule(latency_profile=image.latency_profile)
            if image.allocation.spills or image.allocation.frame_size:
                raise ValueError(f"unexpected local memory in {name}")
            sass, code = image.sass, image.cubin
            (dest / f"{name}.ll").write_text(ir)
            row = dict(source="llvm", prepare=prepare, ir_sha256=sha256(ir.encode()).hexdigest(),
                       peak_live=image.allocation.pressure["R"])
        digest = sha256(code).hexdigest()
        if name == "base" and digest != baseline["cubin_sha256"]:
            raise ValueError("the three-stage baseline changed, recheck the physical edits")
        if loop_signature(sass) != signature:
            raise ValueError(f"changed the pipeline order in {name}")
        _, entry, loop, out = sass.split("#def_label")
        blocks = [part.count(";[") for part in (entry, loop, out)]
        loads = [line for line in loop.splitlines() if " LDSM." in line]
        row.update(sass=sass, cubin_sha256=digest, blocks=blocks,
                   loop_iadd=loop.count(" IADD "), loop_lop3=loop.count(" LOP3."),
                   loop_ulop3=loop.count(" ULOP3."),
                   loop_ur_ldsm=sum("+UR" in line for line in loads),
                   loop_imm_ldsm=sum("+0x" in line for line in loads),
                   loop_stall=sum(int(s) for s in re.findall(r";\[\d:\d:\{[^}]*\}:(\d+):", loop)))
        images[name] = row
        cubins[name] = code
        (dest / f"{name}.sass").write_text(sass)
        (dest / f"{name}.cubin").write_bytes(code)
        print(f"{name:20} {blocks}  {row['loop_iadd']:2} IADD  {row['loop_lop3']:2} LOP3"
              f"  {row['loop_ur_ldsm']:2} LDSM with UR  {row['loop_imm_ldsm']:2} with displacement")
    return images, cubins


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--compare-prepare", action="store_true",
                        help="instead pair the eight IR inputs with and without --prepare")
    parser.add_argument("--trace", action="store_true", help="check every LDSM lane address on sm_120")
    parser.add_argument("--gpu", action="store_true", help="time uninstrumented kernels using CUDA Graphs")
    parser.add_argument("--sizes", nargs="+", type=shape, default=SIZES, metavar="MxNxK")
    parser.add_argument("--pairs", type=int, default=17)
    parser.add_argument("--seeds", nargs="+", type=int, default=[47, 131, 983])
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be positive")
    dest = args.out_dir or Path("build/bf16-ldsm") / ("prepare" if args.compare_prepare else "table")
    images, cubins = build(dest, compare_prepare=args.compare_prepare)
    record = dict(images=images)
    if args.trace:
        from assembler.runner import reset_context
        from .bf16_ldsm_trace import check_addresses
        # The CLI owns the CudaModule context. Release its trace modules
        # before the graph runner retains a separate primary context.
        try:
            record["trace"] = check_addresses(images)
        finally:
            reset_context()
    if args.gpu:
        from .bf16_4warp_gpu import benchmark
        record["gpu"] = benchmark(cubins, args.sizes, args.pairs, args.seeds, False)
    with gzip.open(dest / "results.json.gz", "wt") as f:
        json.dump(record, f, separators=(",", ":"))


if __name__ == "__main__":
    main()

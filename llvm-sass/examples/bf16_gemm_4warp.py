"""Emit LLVM IR for a 128x128x32 BF16 GEMM with an explicit LDGSTS pipeline.

The launch is (N/128, M/128) CTAs of 128 threads. A, B and C are contiguous
row-major BF16 matrices. Pass (C, A, B, N, K), with 16-byte aligned buffers
and positive complete tiles. One stage is a synchronous timing control.

With two or three stages, prime stages-1 producer groups and preload the
first K=16 into registers. Each iteration copies one future tile, computes
the low half while loading the high half, then crosses a CTA barrier and
computes the high half while loading the next tile's low half.
"""
from argparse import ArgumentParser
from itertools import product
from pathlib import Path

NAME = "bf16_gemm_4warp"
STAGE_BYTES = 16 * 1024
BARRIER = "call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)"
I4 = "{i32, i32, i32, i32}"
F4 = "{float, float, float, float}"
CP = "@llvm.nvvm.cp.async"
COPY = f"{CP}.cg.shared.global.16"
LDSM = "@llvm.nvvm.ldmatrix.sync.aligned.m8n8.x4"
STSM = "@llvm.nvvm.stmatrix.sync.aligned.m8n8.x4.b16.p3"
MMA = "@llvm.nvvm.mma.m16n8k16.row.col.bf16"
FRAGMENTS = tuple(f"{op}{i}" for op in "ab" for i in range(4))


def grid(m, n, k):
    """Validate the full-tile, unsigned 32-bit element indexing contract."""
    if (any(type(x) is not int or x <= 0 for x in (m, n, k))
            or m % 128 or n % 128 or k % 32):
        raise ValueError("M, N, K must be positive multiples of 128, 128, 32")
    if max(m * n, m * k, k * n) >= 2**32 or m // 128 > 65535:
        raise ValueError("matrix or grid too large")
    return n // 128, m // 128


def source(stages=3, *, late_ldsm=False):
    """Produce the pipeline. late_ldsm moves only the next tile's register loads."""
    if type(stages) is not int or stages not in (1, 2, 3):
        raise ValueError("expected one, two or three stages")
    if type(late_ldsm) is not bool:
        raise ValueError("late_ldsm must be a boolean")
    # Once the pipeline is drained, reuse the first 32 KiB for the C tile.
    shared = max(stages, 2) * STAGE_BYTES
    lines = [f"""; C[M,N] = A[M,K] x B[K,N], all row-major BF16, FP32 accumulation.
; Grid (N/128, M/128), block (128,), all dimensions positive complete tiles.
; {stages} LDGSTS stage(s), K advances by 32. Indexing uses u32 element offsets.
; 2 x 2 warps, each accumulating 4 x 8 fragments of 16 x 8 elements.
; Each shared slot contains A[128,32] then B[32,128] in swizzled 16-byte chunks.
@smem = internal addrspace(3) global [{shared} x i8] undef, align 128

declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()
declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
declare void {COPY}(ptr addrspace(3), ptr addrspace(1))
declare void {COPY}.s(ptr addrspace(3), ptr addrspace(1), i32)
declare void {CP}.commit.group()
declare void {CP}.wait.group(i32 immarg)
declare {I4} {LDSM}.b16.p3(ptr addrspace(3))
declare {I4} {LDSM}.trans.b16.p3(ptr addrspace(3))
declare void {STSM}(ptr addrspace(3), i32, i32, i32, i32)
declare {F4} {MMA}(i32, i32, i32, i32, i32, i32, float, float, float, float)
declare i32 @llvm.umin.i32(i32, i32)
declare <2 x bfloat> @llvm.nvvm.ff2bf16x2.rn(float, float)

define void @{NAME}(ptr addrspace(1) %c, ptr addrspace(1) %a,
                         ptr addrspace(1) %b, i32 %n, i32 %k) {{
entry:
  ; B advances by N * sizeof(bfloat) bytes per K. K*N < 2^32, K >= 32.
  %pitch = shl i32 %n, 1
  %pitch64 = zext i32 %pitch to i64
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %bx = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %by = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()
  %m0 = shl i32 %by, 7
  %n0 = shl i32 %bx, 7
  %lane = and i32 %t, 31
  %wm = and i32 %t, 64
  %warp.n = and i32 %t, 32
  %wn = shl i32 %warp.n, 1

  ; Four threads copy one A row. Eight threads copy half a B row.
  %am = lshr i32 %t, 2
  %ak.chunk = and i32 %t, 3
  %ak = shl i32 %ak.chunk, 3
  %a.row = add i32 %m0, %am
  %a.pos = mul i32 %a.row, %k
  %a.base = add i32 %a.pos, %ak
  %bk = lshr i32 %t, 3
  %bn.chunk = and i32 %t, 7
  %bn = shl i32 %bn.chunk, 3
  %b.col = add i32 %n0, %bn
  %b.pos = mul i32 %bk, %n
  %b.base = add i32 %b.pos, %b.col

  ; Each 2 KiB piece maps its 128 vectors through the same XOR.
  ; For A the high XOR bit permutes the two rows in a 128-byte group.
  ; For B it permutes the two 64-byte halves of the same group.
  %sw.mask = and i32 %bk, 7
  %sw.vec = xor i32 %t, %sw.mask
  %sw = shl i32 %sw.vec, 4

  ; Reconstruct the same 16-byte vector indices for LDSM.x4.
  %row = and i32 %lane, 15
  %half = lshr i32 %lane, 4
  %ar.base = shl i32 %row, 2
  %ar.half = or i32 %ar.base, %half
  %ar.mask = lshr i32 %row, 1
  %ar.chunk = xor i32 %ar.half, %ar.mask
  %ar.bytes = shl i32 %ar.chunk, 4
  %ar.warp = shl i32 %wm, 6
  %ar0 = or i32 %ar.bytes, %ar.warp
  %ar1 = xor i32 %ar0, 32

  ; B consists of two 32x64 planes. They are 4096 bytes apart.
  %br.warp = shl i32 %wn, 6
  %br.base = shl i32 %row, 3
  %br.half = or i32 %br.base, %half
  %br.mask = and i32 %row, 7
  %br.chunk = xor i32 %br.half, %br.mask
  %br.bytes = shl i32 %br.chunk, 4
  %br0 = or i32 %br.bytes, %br.warp
  %br1 = xor i32 %br0, 32
  %br2 = xor i32 %br0, 64
  %br3 = xor i32 %br0, 96"""]

    def emit(text):
        lines.append("  " + text)

    def add(name, lhs, rhs):
        if not rhs:
            return lhs
        emit(f"%{name} = add i32 {lhs}, {rhs}")
        return f"%{name}"

    def smem(name, base, offset):
        index = add(name + ".off", base, offset)
        emit(f"%{name} = getelementptr i8, ptr addrspace(3) @smem, i32 {index}")
        return f"ptr addrspace(3) %{name}"

    def global_ptr(name, matrix, index):
        emit(f"%{name}.idx = zext i32 {index} to i64")
        emit(f"%{name} = getelementptr bfloat, ptr addrspace(1) %{matrix}, i64 %{name}.idx")
        return f"ptr addrspace(1) %{name}"

    def advance(name, ptr, byte_offset):
        emit(f"%{name} = getelementptr i8, {ptr}, i64 {byte_offset}")
        return f"ptr addrspace(1) %{name}"

    def stripe(matrix, j):
        base = f"%{matrix}.base"
        if j == 0:
            return base
        pitch, rows = ("%k", 32) if matrix == "a" else ("%n", 16)
        emit(f"%{matrix}.delta{j} = mul i32 {pitch}, {rows * j}")
        return add(f"{matrix}.base{j}", base, f"%{matrix}.delta{j}")

    # Each thread moves four A rows and two B rows. Keep their invariant
    # bases in the entry block, including the row pitch and column terms.
    offsets = {"a": [stripe("a", i) for i in range(4)],
               "b": [stripe("b", i) for i in range(2)]}
    fixed = {}
    for matrix, rows in offsets.items():
        fixed[matrix] = []
        for i, index in enumerate(rows):
            name = f"{matrix}.fixed{i}"
            global_ptr(name, matrix, index)
            fixed[matrix].append(name)

    def prefetch(label, slot, pos, *, guard):
        """One group per tile, even when draining a short K pipeline."""
        emit(f"; Producer {label}")
        size, copy = "", COPY
        if guard:
            # Keep even the unused address in bounds on the final iterations.
            emit(f"%{label}.valid = icmp ult i32 {pos}, %k")
            emit(f"%{label}.size = select i1 %{label}.valid, i32 16, i32 0")
            emit(f"%{label}.start = call i32 @llvm.umin.i32(i32 {pos}, i32 %last.k)")
            pos = f"%{label}.start"
            size, copy = f", i32 %{label}.size", COPY + ".s"
        if pos:
            emit(f"%{label}.k64 = zext i32 {pos} to i64")
            emit(f"%{label}.bbytes = mul i64 %{label}.k64, %pitch64")

        # All eight copies share one SMEM base. The right B plane uses
        # the signed byte displacement in LDGSTS on the same two GPR pairs.
        target = add(f"{label}.shared", "%sw", slot)
        copies = []
        for op in "ab":
            sources = []
            for j, base in enumerate(fixed[op]):
                src = f"ptr addrspace(1) %{base}"
                if pos:
                    name = f"{label}.{op}{j}.g"
                    if op == "a":
                        src = global_ptr(name, base, pos)
                    else:
                        src = advance(name, src, f"%{label}.bbytes")
                sources.append(src)
            if op == "b":
                for j in range(2):
                    sources.append(advance(f"{label}.b{j+2}.g", sources[j], 128))
            for j, src in enumerate(sources):
                offset = (8192 if op == "b" else 0) + 2048 * j
                dst = smem(f"{label}.{op}{j}.s", target, offset)
                copies.append(f"call void {copy}({dst}, {src}{size})")
        for inst in copies:
            emit(inst)
        emit(f"call void {CP}.commit.group()")

    def ready(pending):
        emit(f"call void {CP}.wait.group(i32 {pending})")
        emit(BARRIER)

    def read_bases(tag, slot, half):
        a = add(tag + ".as", f"%ar{half}", slot)
        return [a] * 4 + [add(f"{tag}.bs{j}", f"%br{j}", slot) for j in range(4)]

    def fragment(tag, bases, ix, half, *, carry=False):
        """One warp loads 16x16 BF16, or two adjacent 16x8 operands for B."""
        name = tag + "." + FRAGMENTS[ix]
        offset = ix * 1024 if ix < 4 else 8192 + half * 2048
        addr = smem(name + ".ptr", bases[ix], offset)
        opcode = LDSM if ix < 4 else LDSM + ".trans"
        emit(f"%{name} = call {I4} {opcode}.b16.p3({addr})")
        for w in range(4):
            emit(f"%{name}.{w} = extractvalue {I4} %{name}, {w}")
        if carry:
            # Carry the entire LDSM tuple across the edge. The consumers
            # reuse A eight times and the low/high halves of B four times.
            vec = "poison"
            for w in range(4):
                out = f"%{name}.vec{w}"
                emit(f"{out} = insertelement <4 x i32> {vec}, i32 %{name}.{w}, i32 {w}")
                vec = out

    def column(step, j):
        # Four independent products can reuse the same B register pair.
        tag = "lo" if step == 0 else "hi"
        for r in range(4):
            acc = f"%d0{r}{j}" if step else f"%c{r}{j}"
            dst = f"%d{step}{r}{j}"
            args = [f"i32 %{tag}.a{r}.{w}" for w in range(4)]
            args += [f"i32 %{tag}.b{j // 2}.{2 * (j % 2) + w}" for w in range(2)]
            args += [f"float {acc}.{w}" for w in range(4)]
            emit(f"{dst} = call {F4} {MMA}({', '.join(args)})")
            for w in range(4):
                emit(f"{dst}.{w} = extractvalue {F4} {dst}, {w}")

    # The induction variable already names the tile to prefetch. The
    # upper bound shifts by the same amount, leaving exactly K/32 trips.
    lead = 32 * (stages - 1)
    end = "%k"
    if stages > 1:
        emit("%last.k = sub i32 %k, 32")
        end = add("end.k", "%k", lead)
        for s in range(stages - 1):
            prefetch(f"prime{s}", s * STAGE_BYTES, s * 32, guard=s != 0)
        ready(stages - 2)
        first = read_bases("seed", 0, 0)
        for ix in range(8):
            fragment("seed", first, ix, 0, carry=True)
    emit("br label %loop")
    lines.append("\nloop:")
    emit(f"%p = phi i32 [{lead}, %entry], [%next, %loop]")
    if stages > 1:
        emit("%read = phi i32 [0, %entry], [%read.next, %loop]")
    if stages == 3:
        emit(f"%write = phi i32 [{2 * STAGE_BYTES}, %entry], [%read, %loop]")
    for r, j, w in product(range(4), range(8), range(4)):
        emit(f"%c{r}{j}.{w} = phi float [0.0, %entry], [%d1{r}{j}.{w}, %loop]")

    if stages > 1:
        for x in FRAGMENTS:
            emit(f"%lo.{x}.vec = phi <4 x i32> [%seed.{x}.vec3, %entry], [%next.{x}.vec3, %loop]")
        for x, w in product(FRAGMENTS, range(4)):
            emit(f"%lo.{x}.{w} = extractelement <4 x i32> %lo.{x}.vec, i32 {w}")
        high = read_bases("hi", "%read", 1)
        if stages == 2:
            emit(f"%read.next = xor i32 %read, {STAGE_BYTES}")
        prefetch("future", "%write" if stages == 3 else "%read.next", "%p", guard=True)
    else:
        prefetch("current", 0, "%p", guard=False)
        ready(0)
        low, high = read_bases("lo", 0, 0), read_bases("hi", 0, 1)
        for ix in range(8):
            fragment("lo", low, ix, 0)

    emit("; Compute K[0:16] while loading K[16:32] from this slot.")
    for j in range(8):
        fragment("hi", high, j, 1)
        if j == 0 and stages == 3:
            emit(f"%read.inc = add i32 %read, {STAGE_BYTES}")
            emit(f"%wrap = icmp eq i32 %read.inc, {stages * STAGE_BYTES}")
            emit("%read.next = select i1 %wrap, i32 0, i32 %read.inc")
        column(0, j)

    if stages > 1:
        # Every warp finished reading this slot before it becomes writable.
        # The new reader may be one of the other three warps.
        ready(stages - 2)
        following = read_bases("next", "%read.next", 0)
        emit("; Compute K[16:32] while loading the next tile's first half.")
    else:
        emit(BARRIER)
    # In the short-K variant, consume each column before reusing its
    # scoreboards for the next tile. LDGSTS issue and waits are unchanged.
    for j in range(8):
        if stages > 1 and not late_ldsm:
            fragment("next", following, j, 0, carry=True)
        if j == 0:
            emit("%next = add i32 %p, 32")
            emit(f"%more = icmp ult i32 %next, {end}")
        column(1, j)
        if stages > 1 and late_ldsm:
            fragment("next", following, j, 0, carry=True)
    emit("br i1 %more, label %loop, label %store")
    lines.append("\nstore:")
    if stages > 1:
        ready(0)
    emit("; Round once to BF16, then reuse the B swizzle to scatter C.")
    emit("%cm.warp = shl i32 %wm, 8")
    cm = [add(f"cm{j}", "%cm.warp", f"%br{j}") for j in range(4)]
    for r, j in product(range(4), repeat=2):
        # STSM.x4 takes four 8x8 matrices in column-major quadrant order.
        words = []
        for col, lo in product((2 * j, 2 * j + 1), (0, 2)):
            acc = f"%d1{r}{col}"
            pair = f"%pack{r}{col}.{lo}"
            emit(f"{pair} = call <2 x bfloat> @llvm.nvvm.ff2bf16x2.rn("
                 f"float {acc}.{lo + 1}, float {acc}.{lo})")
            emit(f"{pair}.word = bitcast <2 x bfloat> {pair} to i32")
            words.append(f"i32 {pair}.word")
        # C is four consecutive B-shaped 32x128 tiles. The two 16-row
        # strips within each 32x64 plane are 2048 bytes apart.
        dst = smem(f"cm.ptr{r}{j}", cm[j], (r // 2) * 8192 + (r % 2) * 2048)
        emit(f"call void {STSM}({dst}, {', '.join(words)})")
    emit(BARRIER)
    emit("; Every eight threads store a contiguous half-row of C.")
    emit("%c.row = add i32 %m0, %bk")
    emit("%c.pos = mul i32 %c.row, %n")
    emit("%c.base = add i32 %c.pos, %b.col")
    row_ptrs = {}
    for i in range(16):
        # The first two 2 KiB pieces of each 32x128 tile are on the left.
        # The next two use the same rows 64 elements farther to the right.
        if i % 4 < 2:
            row = 2 * (i // 4) + i % 2
            dst = row_ptrs[i] = global_ptr(f"out{i}", "c", stripe("c", row))
        else:
            dst = advance(f"out{i}", row_ptrs[i - 2], 128)
        src = smem(f"c.ptr{i}", "%sw", 2048 * i)
        emit(f"%vec{i} = load <4 x i32>, {src}, align 16")
        emit(f"store <4 x i32> %vec{i}, {dst}, align 16")
    emit("ret void")
    lines.append("}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--stages", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--late-ldsm", action="store_true",
                        help="load each next-tile fragment after four HMMA instructions")
    parser.add_argument("-o", type=Path)
    args = parser.parse_args()
    ir = source(args.stages, late_ldsm=args.late_ldsm)
    if args.o:
        args.o.write_text(ir)
    else:
        print(ir, end="")

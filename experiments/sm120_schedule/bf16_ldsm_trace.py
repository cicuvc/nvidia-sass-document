"""Record every LDSM address in a separate, single-CTA validation kernel."""
from contextlib import ExitStack
from hashlib import sha256
import re
import struct

from assembler import CudaModule
from .bf16_ldsm import bare, gemm, once, schedule


def expected(trips):
    """Invert the producer mapping, independently of the LDSM base formulas."""
    a, b = {}, {}
    for i in range(4):
        for t in range(128):
            offset = 0x400 + i*0x800 + 16*(t ^ ((t >> 3) & 7))
            a[t//4 + 32*i, t%4] = offset
            b[t//8 + 16*(i%2), t%8 + 8*(i//2)] = offset + 0x2000

    # The first low half is issued in the prologue. The final low half
    # reads the zero-filled tile after the last useful high half.
    words = []
    for h in range(2*trips + 1):
        slot, half = (h//2) % 3, h % 2
        for j in range(8):
            for t in range(128):
                row, col = t & 15, (t >> 4) & 1
                if j < 4:
                    addr = a[(t & 64) + 16*j + row, 2*half + col]
                else:
                    addr = b[16*half + row, (t & 32)//4 + 2*(j-4) + col]
                words.append(addr + slot*0x4000)
    return struct.pack(f"<{len(words)}I", *words)


def instrument(sass):
    """Expose the issued R + optional UR + literal before any Rd clobber."""
    raw = bare(sass)
    if re.search(r"\bR23[0-6]\b", raw):
        raise ValueError("trace requires unused R230 through R236")
    raw = once(raw, "arg4<4>)", "arg4<4>, addresses<8>)")
    entry, body = raw.split("#def_label(bb2)")
    loop, store = body.split("#def_label(bb3)")
    entry = once(entry, "#def_label(bb1)\n", """#def_label(bb1)
    S2R R232, SR_TID.X;
    LDC.64 {R230,R231}, #param(addresses);
    IMAD.WIDE.U32 {R234,R235}, R232, 0x4, {R230,R231};
""")
    # Advance 8*128 words after the seed and 16*128 between loop starts.
    loop = """
    IADD R232, PT, R232, 0x400;
    IMAD.WIDE.U32 {R234,R235}, R232, 0x4, {R230,R231};
    IADD R232, PT, R232, 0x400;
""" + loop.lstrip("\n")

    def record(block, count):
        out, n = [], 0
        for line in block.splitlines(keepends=True):
            if " LDSM." in line:
                match = re.search(r"\[(R\d+)(?:\+(UR\d+))?(?:\+(0x[0-9a-f]+))?\]", line)
                if not match:
                    raise ValueError(f"unsupported trace operand in {line}")
                base, ur, imm = match.groups()
                if ur:
                    out.append(f"    IADD R236, PT, {base}, {ur};\n")
                    base = "R236"
                if imm:
                    out.append(f"    IADD R236, PT, {base}, {imm};\n")
                    base = "R236"
                out.append(f"    STG.E desc[{{UR0,UR1}}][{{R234,R235}}+{n*512:#x}], {base};\n")
                n += 1
            out.append(line)
        if n != count:
            raise ValueError(f"expected {count} LDSM instructions, found {n}")
        return "".join(out)

    return record(entry, 8) + "#def_label(bb2)" + record(loop, 16) + "#def_label(bb3)" + store


def inputs(k):
    # Exactly one 1.0 per row selects an identifiable BF16 row of B.
    a = bytearray(128*k*2)
    rows = [(79*i + k-1) % k for i in range(128)]
    for i, row in enumerate(rows):
        struct.pack_into("<H", a, 2*(i*k + row), 0x3f80)
    values = [0x3000 + ((i*73 ^ i>>5) & 0x1fff) for i in range(128*k)]
    b = struct.pack(f"<{len(values)}H", *values)
    c = b"".join(b[256*r:256*(r+1)] for r in rows)
    return bytes(a), b, c


def run(module, k, reference):
    guard = b"\xa5" * 256
    left, right, c = inputs(k)
    with ExitStack() as stack:
        def alloc(data):
            addr = module.devmem_alloc(len(data) + len(guard))
            stack.callback(module.devmem_free, addr)
            module.device_write(addr, data + guard)
            return addr

        a, b = alloc(left), alloc(right)
        out, trace = alloc(bytes(len(c))), alloc(bytes(len(reference)))
        module.launch(gemm.NAME, grid=(1, 1), block=(128,), args=[out, a, b, 128, k, trace])
        module.synchronize()
        for addr, data in ((trace, reference), (out, c), (a, left), (b, right)):
            actual = module.device_read(addr, len(data) + len(guard))
            if actual[len(data):] != guard:
                raise ValueError(f"overwritten guard at K={k}")
            if actual[:len(data)] != data:
                if addr == trace:
                    i = next(i for i, byte in enumerate(data) if byte != actual[i]) // 4
                    got, want = (struct.unpack_from("<I", x, 4*i)[0] for x in (actual, data))
                    raise ValueError(f"K={k} half={i//1024}, LDSM={i//128%8}, thread={i%128}, "
                                     f"got {got:#x}, expected {want:#x}")
                raise ValueError(f"matrix check failed at K={k}")


def check_addresses(images):
    cases = {k: expected(k//32) for k in (32, 64, 96, 128, 224, 608)}
    hashes = {}
    for name, image in images.items():
        _, code = schedule(instrument(image["sass"]))
        module = CudaModule(code)
        for k, data in cases.items():
            run(module, k, data)
        hashes[name] = sha256(code).hexdigest()
        print(f"{name:16} {sum(map(len, cases.values()))//4} LDSM addresses matched")
    return dict(cubin_sha256=hashes, cases=[
        dict(k=k, words=len(data)//4, sha256=sha256(data).hexdigest())
        for k, data in cases.items()])

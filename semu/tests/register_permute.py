"""Rebuild and check SM90 GATHER/SCATTER captures on CPU, with an optional field sweep."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import assemble  # noqa: E402
from sassdbg.lift import _elf_sections  # noqa: E402
from semu.tools.h800 import evidence  # noqa: E402
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402
from tools import decode_gather as g, decode_scatter as s  # noqa: E402
from tools import decode_genmetadata as gm, decode_spmetadata as sp  # noqa: E402

CAPTURE = ROOT / "notes/sm90/data/register_permute/controls.json.xz"
# Keep the original diagnostic IDs and probe names to reproduce the batch digest.
H800_REPEATS = {
    "h100/gather/offsets": ("operators/gather", "g2"),
    "h100/scatter/limits": ("operators/scatter", "s3"),
}
REGS = (12, 8, 9, 10)
PREDICATE_LIMIT = 19
WORD = struct.Struct("<QQ")
ROW = struct.Struct("<4I")
# Codec and number of modifiers preceding the register fields.
CODECS = {0x241: (g, 3), 0x218: (s, 4), 0x242: (gm, 6), 0x20e: (sp, 3)}


def operation(word, column):
    lo, hi = word
    tool, n = CODECS[lo & 0xfff]
    fields = tool.fields(lo, hi)
    end = n + (3 if tool is sp else 4)
    fmt, regs, operands = fields[:n], fields[n:end], fields[end:-2]
    pred, negate = fields[-2:]
    # MOV initializes R12 from the fourth input before every tested word.
    positions = {8: 0, 9: 1, 10: 2, 12: 3, 255: 4}
    if (regs[0] != 12 or any(r not in positions for r in regs[1:]) or
            not ((pred == 7 and not negate) or (column and pred == 0)) or
            tool.encode(*fields) != word):
        raise ValueError("unexpected register, guard or encoding in probe")
    sources = [positions[r] for r in regs[1:]]

    def result(tid, row):
        if pred == 0 and (tid < PREDICATE_LIMIT) == bool(negate):
            return row[3]
        values = (*row, 0)
        args = [values[i] for i in sources]
        if tool is g:
            return g.gather(*args, *fmt, *operands)
        if tool is gm:
            return gm.genmetadata(*args, *fmt, *operands)
        if tool is sp:
            return sp.spmetadata(*args, tid % 32, *fmt, *operands)
        return s.scatter(*args, tid % 32, *fmt, *operands)

    return tool.render(lo, hi).removesuffix(" ;"), result


def prologue(column=False, *, registers=32):
    """Load four input words per lane, with a separate address for the output planes."""
    return [
        "#fn probe(p<8>) {", f"#pragma MAXREG_COUNT({registers})",
        "LDC.64 {R2,R3}, #param(p);[0:7:{}:3:1]",
        "LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[1:7:{}:3:1]",
        f"S2R R0, SR_TID.{'Y' if column else 'X'};[2:7:{{}}:5:1]",
        "IMAD.WIDE.U32 {R4,R5}, R0, 0x10, {R2,R3};[7:7:{0,1,2}:8:1]",
        "IMAD.WIDE.U32 {R6,R7}, R0, 4, {R2,R3};[7:7:{}:8:1]",
        "LDG.E.128 {R8,R9,R10,R11}, desc[{UR4,UR5}][{R4,R5}];[0:7:{}:8:1]",
        "NOP;[7:7:{0}:8:1]",
    ]


def store_plane(reg, threads, plane):
    offset = 4 * threads * (4 + plane)
    return [f"STG.E desc[{{UR4,UR5}}][{{R6,R7}}+{offset}], R{reg};[7:1:{{}}:8:1]",
            "NOP;[7:7:{1}:8:1]"]


def prepare(path, words, rows, *, column=False):
    """One CTA. Each result has its own plane, with four identity controls first."""
    threads = len(rows)
    lines = prologue(column)
    if column:
        lines.append(f"ISETP.LT.U32.AND P0, PT, R0, {PREDICATE_LIMIT:#x}, PT;[7:7:{{}}:13:1]")
    ops = [f"MOV R12, R{reg}" for reg in range(8, 12)]
    plane = struct.Struct(f"<{threads}I")
    output = bytearray().join(plane.pack(*source) for source in zip(*rows))
    for word in words:
        op, evaluate = operation(word, column)
        ops.append(op)
        output.extend(plane.pack(*(evaluate(i, row) for i, row in enumerate(rows))))
    for i, op in enumerate(ops):
        lines += ["MOV R12, R11;[7:7:{}:13:1]", op + ";[7:7:{}:13:1]"]
        lines += store_plane(12, threads, i)
    return save_probe(path, rows, lines, output, column)


def save_probe(path, rows, lines, output, column=False):
    threads = len(rows)
    if not 0 < threads <= 1024 or threads % 32 or ROW.size * threads + len(output) > 1 << 19:
        raise ValueError("probe exceeds one CTA or the store offset range")
    source = "\n".join(lines + ["EXIT;[7:7:{}:5:1]", "}"])
    code = assemble(source, arch="sm90", strict_deps=True)
    initial = b"".join(ROW.pack(*row) for row in rows)
    arena = Arena()
    ptr = arena.buffer(initial + b"\xdd" * len(output), initial + output)
    param = struct.pack("<Q", ptr.offset)
    block = (1, threads, 1) if column else (threads, 1, 1)
    desc = Launch(90, "_Z5probe", (1, 1, 1), block, (1, 1, 1),
                  0, param.hex(), arena.segments, len(arena.before))
    desc.save(path, code, arena)
    (path / "probe.sass").write_text(source + "\n")
    return code, desc.kernel, desc.grid, desc.block, 0, [(True, param)], bytes(arena.before)


def rebuild_probe(path, case, blobs):
    desc = case["launch"]
    start, _ = desc["segments"][0]
    before = blobs[case["initial"]]
    column = desc["block"][0] == 1
    threads = desc["block"][1 if column else 0]
    rows = list(ROW.iter_unpack(before[start:start + ROW.size * threads]))
    text = _elf_sections(blobs[case["code"]])[".text._Z5probe"]
    # Seven initial instructions, optional predicate, four controls and destination seed.
    words = []
    for i in range(case["meta"]["instructions"]):
        lo, hi = WORD.unpack_from(text, 0x180 + 16 * column + 64 * i)
        words.append((lo, hi & ((1 << 41) - 1)))  # controls supplied by prepare()
    return prepare(path, words, rows, column=column)


def rebuild_samples(root, capture, repeats, shared_only, *, custom=None):
    """Regenerate each probe locally. Never dispatch an archive-supplied cubin."""
    batches, cases, blobs = evidence.load(capture)
    for name, (peer, probe) in repeats.items():
        if (cases[peer]["meta"]["probe"] != probe or not cases[peer]["raw"] or
                any(cases[name][k] != cases[peer][k] for k in ("launch", "code", "initial", "image"))):
            raise ValueError(f"different H100 and H800 probes or readbacks for {name}")
    for name in batches[0]["ids"]:
        if shared_only and name not in repeats:
            continue
        case = cases[name]
        path = root / name
        if custom and name in custom:
            payload = custom[name](path)
        else:
            payload = rebuild_probe(path, case, blobs)
        if (payload[0] != blobs[case["code"]] or payload[-1] != blobs[case["initial"]] or
                json.loads((path / "launch.json").read_bytes()) != case["launch"]):
            raise AssertionError(f"{name}: probe differs from capture")
        if (path / "expected.bin").read_bytes() != blobs[case["image"]]:
            raise AssertionError(f"{name}: reference differs from hardware")
        yield path, payload


def h100_samples(root, *, shared_only=False):
    return rebuild_samples(root, CAPTURE, H800_REPEATS, shared_only)


def all_fields():
    """All legal modifier/immediate tuples, holding registers and guard fixed."""
    for ds, idx, num, md, db, sh in product(g.DATASIZE, g.IDXSIZE, g.NUM,
                                            range(16), range(4), range(2)):
        try:
            yield g.encode(ds, idx, num, *REGS, md, db, sh)
        except ValueError:
            continue
    for mode, el, idx, sparse, vec, mask in product(s.MODE, s.ELSIZE, s.IDXSIZE, s.SPARSE,
                                                    range(128), range(16)):
        try:
            yield s.encode(mode, el, idx, sparse, *REGS, vec, mask)
        except ValueError:
            continue


def decoder_counts(cli, data):
    output = subprocess.check_output(
        [cli.with_name("semu_probe"), "count-variants", "--arch=sm90"], input=data)
    counts = Counter()
    for row in json.loads(output)["rows"]:
        counts[row.get("mnemonic", row["kind"])] += row["count"]
    return counts


def check_field_space(cli):
    """Independently count accepted fields in the native decoder, with controls fixed."""
    # SCATTER fields are contiguous at [90:72]. These raw words never enter a kernel.
    data = bytearray()
    for raw in range(1 << 19):
        data.extend(WORD.pack(0x00000009080c7218, 0x000fda000000000a | raw << 8))
    for ds, k, n, md, db, sh in product(range(4), range(4), range(4), range(16), range(4), range(2)):
        lo = 0x00000009080c7241 | ds << 61 | n << 53 | db << 57 | sh << 56
        hi = 0x000fda000000000a | k << 11 | md << 14
        data.extend(WORD.pack(lo, hi))
    counts = decoder_counts(cli, data)
    if counts != {"GATHER": 984, "SCATTER": 5722, "illegal": 525774}:
        raise AssertionError(f"unexpected SM90 decoder counts {counts}")
    print(f"SM90 decoder: {sum(counts.values())} encodings, {dict(counts)}")


def sweep(root):
    # All 256 byte indices, including repeated nibbles for U4. Every nonempty
    # mask gets at least one hit, even in the highest vector. CPU only.
    words = list(all_fields())
    counts = Counter(lo & 0xfff for lo, hi in words)
    if counts != {0x241: 984, 0x218: 5722} or len(set(words)) != len(words):
        raise AssertionError(f"unexpected SM90 field coverage {counts}")
    rng = random.Random(9018)
    rows = [(rng.getrandbits(32), i * 0x01010101, rng.getrandbits(32), rng.getrandbits(32))
            for i in range(256)]
    for start in range(0, len(words), 480):
        path = root / f"sweep-{start}"
        yield path, prepare(path, words[start:start + 480], rows)


def run_tests(description, controls, check_fields, sweeps):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--out", type=Path, help="retain the SASS and standalone replay cases")
    parser.add_argument("--sweep", action="store_true", help="also compare all legal fields on CPU")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = args.out or Path(tmp)
        if args.out:
            root.mkdir(parents=True, exist_ok=False)
        suites = [controls]
        if args.sweep:
            check_fields(args.cli)
            suites.extend(sweeps)
        for suite, expected in suites:
            cases = 0
            for path, _ in suite(root):
                for mode in ("precise", "fast", "mechanism"):
                    options = ["--hazards=trap"] if mode == "mechanism" else []
                    if replay(args.cli, path, mode, options).get("races"):
                        raise AssertionError(f"{path}: race in {mode}")
                cases += 1
            if cases != expected:
                raise AssertionError(f"incomplete {suite.__name__}")
            print(f"{suite.__name__}: {cases} cases match in all three modes")


if __name__ == "__main__":
    run_tests(__doc__, (h100_samples, 8), check_field_space, [(sweep, 14)])

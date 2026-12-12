"""Reproduce shared-memory ordering failures by patching only ptxas dummy LDS."""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from assembler import CudaModule  # noqa: E402

DUMMY = struct.pack("<QQ", 0xFFFFF984, 0x000FE20000000800)
NOP = struct.pack("<QQ", 0x7918, 0x000FE20000000000)


def ptx(k, stride):
    t = (HERE / "overwrite.ptx").read_text()
    t = t.replace("slot, t, 16, sm", f"slot, t, {stride}, sm")
    old = "    st.volatile.shared.u32 [slot], old;"
    if k == "read":
        t = t.replace(old, "    ld.volatile.shared.u32 x, [slot];").replace(
            "    bar.sync 0;", old + "\n    bar.sync 0;", 1
        )
    if k == "war":
        t = t.replace(old, old + "\n    ld.volatile.shared.u32 x, [slot];")
    if k in ("war", "read"):
        t = t.replace(
            "    cp.async.wait_all;\n    ld.volatile.shared.u32 x, [slot];",
            "    cp.async.wait_all;",
        )
    if k == "fence":
        t = t.replace(old, old + "\n    membar.cta;")
    return t


def build(k, folder, stride, *, source=None):
    path = folder / f"{k}.ptx"
    path.write_text(ptx(k, stride) if source is None else source)
    cubin = path.with_suffix(".cubin")
    subprocess.run(["ptxas", "-arch=sm_120", path, "-o", cubin], check=True)
    sass = subprocess.check_output(["cuobjdump", "-sass", cubin], text=True)
    path.with_suffix(".sass").write_text(sass)
    code = cubin.read_bytes()
    count = 4 if k == "fence" else 3
    assert code.count(DUMMY) == count and DUMMY * count in code
    assert sass.count("LDGSTS.") == 1 and sass.count("LDS R") == 16 + count + 2
    print(k, sha256(code).hexdigest(), flush=True)
    mods = {}
    for keep in range(count, -1, -1):
        patched = code.replace(DUMMY, NOP, count - keep)
        (folder / f"{k}-{keep}.cubin").write_bytes(patched)
        mods[keep] = CudaModule(patched)
    return mods


def run(k, mods, grid, reps, writer, folder, save):
    first = mods[3]
    assert "5090" in first.device_name, first.device_name
    n = 128 * grid
    src = np.arange(512, dtype=np.uint32) + 0xA5000000
    data = first.devmem_alloc(src.nbytes)
    out = first.devmem_alloc(8 * n)
    idx = np.arange(n, dtype=np.uint32)
    old = idx + 0x11000000
    new = src[(idx % 128) * 4]
    expected = np.column_stack((old if k in ("read", "war") else new, new))
    totals = {i: np.zeros(4, dtype=np.int64) for i in mods}
    try:
        first.device_write(data, src.tobytes())
        for r in range(reps):
            order = list(mods)
            start = r % len(order)
            for i in order[start:] + order[:start]:
                m = mods[i]
                m.devmem_set(out, 0xBAD0BAD0, 2 * n)
                m.launch("overwrite", grid=(grid,), block=(128,), args=[out, data])
                m.synchronize()
                raw = m.device_read(out, n * 8)
                a = np.frombuffer(raw, dtype=np.uint32).reshape(n, 2)
                mismatch = a != expected
                bad = mismatch.any(axis=1)
                strange = ((a != old[:, None]) & (a != new[:, None])).any(axis=1)
                counts = np.array([bad.sum(), *mismatch.sum(axis=0), strange.sum()])
                sample = [""] * 5
                if bad.any():
                    j = int(np.argmax(bad))
                    sample = [j, *[f"{v:08x}" for v in (*a[j], *expected[j])]]
                    if save and not totals[i][0]:
                        (folder / f"{k}-{i}-rep{r}.bin").write_bytes(raw)
                writer.writerow([k, grid, r, i, n, *counts, *sample])
                totals[i] += counts
        for i, counts in totals.items():
            print(k, i, "of", n * reps, "bad/x/y/other", *counts, flush=True)
    finally:
        first.devmem_free(data)
        first.devmem_free(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--grid", type=int, default=1024)
    parser.add_argument("--reps", type=int, default=16)
    parser.add_argument("--stride", type=int, choices=(16, 128), default=16)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--save",
        type=Path,
        help="Preserve PTX, cubins, SASS and first failing buffers here",
    )
    args = parser.parse_args()
    if not args.output:
        args.output = HERE / f"patch_order_{args.stride}.csv"
    subprocess.run(["ptxas", "--version"], check=True)
    with tempfile.TemporaryDirectory() as tmp, args.output.open("w") as f:
        folder = args.save or Path(tmp)
        folder.mkdir(exist_ok=True, parents=True)
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "hazard",
                "grid",
                "rep",
                "keep",
                "threads",
                "bad",
                "x_bad",
                "y_bad",
                "unexpected_word",
                "thread",
                "x",
                "y",
                "expect_x",
                "expect_y",
            ]
        )
        for k in ["waw", "read", "war", "fence"]:
            run(
                k,
                build(k, folder, args.stride),
                args.grid,
                args.reps,
                writer,
                folder,
                bool(args.save),
            )


if __name__ == "__main__":
    main()

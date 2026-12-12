"""Validate patched sm_90 cubins locally, then run the ordered-copy probe on H100."""

import csv
from hashlib import sha256
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import mkdtemp
import zlib

import modal

HERE = Path(__file__).resolve().parent
image = (
    modal.Image.debian_slim()
    .pip_install("numpy")
    .add_local_file(HERE.parent.parent / "assembler/runner.py", "/root/runner.py")
)
app = modal.App("ldgsts-order-h100", image=image)
HEADER = "hazard grid rep keep threads bad x_bad y_bad unexpected_word thread x y expect_x expect_y".split()


def disassemble(path, code):
    path.write_bytes(code)
    text = subprocess.check_output(["cuobjdump", "-sass", path], text=True)
    path.with_suffix(".sass").write_text(text)
    return re.findall(
        r"/\*([0-9a-f]+)\*/\s+([^;]+?)\s*;\s+/\* (0x[0-9a-f]+) \*/\s+/\* (0x[0-9a-f]+) \*/",
        text,
    )


def build(folder, k, stride):
    sys.path.insert(0, str(HERE))
    from patch_order import ptx, DUMMY, NOP

    path = folder / f"{k}-{stride}.ptx"
    path.write_text(ptx(k, stride).replace(".target sm_120", ".target sm_90"))
    cubin = path.with_suffix(".cubin")
    subprocess.run(["ptxas", "-arch=sm_90", path, "-o", cubin], check=True)
    code = cubin.read_bytes()
    original = disassemble(cubin, code)
    ops = [op for _, op, *_ in original]
    count = 4 if k == "fence" else 3
    idx = ops.index("@!PT LDS RZ, [RZ]")
    assert ops.count("@!PT LDS RZ, [RZ]") == count
    assert code.count(DUMMY) == count and DUMMY * count in code
    assert sum(x.startswith("LDS ") for x in ops) == 18
    assert sum(x.startswith("LDGSTS.") for x in ops) == 1
    cp = idx + count + int(k == "fence")
    if k == "fence":
        assert ops[cp - 1] == "MEMBAR.SC.CTA"
    dest = re.match(r"LDGSTS\.E (\[R\d+\])", ops[cp])[1]
    assert dest in ops[idx - 1]
    assert "LDGDEPBAR" in ops[cp:] and "DEPBAR.LE SB0, 0x0" in ops[cp:]
    print(path.stem, sha256(code).hexdigest(), flush=True)
    variants = {count: code}
    for cut in range(1, count + 1):
        patched = code.replace(DUMMY, NOP, cut)
        candidate = disassemble(
            folder / f"{path.stem}-keep{count - cut}.cubin", patched
        )
        for i, (a, b) in enumerate(zip(original, candidate, strict=True)):
            if idx <= i < idx + cut:
                assert a[0] == b[0] and a[1] == "@!PT LDS RZ, [RZ]" and b[1] == "NOP"
                assert int(a[3], 16) ^ int(b[3], 16) == 0x800
            else:
                assert a == b
        variants[count - cut] = patched
    return variants


@app.function(gpu="H100", timeout=300)
def measure(cases):
    from runner import CudaModule
    import numpy as np

    print(
        subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv"], text=True
        ),
        np.__version__,
        flush=True,
    )
    rows = []
    failures = {}
    for (stride, k), variants in cases.items():
        mods = {i: CudaModule(code) for i, code in variants.items()}
        m = mods[max(mods)]
        assert "H100" in m.device_name, m.device_name
        grid = 1024
        src = np.arange(512, dtype=np.uint32) + 0xA5000000
        data = m.devmem_alloc(src.nbytes)
        out = m.devmem_alloc(8 * grid * 128)
        m.device_write(data, src.tobytes())
        idx = np.arange(grid * 128, dtype=np.uint32)
        old = idx + 0x11000000
        new = src[(idx % 128) * 4]
        expected = np.column_stack((old if k in ("read", "war") else new, new))

        def launch(mod, ctas):
            mod.devmem_set(out, 0xBAD0BAD0, 2 * ctas * 128)
            mod.launch("overwrite", grid=(ctas,), block=(128,), args=[out, data])
            mod.synchronize()
            raw = mod.device_read(out, 8 * ctas * 128)
            return np.frombuffer(raw, dtype=np.uint32).reshape(-1, 2)

        try:
            assert np.array_equal(launch(m, 8), expected[: 8 * 128])
            for r in range(64 if stride == 128 else 16):
                order = list(mods)
                start = r % len(order)
                for i in order[start:] + order[:start]:
                    a = launch(mods[i], grid)
                    mismatch = a != expected
                    bad = mismatch.any(axis=1)
                    other = ((a != old[:, None]) & (a != new[:, None])).any(axis=1)
                    sample = [""] * 5
                    key = (stride, k, i)
                    if bad.any():
                        j = int(np.argmax(bad))
                        sample = [j, *[f"{v:08x}" for v in (*a[j], *expected[j])]]
                        if key not in failures:
                            failures[key] = (r, zlib.compress(a.tobytes(), 1))
                    rows.append(
                        (
                            stride,
                            [
                                k,
                                grid,
                                r,
                                i,
                                len(a),
                                int(bad.sum()),
                                *map(int, mismatch.sum(axis=0)),
                                int(other.sum()),
                                *sample,
                            ],
                        )
                    )
            print(stride, k, "done", flush=True)
        finally:
            m.devmem_free(out)
            m.devmem_free(data)
    return rows, failures


def verify_raw(entry, raw):
    k, grid, r, i, n, *_ = entry
    counts = [0, 0, 0, 0]
    first = None
    assert len(raw) == n * 8
    for j, (x, y) in enumerate(struct.iter_unpack("<II", raw)):
        old = 0x11000000 + j
        new = 0xA5000000 + 4 * (j % 128)
        target = old if k in ("read", "war") else new
        if (x, y) != (target, new):
            if first is None:
                first = [j, *[f"{v:08x}" for v in (x, y, target, new)]]
            counts[0] += 1
            counts[1] += x != target
            counts[2] += y != new
            counts[3] += x not in (old, new) or y not in (old, new)
    assert counts == entry[5:9] and first == entry[9:]


@app.local_entrypoint()
def main():
    folder = Path(mkdtemp(prefix="ordered90-"))
    print(folder, flush=True)
    subprocess.run(["ptxas", "--version"], check=True)
    cases = {
        (stride, k): build(folder, k, stride)
        for stride in (128, 16)
        for k in ("waw", "read", "war", "fence")
    }
    rows, failures = measure.remote(cases)
    for (stride, k, i), (r, compressed) in failures.items():
        raw = zlib.decompress(compressed)
        (folder / f"{k}-{stride}-keep{i}-rep{r}.bin").write_bytes(raw)
        entry = next(
            row for s, row in rows if s == stride and row[0] == k and row[2:4] == [r, i]
        )
        verify_raw(entry, raw)
    for stride in (128, 16):
        with (HERE / f"patch_order_sm90_{stride}.csv").open("w") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(row for s, row in rows if s == stride)
    for (stride, k), variants in cases.items():
        for keep in variants:
            batch = [
                row for s, row in rows if s == stride and row[0] == k and row[3] == keep
            ]
            print(
                stride,
                k,
                keep,
                sum(row[5] > 0 for row in batch),
                *[sum(row[j] for row in batch) for j in range(4, 9)],
            )

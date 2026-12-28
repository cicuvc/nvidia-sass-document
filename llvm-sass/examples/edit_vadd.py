"""Edit instruction choice, order and an aligned pair via the JSON-lines API."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def edit(send):
    info = send("inspect")
    rev = info["revision"]
    rows = info["instructions"]
    mad = next(row for row in rows if row["origin"] == "IMAD")
    a, b, _ = [row for row in rows if row["origin"] == "IMAD_WIDE"]
    pair = a["defs"][0]

    # Swap the multiply inputs and reorder two independent address computations.
    common = [dict(op="select", id=mad["id"], choice=1),
              dict(op="move", id=b["id"], before=a["id"])]
    candidates = [common + [dict(op="pin", reg=pair, base=i)] for i in (11, 10)]
    batch = send("preview", base=rev, candidates=candidates, compact=True)
    odd, even = batch["candidates"]
    if odd["ok"] or not even["ok"]:
        raise RuntimeError(batch)
    print("Rejected odd pair", odd["error"])
    if send("inspect")["revision"] != rev:
        raise RuntimeError("Preview changed the session")

    send("apply", base=rev, expected_revision=even["revision"], edits=even["edits"])
    result = send("inspect")
    if result["allocation"]["bindings"][pair] != 10:
        raise RuntimeError("Expected the address in R10 and R11")
    return send("patch", checked=True)["patch"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("build/edit-vadd"))
    out = parser.parse_args().out_dir
    out.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).with_name("vadd.ll")
    cmd = [sys.executable, "-m", "sassllvm", str(src), "--schedule", "tuned"]
    image = out / "vadd.pinned.cubin"
    with subprocess.Popen(cmd + ["--interactive", "--emit", "cubin", "-o", image],
                          text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as compiler:
        def send(op, **fields):
            print(json.dumps(dict(op=op, **fields)), file=compiler.stdin, flush=True)
            line = compiler.stdout.readline()
            if not line:
                raise RuntimeError("Compiler closed the session")
            reply = json.loads(line)
            if not reply["ok"]:
                raise RuntimeError(reply)
            return reply

        patch = edit(send)
        # EOF tells the interactive compiler to emit the current image.
        compiler.stdin.close()
        if compiler.wait():
            raise RuntimeError("Interactive compiler failed")

    path = out / "vadd.pinned.patch.json"
    path.write_text(json.dumps(patch, indent=2) + "\n")
    print("Applied", patch["edits"])
    replay = out / "vadd.pinned.replay.cubin"
    for fmt, dst in [("sass", out / "vadd.pinned.sass"), ("cubin", replay)]:
        subprocess.run(cmd + ["--patch", path, "--emit", fmt, "-o", dst], check=True)
    if replay.read_bytes() != image.read_bytes():
        raise RuntimeError("Patch replay mismatch")
    print("Checked replay matches", image)


if __name__ == "__main__":
    main()

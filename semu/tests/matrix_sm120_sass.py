"""Run a one-warp SM120 SASS probe, optionally on a visible local GPU."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def execute(args, folder, stem, src, buf):
    sys.path.insert(0, str(ROOT))
    from assembler import assemble

    blob = assemble(src)
    folder.mkdir(exist_ok=True, parents=True)
    cubin = folder / f"{stem}.cubin"
    cubin.write_bytes(blob)
    (folder / f"{stem}.sass").write_text(src)
    (folder / "initial.bin").write_bytes(buf)
    if args.gpu:
        from assembler import CudaModule
        module = CudaModule(blob)
        address = module.devmem_alloc(len(buf))
        try:
            module.device_write(address, buf)
            module.launch("k", grid=(1,), block=(32,), args=[address])
            module.synchronize()
            result = module.device_read(address, len(buf))
        finally:
            module.devmem_free(address)
        (folder / "gpu.bin").write_bytes(result)
    else:
        cmd = [str(args.cli), "run", "--" + args.mode, "--global=" + buf.hex(),
               str(cubin), "_Z1k", "1", "32"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode:
            raise RuntimeError(proc.stderr + proc.stdout[:500])
        result = bytes.fromhex(json.loads(proc.stdout)["global"])
        (folder / "cpu.bin").write_bytes(result)

    return result


def main(description, callback):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--mode", choices=["precise", "fast", "mechanism"], default="precise")
    parser.add_argument("--keep", type=Path)
    parser.add_argument("--gpu", action="store_true", help="run once on a visible SM120 GPU")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        callback(args, args.keep or Path(temporary))

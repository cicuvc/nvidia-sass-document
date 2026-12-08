#!/usr/bin/env python3
"""Allow older Triton PTX 8.3 output to target sm_120 with a newer ptxas."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    real = os.environ.get("REAL_PTXAS", "/usr/local/cuda-13.4/bin/ptxas")
    args = sys.argv[1:]
    ptx = next((Path(arg) for arg in args
                if not arg.startswith("-") and arg.endswith(".ptx")), None)
    if ptx is None or not ptx.is_file():
        return subprocess.run([real, *args], check=False).returncode

    source = ptx.read_text()
    if ".version 8.3\n" not in source:
        return subprocess.run([real, *args], check=False).returncode

    with tempfile.TemporaryDirectory(prefix="ptxas-sm120-") as tmpdir:
        rewritten = Path(tmpdir) / ptx.name
        rewritten.write_text(source.replace(".version 8.3\n", ".version 8.8\n", 1))
        rewritten_args = [str(rewritten) if arg == str(ptx) else arg for arg in args]
        return subprocess.run([real, *rewritten_args], check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())

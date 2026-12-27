"""Public IR/bitcode entry points for the out-of-tree sm_120 target."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .immediates import fold_immediates
from .lower import lower
from .model import Kernel
from .ordering import order
from .pipeline import Compiled, compile_kernel

DEFAULT_LLC = Path(__file__).resolve().parents[1] / "build/llvm-sass/sass-llc"


def find_llc() -> str:
    if path := os.environ.get("SASS_LLC"):
        return path
    if DEFAULT_LLC.is_file():
        return str(DEFAULT_LLC)
    if path := shutil.which("sass-llc"):
        return path
    raise FileNotFoundError(
        "build llvm-sass first (see llvm-sass/README.md) or set SASS_LLC"
    )


def select_ir(source: str | bytes, *, kernel: str | None = None,
              dump_mir: bool = False) -> Kernel:
    """Translate LLVM IR text or bitcode into editable virtual instructions."""
    command = [find_llc()]
    if kernel:
        command.append(f"--kernel={kernel}")
    if dump_mir:
        command.append("--dump-mir")
    result = subprocess.run(command, input=source.encode() if isinstance(source, str) else source,
                            capture_output=True)
    diag = result.stderr.decode(errors="replace")
    if result.returncode:
        raise ValueError(diag.strip() or f"sass-llc exited with status {result.returncode}")
    if diag:
        sys.stderr.write(diag)
    return fold_immediates(lower(json.loads(result.stdout)))


def compile_ir(source: str | bytes, *, kernel: str | None = None, reorder: bool = True,
               dump_mir: bool = False, **options) -> Compiled:
    """Run selection, ordering, allocation, control synthesis and assembly."""
    selected = select_ir(source, kernel=kernel, dump_mir=dump_mir)
    if reorder:
        selected = order(selected, pins=options.get("pins"))
    return compile_kernel(selected, **options)

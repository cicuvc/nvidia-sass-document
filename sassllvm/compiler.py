"""Public IR/bitcode entry points for the out-of-tree sm_120 target."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .immediates import fold_immediates
from .inline import fold_uniform_inputs
from .lower import lower
from .model import Kernel
from .modifiers import fold_modifiers
from .ordering_retry import compile_ordered
from .pipeline import Compiled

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
              dump_mir: bool = False, prepare: bool = False,
              zero_pairs: bool = False) -> Kernel:
    """Translate LLVM IR text or bitcode into editable virtual instructions."""
    if type(prepare) is not bool:
        raise ValueError("prepare must be a boolean")
    if type(zero_pairs) is not bool:
        raise ValueError("zero_pairs must be a boolean")
    command = [find_llc()]
    if prepare:
        command.append("--prepare")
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
    selected = fold_uniform_inputs(lower(json.loads(result.stdout)))
    return fold_modifiers(fold_immediates(selected, zero_pairs=zero_pairs))


def compile_ir(source: str | bytes, *, kernel: str | None = None, reorder: bool = True,
               dump_mir: bool = False, order_strategy="default", pressure_retry=False,
               uniform: bool = False, prepare: bool = False,
               zero_pairs: bool = False, spill_predicates: bool = True,
               phi_split: bool = False, **options) -> Compiled:
    """Run selection, ordering, allocation, control synthesis and assembly."""
    selected = select_ir(source, kernel=kernel, dump_mir=dump_mir, prepare=prepare,
                         zero_pairs=zero_pairs)
    if type(uniform) is not bool:
        raise ValueError("uniform must be a boolean")
    if uniform:
        from .constraints import merge_constraints
        from .reuse import normalize
        from .uniform import select_uniforms
        # Materialize any one-shot constraint iterables for both passes.
        options["pins"], options["reserved"] = merge_constraints(
            selected, options.get("pins"), options.get("reserved"))
        options["required_reuse"] = normalize(options.get("required_reuse"))
        selected = select_uniforms(selected, pins=options["pins"], reserved=options["reserved"],
                                   required_reuse=options["required_reuse"])
    if not reorder:
        if order_strategy not in ("default", "source"):
            raise ValueError("reorder=False requires source order")
        order_strategy = "source"
    return compile_ordered(selected, order_strategy=order_strategy,
                           pressure_retry=pressure_retry,
                           spill_predicates=spill_predicates, phi_split=phi_split, **options)[1]

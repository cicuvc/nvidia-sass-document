"""Private subprocess entry point for a single, explicitly requested GPU case."""
from __future__ import annotations

import json
from pathlib import Path
import sys


def _main():
    # The parent uses an isolated interpreter and a private working
    # directory. Load the same assembler implementation as the editor.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from assembler import CudaModule

    case = json.load(sys.stdin)
    memory = Path("memory.bin").read_bytes()
    sides = ("baseline", "candidate")
    stage = "load"
    try:
        modules = [CudaModule(Path(f"{side}.cubin").read_bytes()) for side in sides]
        base = modules[0].devmem_alloc(len(memory))
        args = [base + arg if isinstance(arg, int) else bytes.fromhex(arg) for arg in case["args"]]
        for stage, module in zip(sides, modules, strict=True):
            # Keep addresses equal while restoring all memory, including
            # the guard regions and all aliased arguments, for both runs.
            module.device_write(base, memory)
            module.launch(case["kernel"], grid=tuple(case["grid"]), block=tuple(case["block"]), args=args)
            module.synchronize()
            Path(f"{stage}.out").write_bytes(module.device_read(base, len(memory)))
        modules[0].devmem_free(base)
        print(json.dumps({"device": modules[0].device_name}))
    except (OSError, RuntimeError, ValueError) as error:
        # A fault can invalidate the whole CUDA context. Let process exit
        # reclaim that context without attempting further driver calls.
        sys.exit(f"{stage}: {error}")


if __name__ == "__main__":
    _main()

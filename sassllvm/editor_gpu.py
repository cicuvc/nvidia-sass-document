"""Private subprocess entry point for a single, explicitly requested GPU case."""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
import sys


class Nonrepeatable(Exception):
    """Output changed on the same test vector or between repeated launches."""


def _measure(case, memory, modules, base, args):
    from experiments.sm120_schedule.timing import paired_timings

    expected = Path("expected.bin").read_bytes()
    if len(expected) != len(memory):
        raise ValueError("wrong size for single-launch reference")
    device = modules["baseline"]
    graph_checks = dict.fromkeys(modules, 0)

    def launch(name, stream=0):
        modules[name].launch(case["kernel"], grid=tuple(case["grid"]), block=tuple(case["block"]),
                             args=args, stream=stream)

    def verify(name, phase):
        actual = device.device_read(base, len(memory))
        if actual != expected:
            first = next(i for i, (a, b) in enumerate(zip(actual, expected, strict=True)) if a != b)
            diff = dict(image_offset=first, expected=expected[first], actual=actual[first])
            raise Nonrepeatable(dict(arm=name, phase=phase, first_difference=diff))

    def check_graph(name):
        graph_checks[name] += 1
        verify(name, f"graph {graph_checks[name]}")

    # Recheck the ordinary result in this process and verify a second
    # launch without resetting inputs. Only then capture larger batches.
    for name in modules:
        device.device_write(base, memory)
        for phase in ("restore", "repeat"):
            launch(name)
            device.synchronize()
            verify(name, phase)

    launchers = {name: lambda stream, name=name: launch(name, stream) for name in modules}
    stats = paired_timings(launchers, **case["timing"], check=check_graph)
    for name in modules:
        if any(not isfinite(t) or t <= 0 for t in stats[name]["samples_us"]):
            raise ValueError(f"invalid CUDA event sample for {name}")
    return dict(method="cuda_graph_events", grid=case["grid"], block=case["block"],
                same_address=True, warmup_graphs_per_arm=2, checked_graphs=graph_checks,
                **case["timing"], **stats)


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
        modules = {side: CudaModule(Path(f"{side}.cubin").read_bytes()) for side in sides}
        device = modules["baseline"]
        base = device.devmem_alloc(len(memory))
        args = [base + arg if isinstance(arg, int) else bytes.fromhex(arg) for arg in case["args"]]
        result = {"device": device.device_name}
        if "timing" in case:
            stage = "timing"
            try:
                result["timing"] = _measure(case, memory, modules, base, args)
            except Nonrepeatable as error:
                result["timing_error"], = error.args
        else:
            for stage, module in modules.items():
                # Restore all memory at the same addresses, including
                # the guard regions and all aliased arguments, for both runs.
                module.device_write(base, memory)
                module.launch(case["kernel"], grid=tuple(case["grid"]), block=tuple(case["block"]), args=args)
                module.synchronize()
                Path(f"{stage}.out").write_bytes(module.device_read(base, len(memory)))
        device.devmem_free(base)
        print(json.dumps(result, allow_nan=False))
    except (OSError, RuntimeError, ValueError, ZeroDivisionError) as error:
        # A fault can invalidate the whole CUDA context. Let process exit
        # reclaim that context without attempting further driver calls.
        sys.exit(f"{stage}: {error}")


if __name__ == "__main__":
    _main()

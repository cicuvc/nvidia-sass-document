"""Run locally assembled probes on a Modal H100 with --probe NAME."""

import importlib
from pathlib import Path
import modal

HERE = Path(__file__).resolve().parent
PROBES = (
    "queues",
    "pressure",
    "latch",
    "period",
    "history",
    "predicates",
    "divergence",
    "subcores",
    "shifts",
    "fanout",
)
image = modal.Image.debian_slim().add_local_file(
    HERE.parent.parent / "assembler/runner.py", "/root/runner.py"
)
for name in PROBES:
    image = image.add_local_file(HERE / f"{name}.py", f"/root/{name}.py")
app = modal.App("ldgsts-admission", image=image)


@app.function(gpu="H100", timeout=300)
def run(cases, probe):
    return importlib.import_module(probe).measure(cases)


@app.local_entrypoint()
def main(probe: str = "queues"):
    import sys

    sys.path.insert(0, str(HERE))
    if probe not in PROBES:
        raise ValueError(PROBES)
    module = importlib.import_module(probe)
    module.save("sm90", run.remote(module.build("sm90"), probe))
